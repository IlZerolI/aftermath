"""Deterministic analytics built on top of the propagation engine.

Every finding is derived from graph structure and simulation output. Nothing in
this module guesses at real-world availability, recovery times or SLAs: scores
are explicitly decomposed into the factors that produced them.
"""
from __future__ import annotations

import hashlib
from typing import Any

from .graph import Graph, find_cycles, longest_dependency_depth, validate_graph
from .propagation import BASELINE, RANK, evaluate_group, simulate


def _op_summary(result: dict) -> dict[str, Any]:
    ops = [o for o in result["operations"] if o["affected"]]
    return {
        "operations": [
            {"id": o["id"], "name": o["name"], "criticality": o["criticality"], "state": o["state"]}
            for o in sorted(ops, key=lambda o: (o["criticality"] != "critical", o["name"]))
        ],
        "critical_operations": [o["name"] for o in ops if o["criticality"] == "critical"],
        "operation_count": len(ops),
    }


def blast_radius(graph: Graph) -> dict:
    """Hypothetical single-component failure analysis for every infrastructure node."""
    rows: list[dict] = []
    direct_counts = {nid: len(graph.dependents.get(nid, [])) for nid in graph.nodes}
    for node in graph.infrastructure_nodes():
        result = simulate(
            graph,
            [{"component_id": node.id, "state": "unavailable"}],
            scenario_name=f"Blast radius: {node.name}",
        )
        counts = result["counts"]
        ops = _op_summary(result)
        affected = [c for c in result["affected_components"]]
        critical_affected = [
            c["name"] for c in affected if c["criticality"] == "critical"
        ]
        # Transparent, documented ordering factors (no opaque risk score).
        exposure = (
            ops["operation_count"] * 10
            + len(ops["critical_operations"]) * 15
            + counts["affected_components"] * 2
            + counts["critical_affected"] * 4
            + counts["max_depth"]
        )
        rows.append(
            {
                "component_id": node.id,
                "name": node.name,
                "type": node.type,
                "criticality": node.criticality,
                "status": node.status,
                "owner": node.owner,
                "direct_dependents": direct_counts[node.id],
                "affected_components": counts["affected_components"],
                "failed_components": counts["failed_components"],
                "degraded_components": counts["degraded_components"],
                "critical_affected": counts["critical_affected"],
                "max_depth": counts["max_depth"],
                "operations_affected": ops["operation_count"],
                "affected_operations": ops["operations"],
                "critical_operations_affected": ops["critical_operations"],
                "preserved_alternatives": len(result["preserved_alternatives"]),
                "impact_classification": result["impact"]["classification"],
                "exposure_factors": {
                    "operation_count": ops["operation_count"],
                    "critical_operation_count": len(ops["critical_operations"]),
                    "affected_component_count": counts["affected_components"],
                    "critical_component_count": counts["critical_affected"],
                    "maximum_depth": counts["max_depth"],
                    "formula": "operations*10 + critical_operations*15 + affected*2 + critical_affected*4 + max_depth",
                    "exposure_value": exposure,
                    "note": (
                        "Ranking heuristic weighing modelled business impact and propagation "
                        "depth. It is not an objective probability or monetary risk score."
                    ),
                },
                "evidence": {
                    "direct_dependents": [
                        graph.nodes[d].name for d in sorted(graph.dependents.get(node.id, []))
                    ],
                    "critical_components_affected": critical_affected,
                },
            }
        )
    rows.sort(
        key=lambda r: (
            r["exposure_factors"]["exposure_value"],
            r["affected_components"],
            r["name"],
        ),
        reverse=True,
    )
    for index, row in enumerate(rows, start=1):
        row["rank"] = index
    return {
        "graph_version": graph.version,
        "total_analysed": len(rows),
        "ranking": rows,
        "methodology": (
            "Each infrastructure component was failed independently in the deterministic engine "
            "against the current graph. Rows show only developed consequences. Ranking uses the "
            "documented exposure factors in each row; it is a comparative heuristic, not a "
            "measured probability."
        ),
    }


def _link_breaks_without(graph: Graph, source_id: str, group_key: str, removed_id: str) -> tuple[bool, dict]:
    group = graph.groups[(source_id, group_key)]
    if group.policy == "OPTIONAL":
        return False, {}
    states = {nid: BASELINE.get(n.status, "available") for nid, n in graph.nodes.items()}
    states[removed_id] = "unavailable"
    verdict = evaluate_group(graph, source_id, group_key, states)
    return verdict.state == "unavailable", verdict.numbers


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
                found.add(dependent)
            stack.append(dependent)
    return sorted(found)


