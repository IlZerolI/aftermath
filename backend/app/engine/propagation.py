"""Deterministic failure propagation engine.

The engine is the single source of truth for simulation results. It performs a
monotonic fixpoint evaluation: component states may only worsen
(available -> degraded -> unavailable) and evaluation repeats until a full pass
produces no change. Iteration and tie-breaking are ordered, so identical inputs
always produce identical outputs.

Dependency semantics
--------------------
Every requirement group of a component is evaluated independently; the worst
group verdict becomes the component's state.

ALL_REQUIRED      every provider must be available; any unavailable provider
                  fails the parent, any degraded provider degrades it.
ANY_REQUIRED      at least one provider must be usable; all unavailable fails the
                  parent, and if only degraded providers remain it is degraded.
CUSTOM_THRESHOLD  at least ``threshold`` providers must be usable; fewer fails
                  the parent, and if fewer than ``threshold`` are fully available
                  it is degraded.
OPTIONAL          never affects the parent's state; recorded for context only.

A component therefore does NOT fail merely because one optional or redundant
dependency failed. Redundancy is modelled explicitly through group policy.
"""
from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Literal

from .graph import Graph, GraphValidationError, validate_graph

State = Literal["available", "degraded", "unavailable"]

RANK: dict[str, int] = {"available": 0, "degraded": 1, "unavailable": 2}
BY_RANK = {0: "available", 1: "degraded", 2: "unavailable"}
BASELINE: dict[str, State] = {
    "healthy": "available",
    "degraded": "degraded",
    "unavailable": "unavailable",
    "maintenance": "unavailable",
    "unknown": "available",
}
AFFECTED_RANK = {"degraded": 1, "unavailable": 2}


def worst(*states: str) -> str:
    return BY_RANK[max(RANK.get(s, 0) for s in states)] if states else "available"


@dataclass
class GroupVerdict:
    state: str  # available | degraded | unavailable
    culprits: list[str]
    numbers: dict[str, Any]


def evaluate_group(
    graph: Graph, source_id: str, group_key: str, states: dict[str, str]
) -> GroupVerdict:
    group = graph.groups[(source_id, group_key)]
    providers = group.providers
    if group.policy == "OPTIONAL":
        return GroupVerdict(
            "available",
            [],
            {
                "policy": "OPTIONAL",
                "providers": len(providers),
                "available": sum(1 for p in providers if states[p.id] == "available"),
                "note": "Optional dependencies never change the parent state.",
            },
        )
    available = [p for p in providers if states[p.id] == "available"]
    degraded = [p for p in providers if states[p.id] == "degraded"]
    unavailable = [p for p in providers if states[p.id] == "unavailable"]
    numbers = {
        "policy": group.policy,
        "providers": len(providers),
        "available": len(available),
        "degraded": len(degraded),
        "unavailable": len(unavailable),
        "threshold": group.threshold if group.policy == "CUSTOM_THRESHOLD" else None,
    }

    if group.policy == "ALL_REQUIRED":
        if unavailable:
            return GroupVerdict("unavailable", [p.id for p in unavailable], numbers)
        if degraded:
            return GroupVerdict("degraded", [p.id for p in degraded], numbers)
        return GroupVerdict("available", [], numbers)

    if group.policy == "ANY_REQUIRED":
        if not available and not degraded:
            return GroupVerdict("unavailable", [p.id for p in providers], numbers)
        if not available:
            return GroupVerdict("degraded", [p.id for p in degraded], numbers)
        return GroupVerdict("available", [], numbers)

    if group.policy == "CUSTOM_THRESHOLD":
        threshold = group.threshold
        usable = len(available) + len(degraded)
        if usable < threshold:
            return GroupVerdict(
                "unavailable",
                [p.id for p in unavailable] or [p.id for p in providers],
                numbers,
            )
        if len(available) < threshold:
            return GroupVerdict("degraded", [p.id for p in degraded], numbers)
        return GroupVerdict("available", [], numbers)

    # Defensive: unknown policies are rejected during validation, never guessed.
    raise ValueError(f"Unknown dependency policy: {group.policy}")


