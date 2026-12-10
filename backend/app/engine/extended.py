"""Deterministic extensions: compiled graphs, shared fate, model debt,
temporal exposure and seeded stress testing.

Nothing here predicts real availability. Every output is derived from the
modelled graph, declared attributes and an explicit seed, and says so.
"""
from __future__ import annotations

import hashlib
import random
from dataclasses import dataclass
from typing import Any

from .graph import Graph, find_cycles, validate_graph
from .propagation import BASELINE, simulate

_COMPILE_CACHE: dict[str, "CompiledGraph"] = {}
_CACHE_LIMIT = 32


@dataclass(frozen=True)
class CompiledGraph:
    version: str
    node_order: tuple[str, ...]
    group_order: tuple[tuple[str, str], ...]
    cycles: tuple[tuple[str, ...], ...]
    errors: tuple[dict, ...]
    warnings: tuple[dict, ...]


def compile_graph(graph: Graph) -> CompiledGraph:
    """Return a deterministic evaluation view of the graph.

    Cached by graph version, so repeated analyses skip validation and sorting.
    The cache is bounded; it never changes the result of an analysis.
    """
    cached = _COMPILE_CACHE.get(graph.version)
    if cached is not None:
        return cached
    errors, warnings = validate_graph(graph)
    compiled = CompiledGraph(
        version=graph.version,
        node_order=tuple(n.id for n in sorted(graph.nodes.values(), key=lambda n: (n.name, n.id))),
        group_order=tuple(sorted(graph.groups)),
        cycles=tuple(tuple(cycle) for cycle in find_cycles(graph)),
        errors=tuple(errors),
        warnings=tuple(warnings),
    )
    if len(_COMPILE_CACHE) >= _CACHE_LIMIT:
        _COMPILE_CACHE.pop(next(iter(_COMPILE_CACHE)))
    _COMPILE_CACHE[graph.version] = compiled
    return compiled


def shared_fate(graph: Graph, memberships: dict[str, list[dict]]) -> list[dict]:
    """Find redundant-looking groups whose providers share a failure domain."""
    findings: list[dict] = []

    def domains(component_id: str) -> set[str]:
        return {d["domain_id"] for d in memberships.get(component_id, [])}

    for (source_id, group_key), group in sorted(graph.groups.items()):
        if group.policy == "OPTIONAL" or len(group.edges) < 2:
            continue
        shared: dict[str, list[str]] = {}
        for edge in group.edges:
            for domain_id in domains(edge.target_id):
                shared.setdefault(domain_id, []).append(graph.nodes[edge.target_id].name)
        correlated = {
            domain_id: names for domain_id, names in shared.items() if len(names) >= 2
        }
        if not correlated:
            continue
        findings.append(
            {
                "id": hashlib.sha256(f"shared-fate:{source_id}:{group_key}:{graph.version}".encode()).hexdigest()[:16],
                "kind": "shared_fate",
                "severity": "high" if group.policy == "ANY_REQUIRED" else "medium",
                "component_id": source_id,
                "component_name": graph.nodes[source_id].name,
                "title": f"'{group_key}' alternates share a failure domain",
                "detail": {
                    "policy": group.policy,
                    "group_key": group_key,
                    "providers": [p.name for p in group.providers],
                    "correlated_domains": correlated,
                    "why": (
                        "Two or more providers in this requirement group belong to the same "
                        "declared failure domain, so a domain outage can remove every "
                        "alternative at once."
                    ),
                    "recommendation": (
                        "Move one provider into an independently operated domain before "
                        "relying on this group for redundancy."
                    ),
                },
            }
        )

    for node in graph.infrastructure_nodes():
        node_domains = domains(node.id)
        if not node_domains:
            continue
        ops = _reachable_operations(graph, node.id)
        if not ops:
            continue
        for domain_id in sorted(node_domains):
            findings.append(
                {
                    "id": hashlib.sha256(f"domain-path:{node.id}:{domain_id}:{graph.version}".encode()).hexdigest()[:16],
                    "kind": "domain_concentration",
                    "severity": "high" if node.criticality == "critical" else "medium",
                    "component_id": node.id,
                    "component_name": node.name,
                    "title": f"{node.name} exposes operations through one failure domain",
                    "detail": {
                        "domain_id": domain_id,
                        "operations_in_scope": ops,
                        "recommendation": (
                            "Add a path to these operations that does not traverse this domain."
                        ),
                    },
                }
            )
    return findings


def _reachable_operations(graph: Graph, start_id: str) -> list[str]:
    seen: set[str] = set()
    stack = [start_id]
    found: set[str] = set()
    while stack:
        current = stack.pop()
        if current in seen:
            continue
        seen.add(current)
        for dependent in graph.dependents.get(current, []):
            if graph.nodes[dependent].is_operation:
                found.add(graph.nodes[dependent].name)
            stack.append(dependent)
    return sorted(found)