def spof_analysis(graph: Graph) -> dict:
    """Identify components whose loss breaks business operations with no usable alternative."""
    findings: list[dict] = []
    for node in graph.infrastructure_nodes():
        result = simulate(
            graph,
            [{"component_id": node.id, "state": "unavailable"}],
            scenario_name=f"SPOF check: {node.name}",
        )
        affected_ops = [o for o in result["operations"] if o["affected"]]
        if not affected_ops:
            continue
        break_links: list[dict] = []
        for source_id, group_key in sorted(graph.groups):
            group = graph.groups[(source_id, group_key)]
            if group.policy == "OPTIONAL":
                continue
            if all(e.target_id != node.id for e in group.edges):
                continue
            breaks, numbers = _link_breaks_without(graph, source_id, group_key, node.id)
            if not breaks:
                continue
            alternatives = [
                p.name
                for p in group.providers
                if p.id != node.id and BASELINE.get(p.status, "available") == "available"
            ]
            if alternatives:
                # An alternative exists at baseline: this is not a single point of failure.
                continue
            break_links.append(
                {
                    "dependent_component": graph.nodes[source_id].name,
                    "dependent_component_id": source_id,
                    "group_key": group_key,
                    "policy": group.policy,
                    "threshold": group.threshold if group.policy == "CUSTOM_THRESHOLD" else None,
                    "providers": [p.name for p in group.providers],
                    "numbers": numbers,
                    "explanation": (
                        f"'{graph.nodes[source_id].name}' loses requirement group '{group_key}' "
                        f"because '{node.name}' is its only usable provider "
                        f"({group.policy})."
                    ),
                }
            )
        if not break_links:
            continue
        affected_names = sorted({o["name"] for o in affected_ops})
        critical_ops = [o["name"] for o in affected_ops if o["criticality"] == "critical"]
        severity = "critical" if critical_ops else ("high" if affected_ops else "medium")
        reachable = _reachable_operations(graph, node.id)
        findings.append(
            {
                "id": hashlib.sha256(f"spof:{node.id}:{graph.version}".encode()).hexdigest()[:16],
                "kind": "single_point_of_failure",
                "component_id": node.id,
                "component_name": node.name,
                "component_type": node.type,
                "criticality": node.criticality,
                "severity": severity,
                "title": f"{node.name} is a single point of failure",
                "direct_dependents": sorted(
                    graph.nodes[d].name for d in graph.dependents.get(node.id, [])
                ),
                "affected_operations": affected_names,
                "critical_operations": critical_ops,
                "break_links": break_links,
                "operations_in_scope": [graph.nodes[o].name for o in reachable],
                "why": (
                    f"Failing '{node.name}' leaves {len(affected_names)} business operation(s) "
                    f"unavailable and every affected requirement group has no usable alternative "
                    "provider in the modelled graph."
                ),
                "evidence": {
                    "simulation_affected_components": result["counts"]["affected_components"],
                    "simulation_impact": result["impact"]["classification"],
                    "dependency_groups_without_alternative": len(break_links),
                },
            }
        )
    findings.sort(
        key=lambda f: (
            {"critical": 0, "high": 1, "medium": 2, "low": 3}[f["severity"]],
            -len(f["affected_operations"]),
            f["component_name"],
        )
    )
    for finding in findings:
        finding["recommendation"] = _spof_recommendation(finding)
    return {
        "graph_version": graph.version,
        "findings": findings,
        "count": len(findings),
        "methodology": (
            "A component is reported only when (1) failing it makes at least one business "
            "operation unavailable in the engine, and (2) at least one affected requirement "
            "group has no other provider that is usable at current status. Components with a "
            "healthy alternative provider are not reported."
        ),
    }


def _spof_recommendation(finding: dict) -> str:
    links = finding["break_links"]
    groups = sorted({link["group_key"] for link in links})
    dependents = finding["direct_dependents"]
    return (
        f"Introduce an independently available provider for requirement group(s) "
        f"{', '.join(repr(g) for g in groups)} used by {', '.join(dependents[:3])}"
        f"{' and others' if len(dependents) > 3 else ''}, then set the group policy to "
        "ANY_REQUIRED (with at least two providers) or CUSTOM_THRESHOLD so availability "
        "survives the loss of this component. Validate with a repeat simulation."
    )