def _canonical_result(result: dict) -> dict:
    return {
        k: v
        for k, v in result.items()
        if k not in {"started_at", "duration_ms", "simulation_id", "result_hash"}
    }


def result_hash(result: dict) -> str:
    canonical = json.dumps(_canonical_result(result), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def classify_impact(counts: dict, operations: list[dict], component_states: list[dict]) -> dict:
    affected_ops = [o for o in operations if o["affected"]]
    critical_ops = [o for o in affected_ops if o["criticality"] == "critical"]
    critical_failed = [
        c
        for c in component_states
        if c["affected"] and c["criticality"] == "critical" and c["state"] == "unavailable"
    ]
    total = max(counts["total_components"], 1)
    ratio = counts["affected_components"] / total
    factors = [
        {
            "label": "Business operations affected",
            "value": len(affected_ops),
            "detail": ", ".join(o["name"] for o in affected_ops) or "None",
        },
        {
            "label": "Critical business operations affected",
            "value": len(critical_ops),
            "detail": ", ".join(o["name"] for o in critical_ops) or "None",
        },
        {
            "label": "Critical components unavailable",
            "value": len(critical_failed),
            "detail": ", ".join(c["name"] for c in critical_failed) or "None",
        },
        {
            "label": "Affected component ratio",
            "value": round(ratio, 3),
            "detail": f"{counts['affected_components']} of {counts['total_components']} modelled components",
        },
    ]

    if critical_ops or len(critical_failed) >= 2:
        classification = "SEVERE"
        rule = "A critical business operation is affected, or two or more critical components become unavailable."
    elif affected_ops or critical_failed:
        classification = "HIGH"
        rule = "At least one business operation is affected or a critical component becomes unavailable."
    elif counts["affected_components"] and ratio >= 0.25:
        classification = "MODERATE"
        rule = "No business operation is affected, but at least 25% of modelled components are."
    elif counts["affected_components"]:
        classification = "MODERATE"
        rule = "The failure propagates, but no business operation or critical component is affected."
    else:
        classification = "LOW"
        rule = "No downstream component changes state."
    return {"classification": classification, "rule": rule, "factors": factors}


def simulate(
    graph: Graph,
    initial_states: list[dict],
    *,
    scenario_name: str = "Ad-hoc simulation",
    scenario_description: str = "",
    environment_name: str | None = None,
    engine_version: str = "1.0.0",
    simulation_id: str | None = None,
    _probe: bool = False,
) -> dict:
    started = time.perf_counter()
    errors, warnings = validate_graph(graph)
    if errors:
        raise GraphValidationError(errors)

    states: dict[str, str] = {nid: BASELINE.get(n.status, "available") for nid, n in graph.nodes.items()}
    baseline = dict(states)
    initial_events: list[dict] = []
    initial_ids: list[str] = []
    assumptions: list[str] = []

    for entry in initial_states:
        comp_id = entry.get("component_id")
        requested = entry.get("state", "unavailable")
        if comp_id not in graph.nodes:
            raise GraphValidationError(
                [
                    {
                        "code": "unknown_initial_state",
                        "component_id": str(comp_id),
                        "message": "The scenario references a component that is not in this environment.",
                    }
                ]
            )
        if requested not in RANK:
            raise GraphValidationError(
                [
                    {
                        "code": "invalid_initial_state",
                        "component_id": comp_id,
                        "message": f"Unsupported initial state '{requested}'.",
                    }
                ]
            )
        states[comp_id] = requested
        initial_ids.append(comp_id)
        initial_events.append(
            {
                "seq": len(initial_events) + 1,
                "kind": "initial_condition",
                "component_id": comp_id,
                "component_name": graph.nodes[comp_id].name,
                "from_state": baseline[comp_id],
                "to_state": requested,
                "reason": entry.get("reason")
                or (
                    "Hypothetical recovery to available"
                    if requested == "available"
                    else "Modelled as failed at the start of the scenario"
                ),
            }
        )

    for node in graph.nodes.values():
        if node.status == "unknown" and states[node.id] == "available":
            assumptions.append(
                f"'{node.name}' has status 'unknown'; it was treated as available. Record real status for a precise result."
            )
        if node.status == "maintenance":
            assumptions.append(
                f"'{node.name}' is in maintenance and was treated as unavailable."
            )

    parent: dict[str, str] = {}
    depth: dict[str, int] = {cid: 0 for cid in initial_ids}
    improved_ids = [
        cid for cid in initial_ids if RANK[states[cid]] < RANK[baseline[cid]]
    ]
    change_events: list[dict] = []
    event_seq = len(initial_events)
    preserved: dict[tuple[str, str], dict] = {}
    evaluations: list[dict] = []
    iterations = 0
    max_iterations = max(8, len(graph.nodes) * 4)

    ordered_nodes = sorted(graph.nodes.values(), key=lambda n: (n.name, n.id))

    while iterations < max_iterations:
        iterations += 1
        changed = False
        for node in ordered_nodes:
            if node.is_operation:
                # Operations are sinks but are evaluated for their own dependencies.
                pass
            group_keys = sorted(k[1] for k in graph.groups if k[0] == node.id)
            current = states[node.id]
            worst_state = "available"
            culprit: list[str] = []
            cause_group: tuple[str, str] | None = None
            for group_key in group_keys:
                verdict = evaluate_group(graph, node.id, group_key, states)
                group = graph.groups[(node.id, group_key)]
                if group.policy != "OPTIONAL":
                    evaluations.append(
                        {
                            "component_id": node.id,
                            "group_key": group_key,
                            "policy": group.policy,
                            "state": verdict.state,
                            "numbers": verdict.numbers,
                        }
                    )
                if RANK[verdict.state] > RANK[worst_state] or (
                    RANK[verdict.state] == RANK[worst_state] and verdict.state != "available" and not culprit
                ):
                    worst_state = verdict.state
                    culprit = verdict.culprits
                    cause_group = (node.id, group_key)
                if group.policy != "OPTIONAL" and verdict.state == "available":
                    degraded_providers = [
                        p
                        for p in group.providers
                        if states[p.id] in ("degraded", "unavailable")
                    ]
                    if degraded_providers:
                        preserved[(node.id, group_key)] = {
                            "component_id": node.id,
                            "component_name": node.name,
                            "group_key": group_key,
                            "policy": group.policy,
                            "threshold": group.threshold if group.policy == "CUSTOM_THRESHOLD" else None,
                            "failed_providers": [
                                {"id": p.id, "name": p.name, "state": states[p.id]}
                                for p in degraded_providers
                            ],
                            "available_providers": [
                                {"id": p.id, "name": p.name}
                                for p in group.providers
                                if states[p.id] == "available"
                            ],
                            "explanation": (
                                f"'{node.name}' remained available because requirement group "
                                f"'{group_key}' ({group.policy}) was still satisfied by an "
                                "alternative provider."
                            ),
                        }

            if RANK[worst_state] > RANK[current]:
                states[node.id] = worst_state
                changed = True
                event_seq += 1
                chosen = ""
                for cid in sorted(culprit, key=lambda c: (graph.nodes[c].name, c)):
                    if states[cid] != "available":
                        chosen = cid
                        break
                if not chosen and culprit:
                    chosen = sorted(culprit)[0]
                if chosen:
                    parent[node.id] = chosen
                depth[node.id] = 1 + max((depth.get(c, 0) for c in culprit), default=0)
                group = graph.groups[cause_group] if cause_group else None
                change_events.append(
                    {
                        "seq": event_seq,
                        "kind": "propagation",
                        "component_id": node.id,
                        "component_name": node.name,
                        "component_type": node.type,
                        "from_state": current,
                        "to_state": worst_state,
                        "group_key": cause_group[1] if cause_group else None,
                        "policy": group.policy if group else None,
                        "threshold": group.threshold if group else None,
                        "cause_component_ids": culprit,
                        "cause_components": [
                            {"id": c, "name": graph.nodes[c].name, "state": states[c]}
                            for c in culprit
                        ],
                        "reason": _explain_change(graph, node, group, culprit, states)
                        if group
                        else "State changed.",
                        "depth": depth[node.id],
                    }
                )
        if not changed:
            break

    if iterations >= max_iterations and change_events:
        warnings.append(
            {
                "code": "iteration_limit",
                "component_id": "",
                "message": "The engine reached its iteration guard; treat this result as incomplete.",
            }
        )

    def build_path(node_id: str) -> list[str]:
        chain = [node_id]
        seen = {node_id}
        current = node_id
        while current in parent:
            nxt = parent[current]
            if nxt in seen:
                break
            chain.append(nxt)
            seen.add(nxt)
            current = nxt
        chain.reverse()
        return chain

    component_states = []
    for node in ordered_nodes:
        final = states[node.id]
        changed_from_baseline = RANK[final] > RANK[baseline[node.id]]
        path = build_path(node.id) if changed_from_baseline else []
        component_states.append(
            {
                "id": node.id,
                "name": node.name,
                "type": node.type,
                "criticality": node.criticality,
                "owner": node.owner,
                "tags": list(node.tags),
                "environment_id": node.environment_id,
                "baseline_state": baseline[node.id],
                "state": final,
                "affected": changed_from_baseline,
                "severity": "failed" if final == "unavailable" else ("degraded" if final == "degraded" else "available"),
                "is_initial": node.id in initial_ids,
                "depth": depth.get(node.id, 0) if changed_from_baseline else 0,
                "path": path,
                "path_names": [graph.nodes[p].name for p in path],
                "cause": next(
                    (e for e in change_events if e["component_id"] == node.id), None
                ),
                "pre_existing": RANK[baseline[node.id]] > 0,
            }
        )

    affected_components = [c for c in component_states if c["affected"]]
    failed = [c for c in affected_components if c["state"] == "unavailable"]
    degraded = [c for c in affected_components if c["state"] == "degraded"]
    initial_nodes = [c for c in component_states if c["is_initial"]]
    direct = [
        c
        for c in affected_components
        if not c["is_initial"] and c["depth"] == 1
    ]
    indirect = [
        c for c in affected_components if not c["is_initial"] and c["depth"] > 1
    ]

    operation_states = []
    for op in graph.operations():
        final = states[op.id]
        changed_from_baseline = RANK[final] > RANK[baseline[op.id]]
        path = build_path(op.id) if changed_from_baseline else []
        operation_states.append(
            {
                "id": op.id,
                "name": op.name,
                "criticality": op.criticality,
                "owner": op.owner,
                "baseline_state": baseline[op.id],
                "state": final,
                "status": "unavailable" if final == "unavailable" else ("degraded" if final == "degraded" else "available"),
                "affected": changed_from_baseline,
                "path": path,
                "path_names": [graph.nodes[p].name for p in path],
                "cause": next(
                    (e for e in change_events if e["component_id"] == op.id), None
                ),
            }
        )

    counts = {
        "total_components": len(component_states),
        "affected_components": len(affected_components),
        "failed_components": len(failed),
        "degraded_components": len(degraded),
        "unaffected_components": len(component_states) - len(affected_components),
        "initial_failures": len([c for c in initial_nodes if c["state"] == "unavailable"]),
        "directly_affected": len(direct),
        "indirectly_affected": len(indirect),
        "critical_affected": len(
            [c for c in affected_components if c["criticality"] == "critical"]
        ),
        "business_operations": len(operation_states),
        "affected_operations": len([o for o in operation_states if o["affected"]]),
        "max_depth": max((c["depth"] for c in affected_components), default=0),
    }

    impact = classify_impact(counts, operation_states, component_states)

    # Recovery scenarios: a component already failed in the declared model is restored.
    # Report what the incident would have affected without the restoration.
    recovered_components: list[dict] = []
    if improved_ids and not _probe:
        probe = simulate(
            graph,
            [],
            scenario_name="pre-recovery baseline",
            engine_version=engine_version,
            _probe=True,
        )
        final_unavailable = {
            c["id"] for c in component_states if c["state"] != "available"
        }
        recovered_components = [
            {
                "id": c["id"],
                "name": c["name"],
                "state_before": c["state"],
                "state_after": next(
                    (n["state"] for n in component_states if n["id"] == c["id"]), "available"
                ),
            }
            for c in probe["components"]
            if c["affected"] and c["id"] not in final_unavailable
        ]
        for cid in improved_ids:
            recovered_components.append(
                {
                    "id": cid,
                    "name": graph.nodes[cid].name,
                    "state_before": baseline[cid],
                    "state_after": states[cid],
                }
            )
        assumptions.append(
            "Recovery overrides restore the listed components before propagation; downstream "
            "components were re-evaluated against the restored availability."
        )

    duration_ms = int((time.perf_counter() - started) * 1000)
    edges_responsible = []
    for event in change_events:
        for cid in event["cause_component_ids"]:
            edges_responsible.append(
                {
                    "source_id": event["component_id"],
                    "target_id": cid,
                    "group_key": event["group_key"],
                    "policy": event["policy"],
                    "effect": event["to_state"],
                }
            )

    result = {
        "simulation_id": simulation_id,
        "scenario_name": scenario_name,
        "scenario_description": scenario_description,
        "engine_version": engine_version,
        "graph_version": graph.version,
        "environment": environment_name,
        "started_at": datetime.now(timezone.utc).isoformat(),
        "duration_ms": duration_ms,
        "iterations": iterations,
        "initial_conditions": initial_events,
        "components": component_states,
        "component_states": component_states,
        "operations": operation_states,
        "affected_components": affected_components,
        "unaffected_components": [c for c in component_states if not c["affected"]],
        "directly_affected": direct,
        "indirectly_affected": indirect,
        "propagation_events": change_events,
        "propagation_paths": [
            {
                "component_id": c["id"],
                "component_name": c["name"],
                "path": c["path"],
                "path_names": c["path_names"],
                "depth": c["depth"],
                "state": c["state"],
                "explanation": _path_explanation(graph, c, change_events),
            }
            for c in affected_components
            if c["path"]
        ],
        "preserved_alternatives": sorted(preserved.values(), key=lambda p: (p["component_name"], p["group_key"])),
        "responsible_edges": edges_responsible,
        "counts": counts,
        "impact": impact,
        "assumptions": assumptions,
        "recovered_components": recovered_components,
        "validation_warnings": warnings,
        "dependency_semantics": "source depends on target; failure propagates target -> source",
    }
    result["result_hash"] = result_hash(result)
    return result


def _explain_change(graph: Graph, node, group, culprit: list[str], states: dict[str, str]) -> str:
    if group is None:
        return "State changed."
    provider_text = ", ".join(
        f"{graph.nodes[c].name} ({states[c]})" for c in sorted(culprit)
    )
    if group.policy == "ALL_REQUIRED":
        return (
            f"All dependencies in requirement group '{group.group_key}' must be available; "
            f"{provider_text} was not."
        )
    if group.policy == "ANY_REQUIRED":
        return (
            f"Requirement group '{group.group_key}' needs at least one available provider; "
            f"none remained usable ({provider_text})."
        )
    if group.policy == "CUSTOM_THRESHOLD":
        available = sum(1 for p in group.providers if states[p.id] == "available")
        usable = sum(1 for p in group.providers if states[p.id] in ("available", "degraded"))
        return (
            f"Requirement group '{group.group_key}' requires {group.threshold} usable "
            f"provider(s); {usable} usable and {available} fully available remained."
        )
    return "State changed."


def _path_explanation(graph: Graph, component: dict, events: list[dict]) -> str:
    if not component["path"]:
        return "No propagation path."
    names = " → ".join(
        f"{n} [{graph.nodes[i].type}]" for i, n in zip(component["path"], component["path_names"])
    )
    cause = component.get("cause")
    tail = f" {cause['reason']}" if cause and cause.get("reason") else ""
    return f"{names}.{tail}"