def model_debt(
    graph: Graph,
    provenance: dict[str, dict],
    *,
    stale_days: int = 90,
    now_iso: str | None = None,
) -> dict:
    """Coverage and confidence metrics. Missing data is reported as unknown."""
    import datetime as _dt

    now = _dt.datetime.fromisoformat(now_iso) if now_iso else _dt.datetime.now(_dt.timezone.utc)
    components = list(graph.nodes.values())
    operations = [n for n in components if n.is_operation]
    with_dependencies = [n for n in components if graph.providers.get(n.id)]
    provenance_rows = [provenance.get(n.id, {}) for n in components]
    sourced = [row for row in provenance_rows if row.get("source")]
    confirmed = [row for row in provenance_rows if row.get("confidence") == "confirmed"]
    unknown_status = [n for n in components if n.status == "unknown"]
    stale: list[str] = []
    for node in components:
        verified = provenance.get(node.id, {}).get("last_verified_at")
        if not verified:
            continue
        try:
            verified_at = _dt.datetime.fromisoformat(verified)
        except ValueError:
            continue
        if verified_at.tzinfo is None:
            verified_at = verified_at.replace(tzinfo=_dt.timezone.utc)
        if (now - verified_at).days > stale_days:
            stale.append(node.name)

    total = max(len(components), 1)
    return {
        "coverage": {
            "components": len(components),
            "components_with_dependencies": len(with_dependencies),
            "operations": len(operations),
            "operations_with_path": len([o for o in operations if graph.providers.get(o.id)]),
            "with_provenance": len(sourced),
            "confirmed": len(confirmed),
            "unknown_status": len(unknown_status),
            "stale_imports": len(stale),
        },
        "ratios": {
            "dependency_coverage": round(len(with_dependencies) / total, 3),
            "operation_coverage": round(
                len([o for o in operations if graph.providers.get(o.id)]) / max(len(operations), 1), 3
            ),
            "provenance_coverage": round(len(sourced) / total, 3),
            "confidence_ratio": round(len(confirmed) / total, 3),
        },
        "unknown_status_components": [n.name for n in unknown_status],
        "stale_components": stale,
        "note": (
            "Coverage describes the model, not production. Unverified elements are "
            "reported as unknown, never assumed healthy."
        ),
    }


def temporal_impact(
    result: dict,
    recovery_minutes: dict[str, int | None],
    rto_minutes: dict[str, int | None],
    service_of_operation: dict[str, str],
) -> dict:
    """Model-implied recovery times from declared MTTR and RTO attributes."""
    rows = []
    for operation in result.get("operations", []):
        if not operation.get("affected"):
            continue
        path = operation.get("path") or [operation["id"]]
        recovery = 0
        for component_id in path:
            minutes = recovery_minutes.get(component_id)
            if minutes is None:
                recovery = None
                break
            recovery += int(minutes)
        service = service_of_operation.get(operation["id"])
        rto = rto_minutes.get(service) if service else None
        if recovery is None:
            verdict = "not_quantified"
        elif rto is None:
            verdict = "rto_not_declared"
        else:
            verdict = "breach" if recovery > rto else "within_rto"
        rows.append(
            {
                "operation_id": operation["id"],
                "operation_name": operation["name"],
                "service": service,
                "path": operation.get("path_names") or [operation["name"]],
                "modelled_recovery_minutes": recovery,
                "rto_minutes": rto,
                "verdict": verdict,
            }
        )
    rows.sort(key=lambda row: (row["verdict"] != "breach", row["operation_name"]))
    return {
        "rows": rows,
        "breaches": [row for row in rows if row["verdict"] == "breach"],
        "not_quantified": [row["operation_name"] for row in rows if row["verdict"] != "breach" and row["verdict"] != "within_rto"],
        "assumptions": [
            "Recovery time is the sum of declared MTTR values along the modelled failure path.",
            "No detection, failover or restore dependency is simulated beyond that sum.",
        ],
    }


def monte_carlo(
    graph: Graph,
    priors: dict[str, float],
    *,
    runs: int = 200,
    seed: int = 0,
) -> dict:
    """Seeded independent-failure stress test over declared priors.

    Refuses to run without priors. Results are model-implied, not forecasts.
    """
    if not priors:
        raise ValueError("Priors are required. Declare a failure probability per component.")
    bounded_runs = max(1, min(int(runs), 2000))
    rng = random.Random(seed)
    operations_hit: dict[str, int] = {}
    component_hits: dict[str, int] = {}
    worst_case: dict | None = None
    infrastructure = graph.infrastructure_nodes()
    for _ in range(bounded_runs):
        initial = [
            {"component_id": node.id, "state": "unavailable"}
            for node in infrastructure
            if rng.random() < float(priors.get(node.id, 0.0))
        ]
        if not initial:
            continue
        result = simulate(graph, initial, scenario_name="Probabilistic sample")
        for operation in result["operations"]:
            if operation["affected"]:
                operations_hit[operation["name"]] = operations_hit.get(operation["name"], 0) + 1
        for component in result["affected_components"]:
            component_hits[component["name"]] = component_hits.get(component["name"], 0) + 1
        current = (len(initial), result["counts"]["affected_operations"], result["counts"]["affected_components"])
        if worst_case is None or current > worst_case["_rank"]:
            worst_case = {
                "_rank": current,
                "initial_failures": [item["component_id"] for item in initial],
                "affected_operations": result["counts"]["affected_operations"],
                "affected_components": result["counts"]["affected_components"],
            }
    worst_case = worst_case or {
        "initial_failures": [],
        "affected_operations": 0,
        "affected_components": 0,
    }
    worst_case.pop("_rank", None)
    operation_rows = sorted(
        (
            {"name": name, "hit_rate": round(hits / bounded_runs, 4)}
            for name, hits in operations_hit.items()
        ),
        key=lambda row: (-row["hit_rate"], row["name"]),
    )
    return {
        "runs": bounded_runs,
        "seed": seed,
        "priors": priors,
        "operation_exposure": operation_rows,
        "component_exposure": sorted(
            (
                {"name": name, "hit_rate": round(hits / bounded_runs, 4)}
                for name, hits in component_hits.items()
            ),
            key=lambda row: (-row["hit_rate"], row["name"]),
        ),
        "worst_case": worst_case,
        "note": (
            "Model-implied. Each run fails components independently using only the "
            "declared priors; the seed reproduces the sample exactly."
        ),
    }