def resilience_analysis(graph: Graph) -> dict:
    errors, warnings = validate_graph(graph)
    spof = spof_analysis(graph)
    findings: list[dict] = []
    for item in spof["findings"]:
        findings.append(
            {
                "id": item["id"],
                "kind": "single_point_of_failure",
                "severity": item["severity"],
                "component_id": item["component_id"],
                "component_name": item["component_name"],
                "title": item["title"],
                "detail": {
                    "why": item["why"],
                    "affected_operations": item["affected_operations"],
                    "break_links": item["break_links"],
                    "recommendation": item["recommendation"],
                },
            }
        )

    critical_ops = {op.id for op in graph.operations() if op.criticality == "critical"}

    for (source_id, group_key), group in sorted(graph.groups.items()):
        if group.policy == "OPTIONAL":
            continue
        source = graph.nodes[source_id]
        usable = [p for p in group.providers if BASELINE.get(p.status, "available") == "available"]
        threshold = group.threshold if group.policy == "CUSTOM_THRESHOLD" else 1
        needs_redundancy = (
            len(group.providers) == 1
            or len(usable) < threshold + 1
            or (group.policy == "ALL_REQUIRED" and len(group.providers) > 1)
        )
        if not needs_redundancy:
            continue
        scope = _reachable_operations(graph, source_id)
        if not scope and not source.is_operation:
            continue
        ops_in_scope = [graph.nodes[o] for o in scope]
        has_critical = any(o.id in critical_ops for o in ops_in_scope) or source.id in critical_ops
        findings.append(
            {
                "id": hashlib.sha256(f"redundancy:{source_id}:{group_key}:{graph.version}".encode()).hexdigest()[:16],
                "kind": "missing_redundancy",
                "severity": "high" if has_critical else "medium",
                "component_id": source_id,
                "component_name": source.name,
                "title": f"'{group_key}' on {source.name} has no spare provider",
                "detail": {
                    "policy": group.policy,
                    "threshold": group.threshold if group.policy == "CUSTOM_THRESHOLD" else None,
                    "providers": [p.name for p in group.providers],
                    "usable_providers": [p.name for p in usable],
                    "affected_operations": [o.name for o in ops_in_scope],
                    "recommendation": (
                        f"Add an independently available provider to requirement group "
                        f"'{group_key}' of {source.name} and use ANY_REQUIRED or a "
                        f"CUSTOM_THRESHOLD with spare capacity."
                    ),
                },
            }
        )

    for node in graph.infrastructure_nodes():
        dependents = sorted(graph.dependents.get(node.id, []))
        if len(dependents) < 3:
            continue
        scope = _reachable_operations(graph, node.id)
        findings.append(
            {
                "id": hashlib.sha256(f"concentration:{node.id}:{graph.version}".encode()).hexdigest()[:16],
                "kind": "dependency_concentration",
                "severity": "high" if node.criticality == "critical" else "medium",
                "component_id": node.id,
                "component_name": node.name,
                "title": f"{node.name} supports {len(dependents)} direct dependents",
                "detail": {
                    "dependents": [graph.nodes[d].name for d in dependents],
                    "operations_in_scope": [graph.nodes[o].name for o in scope],
                    "recommendation": (
                        f"Review whether {node.name} needs partitioning or an independently "
                        f"operated failover path. {len(dependents)} direct dependents share this "
                        "component, so its maintenance window is organisationally expensive."
                    ),
                },
            }
        )

    for op in graph.operations():
        if not graph.providers.get(op.id):
            findings.append(
                {
                    "id": hashlib.sha256(f"uncovered:{op.id}:{graph.version}".encode()).hexdigest()[:16],
                    "kind": "unmodelled_operation",
                    "severity": "low",
                    "component_id": op.id,
                    "component_name": op.name,
                    "title": f"{op.name} has no supporting dependencies",
                    "detail": {
                        "recommendation": (
                            "Model the services this operation needs so simulations can show "
                            "its exposure. Until then, no failure can be traced to it."
                        )
                    },
                }
            )

    max_depth = longest_dependency_depth(graph)
    if max_depth >= 4:
        findings.append(
            {
                "id": hashlib.sha256(f"depth:{graph.version}:{max_depth}".encode()).hexdigest()[:16],
                "kind": "deep_dependency_chain",
                "severity": "medium" if max_depth < 6 else "high",
                "component_id": None,
                "component_name": None,
                "title": f"Dependency chains reach {max_depth} levels",
                "detail": {
                    "max_depth": max_depth,
                    "recommendation": (
                        "Long chains make failures harder to localise and increase propagation "
                        "surface. Consider whether intermediate layers add capability or only pass "
                        "through availability requirements."
                    ),
                },
            }
        )

    for cycle in find_cycles(graph):
        names = [graph.nodes[c].name for c in cycle]
        findings.append(
            {
                "id": hashlib.sha256(f"cycle:{','.join(cycle)}:{graph.version}".encode()).hexdigest()[:16],
                "kind": "dependency_cycle",
                "severity": "low",
                "component_id": cycle[0],
                "component_name": graph.nodes[cycle[0]].name,
                "title": "Circular dependency: " + ", ".join(names),
                "detail": {
                    "cycle": names,
                    "recommendation": (
                        "Confirm the cycle is intentional (for example a mutual health check). "
                        "The engine handles it deterministically, but cycles complicate reasoning "
                        "and can hide the true root failure."
                    ),
                },
            }
        )

    order = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    findings.sort(key=lambda f: (order[f["severity"]], f["kind"], f["title"]))
    counts = {severity: sum(1 for f in findings if f["severity"] == severity) for severity in order}
    return {
        "graph_version": graph.version,
        "findings": findings,
        "summary": {
            "count": len(findings),
            "by_severity": counts,
            "by_kind": {
                kind: sum(1 for f in findings if f["kind"] == kind)
                for kind in sorted({f["kind"] for f in findings})
            },
            "max_dependency_depth": max_depth,
        },
        "validation": {"errors": errors, "warnings": warnings},
        "methodology": (
            "Findings are derived from dependency groups, simulated single-component failures "
            "and graph structure. They describe the model, not measured production availability."
        ),
    }


def compare_simulations(results: list[dict]) -> dict:
    """Compare two or more stored simulation results by component and operation."""
    if len(results) < 2:
        raise ValueError("At least two simulation results are required to compare.")
    names = [r["scenario_name"] for r in results]
    ids = [r["simulation_id"] for r in results]
    component_ids: set[str] = set()
    operation_ids: set[str] = set()
    by_sim_components = []
    by_sim_ops = []
    for result in results:
        comp = {c["id"]: c for c in result["components"]}
        ops = {o["id"]: o for o in result["operations"]}
        by_sim_components.append(comp)
        by_sim_ops.append(ops)
        component_ids.update(comp)
        operation_ids.update(ops)

    first = by_sim_components[0]
    component_matrix = []
    for cid in component_ids:
        reference = next((c[cid] for c in by_sim_components if cid in c), None)
        row = {
            "id": cid,
            "name": reference["name"] if reference else cid,
            "type": reference["type"] if reference else "unknown",
            "criticality": reference["criticality"] if reference else "medium",
            "states": [
                (by_sim_components[i].get(cid, {}).get("state", "available"), by_sim_components[i].get(cid, {}).get("affected", False))
                for i in range(len(results))
            ],
        }
        row["differing"] = len({state for state, _ in row["states"]}) > 1
        component_matrix.append(row)

    operation_reference = next((o for o in by_sim_ops if o), {})
    operation_matrix = []
    for oid in operation_ids:
        ref = operation_reference.get(oid, {})
        row = {
            "id": oid,
            "name": ref.get("name", oid),
            "criticality": ref.get("criticality", "medium"),
            "states": [
                by_sim_ops[i].get(oid, {}).get("state", "available") for i in range(len(results))
            ],
        }
        row["differing"] = len(set(row["states"])) > 1
        operation_matrix.append(row)

    counts = [
        {
            "simulation_id": r["simulation_id"],
            "name": r["scenario_name"],
            "impact": r["impact"]["classification"],
            "affected_components": r["counts"]["affected_components"],
            "affected_operations": r["counts"]["affected_operations"],
            "critical_affected": r["counts"]["critical_affected"],
            "graph_version": r["graph_version"],
        }
        for r in results
    ]

    preserved = {}
    for result in results:
        for item in result.get("preserved_alternatives", []):
            preserved[(item["component_id"], item["group_key"])] = item

    differing_components = [c for c in component_matrix if c["differing"]]
    only_first = [
        c["id"]
        for c in component_matrix
        if c["states"][0][1] and not any(state[1] for state in c["states"][1:])
    ]
    only_later = [
        c["id"]
        for c in component_matrix
        if not c["states"][0][1] and any(state[1] for state in c["states"][1:])
    ]

    return {
        "simulations": counts,
        "component_matrix": sorted(component_matrix, key=lambda c: (not c["differing"], c["name"])),
        "operation_matrix": sorted(operation_matrix, key=lambda c: (not c["differing"], c["name"])),
        "differences": {
            "differing_components": len(differing_components),
            "differing_operations": len([o for o in operation_matrix if o["differing"]]),
            "only_in_first": [first[c]["name"] for c in only_first if c in first],
            "only_in_later": [
                next((m[c]["name"] for m in by_sim_components if c in m), c) for c in only_later
            ],
        },
        "preserved_alternatives": sorted(
            preserved.values(), key=lambda p: (p["component_name"], p["group_key"])
        ),
        "largest_impact": max(counts, key=lambda c: (c["affected_operations"], c["affected_components"])),
        "graph_versions_differ": len({c["graph_version"] for c in counts}) > 1,
        "note": (
            "Comparison uses stored simulation outputs. When graph versions differ, differences "
            "may reflect infrastructure edits as well as scenario changes."
        ),
    }
