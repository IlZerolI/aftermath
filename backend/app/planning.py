"""Planning services: snapshots, failure domains, business impact, change
plans, recommendations, scenario suites, evidence packets and background jobs.

All analysis is deterministic and derived from stored graphs. No function here
writes to the live model except snapshot history and job records.
"""
from __future__ import annotations

import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import get_settings
from .db import SessionLocal
from .engine import build_graph, compare_simulations, resilience_analysis, simulate
from .engine.extended import compile_graph, model_debt, monte_carlo, shared_fate, temporal_impact
from .engine.graph import Edge, Node, validate_graph
from .models import (
    AnalysisJob,
    BusinessService,
    Component,
    ComponentStatusHistory,
    Dependency,
    Environment,
    FailureDomain,
    FailureDomainMember,
    GraphSnapshot,
    Report,
    Scenario,
    ScenarioSuite,
    ScenarioSuiteItem,
    SimulationRun,
    utcnow,
)
from .services import (
    Conflict,
    NotFound,
    get_workspace,
    graph_from_snapshot,
    iso,
    load_graph,
    run_simulation,
)

settings = get_settings()
_EFFORT_POINTS = {"S": 1, "M": 2, "L": 3}
_JOBS = ThreadPoolExecutor(max_workers=2, thread_name_prefix="aftermath-job")


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)


def _hash(value: Any) -> str:
    return hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()


# --------------------------------------------------------------------------
# Phase 1.1: graph snapshots
# --------------------------------------------------------------------------


def snapshot_dict(row: GraphSnapshot, *, include_graph: bool = False) -> dict:
    payload = {
        "id": row.id,
        "workspace_id": row.workspace_id,
        "environment_id": row.environment_id,
        "version_hash": row.version_hash,
        "reason": row.reason,
        "created_by": row.created_by,
        "component_count": row.component_count,
        "dependency_count": row.dependency_count,
        "validation_errors": row.validation_errors,
        "validation_warnings": row.validation_warnings,
        "created_at": iso(row.created_at),
    }
    if include_graph:
        payload["graph"] = row.canonical_json
    return payload


def record_snapshot(
    db: Session,
    workspace_id: str,
    environment_id: str,
    *,
    reason: str = "mutation",
    created_by: str = "system",
) -> GraphSnapshot | None:
    """Store an immutable model version. Identical versions are deduplicated."""
    graph = load_graph(db, workspace_id, environment_id)
    snapshot = graph.snapshot()
    version = graph.version
    existing = db.scalar(
        select(GraphSnapshot).where(
            GraphSnapshot.environment_id == environment_id,
            GraphSnapshot.version_hash == version,
        )
    )
    if existing is not None:
        return None
    errors, warnings = validate_graph(graph)
    row = GraphSnapshot(
        workspace_id=workspace_id,
        environment_id=environment_id,
        version_hash=version,
        canonical_json=snapshot,
        reason=reason,
        created_by=created_by,
        component_count=len(graph.nodes),
        dependency_count=len(graph.edges),
        validation_errors=errors,
        validation_warnings=warnings,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def snapshot_diff(first: GraphSnapshot, second: GraphSnapshot) -> dict:
    a = first.canonical_json or {"nodes": [], "dependencies": []}
    b = second.canonical_json or {"nodes": [], "dependencies": []}
    a_nodes = {n["id"]: n for n in a.get("nodes", [])}
    b_nodes = {n["id"]: n for n in b.get("nodes", [])}
    a_edges = {e["id"]: e for e in a.get("dependencies", [])}
    b_edges = {e["id"]: e for e in b.get("dependencies", [])}
    node_changes = []
    for node_id in sorted(set(a_nodes) | set(b_nodes)):
        before = a_nodes.get(node_id)
        after = b_nodes.get(node_id)
        if before is None:
            node_changes.append({"id": node_id, "change": "added", "after": after})
        elif after is None:
            node_changes.append({"id": node_id, "change": "removed", "before": before})
        elif before != after:
            fields = sorted(k for k in set(before) | set(after) if before.get(k) != after.get(k))
            node_changes.append(
                {"id": node_id, "change": "updated", "fields": fields, "before": before, "after": after}
            )
    edge_changes = []
    for edge_id in sorted(set(a_edges) | set(b_edges)):
        before = a_edges.get(edge_id)
        after = b_edges.get(edge_id)
        if before is None:
            edge_changes.append({"id": edge_id, "change": "added", "after": after})
        elif after is None:
            edge_changes.append({"id": edge_id, "change": "removed", "before": before})
        elif before != after:
            fields = sorted(k for k in set(before) | set(after) if before.get(k) != after.get(k))
            edge_changes.append(
                {"id": edge_id, "change": "updated", "fields": fields, "before": before, "after": after}
            )
    return {
        "first": snapshot_dict(first),
        "second": snapshot_dict(second),
        "nodes": node_changes,
        "dependencies": edge_changes,
        "summary": {
            "nodes_added": sum(1 for c in node_changes if c["change"] == "added"),
            "nodes_removed": sum(1 for c in node_changes if c["change"] == "removed"),
            "nodes_updated": sum(1 for c in node_changes if c["change"] == "updated"),
            "dependencies_added": sum(1 for c in edge_changes if c["change"] == "added"),
            "dependencies_removed": sum(1 for c in edge_changes if c["change"] == "removed"),
            "dependencies_updated": sum(1 for c in edge_changes if c["change"] == "updated"),
        },
    }


# --------------------------------------------------------------------------
# Phase 1.2-1.3: provenance, model debt, failure domains
# --------------------------------------------------------------------------


def provenance_map(db: Session, workspace_id: str, graph) -> dict[str, dict]:
    rows = db.scalars(
        select(Component).where(
            Component.workspace_id == workspace_id,
            Component.environment_id.in_({n.environment_id for n in graph.nodes.values()}),
        )
    ).all()
    return {
        row.id: {
            "source": row.provenance_source,
            "confidence": row.confidence,
            "external_id": row.external_id,
            "last_verified_at": iso(row.last_verified_at),
            "business_service_id": row.business_service_id,
        }
        for row in rows
    }


def domain_memberships(db: Session, environment_id: str) -> dict[str, list[dict]]:
    domains = db.scalars(
        select(FailureDomain).where(FailureDomain.environment_id == environment_id)
    ).all()
    by_id = {d.id: d for d in domains}
    members = db.scalars(
        select(FailureDomainMember).where(FailureDomainMember.domain_id.in_([d.id for d in domains]))
    ).all()
    result: dict[str, list[dict]] = {}
    for member in members:
        domain = by_id.get(member.domain_id)
        if domain is None:
            continue
        result.setdefault(member.component_id, []).append(
            {"domain_id": domain.id, "name": domain.name, "kind": domain.kind}
        )
    return result


def environment_risk(db: Session, workspace_id: str, environment_id: str) -> dict:
    graph = load_graph(db, workspace_id, environment_id)
    compiled = compile_graph(graph)
    memberships = domain_memberships(db, environment_id)
    debt = model_debt(graph, provenance_map(db, workspace_id, graph))
    shared = shared_fate(graph, memberships)
    return {
        "environment_id": environment_id,
        "graph_version": graph.version,
        "model_debt": debt,
        "shared_fate": shared,
        "compiled": {
            "nodes": len(compiled.node_order),
            "groups": len(compiled.group_order),
            "cycles": len(compiled.cycles),
            "validation_errors": len(compiled.errors),
            "validation_warnings": len(compiled.warnings),
        },
        "assumptions": [
            "Failure domains describe declared shared fate, not measured provider behaviour.",
        ],
    }


# --------------------------------------------------------------------------
# Phase 3: business impact and recovery objectives
# --------------------------------------------------------------------------


def _service_dict(service: BusinessService) -> dict:
    return {
        "id": service.id,
        "name": service.name,
        "owner": service.owner,
        "tier": service.tier,
        "description": service.description,
        "revenue_per_hour_range": (
            [service.revenue_per_hour_low, service.revenue_per_hour_high]
            if service.revenue_per_hour_low is not None or service.revenue_per_hour_high is not None
            else None
        ),
        "users_range": (
            [service.users_affected_low, service.users_affected_high]
            if service.users_affected_low is not None or service.users_affected_high is not None
            else None
        ),
        "regulatory_impact": service.regulatory_impact,
        "contractual_impact": service.contractual_impact,
        "reputation_impact": service.reputation_impact,
        "rto_minutes": service.rto_minutes,
        "rpo_minutes": service.rpo_minutes,
        "recovery_tier": service.recovery_tier,
        "created_at": iso(service.created_at),
    }


def impact_report(db: Session, workspace_id: str, run: SimulationRun) -> dict:
    result = run.result or {}
    services = db.scalars(
        select(BusinessService).where(BusinessService.workspace_id == workspace_id)
    ).all()
    service_by_id = {s.id: s for s in services}
    components = db.scalars(
        select(Component).where(
            Component.workspace_id == workspace_id,
            Component.environment_id == run.environment_id,
        )
    ).all()
    component_by_id = {c.id: c for c in components}

    affected_services: dict[str, dict] = {}
    unassigned: list[str] = []
    for operation in result.get("operations", []):
        if not operation.get("affected"):
            continue
        component = component_by_id.get(operation["id"])
        service_id = component.business_service_id if component else None
        service = service_by_id.get(service_id) if service_id else None
        if service is None:
            unassigned.append(operation["name"])
            continue
        entry = affected_services.setdefault(
            service.id,
            {
                "service": _service_dict(service),
                "operations": [],
                "quantified": False,
                "reason_not_quantified": None,
            },
        )
        entry["operations"].append(
            {"name": operation["name"], "state": operation["state"], "criticality": operation["criticality"]}
        )

    rows = []
    for service_id, entry in sorted(affected_services.items(), key=lambda item: item[1]["service"]["name"]):
        service = service_by_id[service_id]
        low = service.revenue_per_hour_low
        high = service.revenue_per_hour_high
        users_low = service.users_affected_low
        users_high = service.users_affected_high
        quantified = low is not None or high is not None or users_low is not None or users_high is not None
        rows.append(
            {
                **entry,
                "quantified": quantified,
                "reason_not_quantified": None
                if quantified
                else "No revenue or user attributes were declared for this service.",
                "revenue_per_hour_range": [low, high] if quantified and (low is not None or high is not None) else None,
                "users_range": [users_low, users_high]
                if quantified and (users_low is not None or users_high is not None)
                else None,
                "exposure_basis": "modelled hour of operation unavailability",
            }
        )

    if run.environment_id:
        graph = graph_from_snapshot(run.graph_snapshot or {})
        debt = model_debt(graph, provenance_map(db, workspace_id, graph))
    else:
        debt = {"coverage": {}, "ratios": {}}

    # Operations recover when their path recovers, so they add no recovery time.
    recovery_minutes = {
        c.id: 0
        if c.type == "business_operation"
        else (c.metadata_json or {}).get("mttr_minutes")
        for c in components
    }
    rto_minutes = {s.id: s.rto_minutes for s in services}
    service_of_operation = {
        c.id: c.business_service_id for c in components if c.business_service_id
    }
    temporal = temporal_impact(result, recovery_minutes, rto_minutes, service_of_operation)

    return {
        "simulation_id": run.id,
        "graph_version": run.graph_version,
        "services": rows,
        "unassigned_operations": unassigned,
        "temporal": temporal,
        "confidence": {
            "model_coverage": debt.get("ratios", {}).get("dependency_coverage"),
            "provenance_coverage": debt.get("ratios", {}).get("provenance_coverage"),
            "basis": "Model-implied, not measured. Ranges reflect declared attributes only.",
        },
        "assumptions": [
            "Impact is reported per modelled hour of unavailability. Duration is not simulated.",
            "A service without declared attributes is reported as not quantified, never zero.",
            *temporal.get("assumptions", []),
        ],
        "disclaimer": "Decision support only. These are model-implied ranges, not financial advice.",
    }


# --------------------------------------------------------------------------
# Phase 2: overlays and change plans
# --------------------------------------------------------------------------


def _validate_overlay(overlay: dict) -> list[dict]:
    errors: list[dict] = []
    if not isinstance(overlay, dict):
        return [{"code": "invalid_overlay", "message": "Overlay must be an object."}]
    if overlay.get("version") != 1:
        errors.append({"code": "unsupported_overlay_version", "message": "Only overlay version 1 is supported."})
    operations = overlay.get("operations")
    if not isinstance(operations, list) or not operations:
        errors.append({"code": "empty_overlay", "message": "Overlay must contain at least one operation."})
        return errors
    allowed = {
        "add_component",
        "add_dependency",
        "remove_dependency",
        "update_dependency",
        "set_status",
        "add_domain_member",
    }
    for index, operation in enumerate(operations):
        if not isinstance(operation, dict) or operation.get("op") not in allowed:
            errors.append(
                {
                    "code": "unknown_operation",
                    "message": f"Operation {index} is missing or uses an unsupported op.",
                }
            )
    return errors


def apply_overlay(graph, overlay: dict) -> tuple[Any, list[dict]]:
    """Apply a validated overlay to an in-memory graph. Never touches the database."""
    errors = _validate_overlay(overlay)
    if errors:
        raise ValueError("; ".join(error["message"] for error in errors))
    nodes = {node.id: node for node in graph.nodes.values()}
    edges = {edge.id: edge for edge in graph.edges}
    temp_ids: set[str] = set()
    domain_ops: list[dict] = []

    for operation in overlay["operations"]:
        op = operation["op"]
        if op == "add_component":
            temp_id = operation.get("temp_id")
            if not temp_id or temp_id in nodes:
                raise ValueError(f"add_component needs a new unique temp_id (got {temp_id!r}).")
            nodes[temp_id] = Node(
                id=temp_id,
                name=operation.get("name") or temp_id,
                type=operation.get("component", {}).get("type", "custom"),
                criticality=operation.get("component", {}).get("criticality", "medium"),
                status=operation.get("component", {}).get("status", "healthy"),
                owner=operation.get("component", {}).get("owner", ""),
                description=operation.get("component", {}).get("description", ""),
                tags=tuple(operation.get("component", {}).get("tags", [])),
                environment_id=operation.get("component", {}).get("environment_id", ""),
            )
            temp_ids.add(temp_id)
        elif op == "add_dependency":
            source_id = operation.get("source_id")
            target_id = operation.get("target_id")
            if source_id not in nodes or target_id not in nodes:
                raise ValueError(f"add_dependency references an unknown component ({source_id} -> {target_id}).")
            group_key = operation.get("group_key", "default")
            edge_id = f"overlay:{source_id}->{target_id}:{group_key}"
            edges[edge_id] = Edge(
                id=edge_id,
                source_id=source_id,
                target_id=target_id,
                group_key=group_key,
                policy=operation.get("policy", "ALL_REQUIRED"),
                threshold=operation.get("threshold", 1),
                importance=operation.get("importance", "medium"),
                description=operation.get("description", ""),
                fallback_exists=bool(operation.get("fallback_exists", False)),
            )
        elif op == "remove_dependency":
            edge_id = operation.get("dependency_id")
            if edge_id not in edges:
                raise ValueError(f"remove_dependency references an unknown dependency ({edge_id}).")
            edges.pop(edge_id)
        elif op == "update_dependency":
            edge_id = operation.get("dependency_id")
            edge = edges.get(edge_id)
            if edge is None:
                raise ValueError(f"update_dependency references an unknown dependency ({edge_id}).")
            edges[edge_id] = Edge(
                id=edge.id,
                source_id=edge.source_id,
                target_id=edge.target_id,
                group_key=operation.get("group_key", edge.group_key),
                policy=operation.get("policy", edge.policy),
                threshold=operation.get("threshold", edge.threshold),
                importance=operation.get("importance", edge.importance),
                description=operation.get("description", edge.description),
                fallback_exists=operation.get("fallback_exists", edge.fallback_exists),
            )
        elif op == "set_status":
            component_id = operation.get("component_id")
            node = nodes.get(component_id)
            if node is None:
                raise ValueError(f"set_status references an unknown component ({component_id}).")
            nodes[component_id] = Node(
                id=node.id,
                name=node.name,
                type=node.type,
                criticality=node.criticality,
                status=operation.get("status", node.status),
                owner=node.owner,
                description=node.description,
                tags=node.tags,
                environment_id=node.environment_id,
            )
        elif op == "add_domain_member":
            if operation.get("component_id") not in nodes:
                raise ValueError("add_domain_member references an unknown component.")
            domain_ops.append(operation)

    candidate = build_graph(list(nodes.values()), list(edges.values()))
    validation_errors, warnings = validate_graph(candidate)
    if validation_errors:
        hint = ""
        codes = {error.get("code") for error in validation_errors}
        if "conflicting_group_policy" in codes:
            hint = (
                " Add an update_dependency operation for the existing edges of the group "
                "so every edge declares the same policy."
            )
        raise ValueError(
            "Candidate graph is invalid: "
            + "; ".join(error["message"] for error in validation_errors[:3])
            + hint
        )
    return candidate, warnings


def _plan_metrics(result: dict) -> dict:
    return {
        "affected_components": result["counts"]["affected_components"],
        "affected_operations": result["counts"]["affected_operations"],
        "critical_operations": len(
            [o for o in result["operations"] if o["affected"] and o["criticality"] == "critical"]
        ),
        "failed_components": result["counts"]["failed_components"],
        "max_depth": result["counts"]["max_depth"],
        "preserved_alternatives": len(result.get("preserved_alternatives", [])),
        "impact": result["impact"]["classification"],
    }


def evaluate_change_plan(
    db: Session,
    workspace_id: str,
    *,
    baseline_snapshot: GraphSnapshot,
    overlay: dict,
    scenarios: list[dict],
    name: str,
) -> dict:
    """Run baseline and candidate against the same scenarios. Deterministic."""
    if not scenarios:
        raise Conflict("At least one scenario is required to evaluate a change plan.")
    baseline_graph = graph_from_snapshot(baseline_snapshot.canonical_json)
    candidate_graph, warnings = apply_overlay(baseline_graph, overlay)
    baseline_rows = []
    candidate_rows = []
    comparisons = []
    for scenario in scenarios:
        baseline_result = simulate(
            baseline_graph,
            scenario["initial_states"],
            scenario_name=scenario["name"],
            engine_version=settings.engine_version,
        )
        candidate_result = simulate(
            candidate_graph,
            scenario["initial_states"],
            scenario_name=scenario["name"],
            engine_version=settings.engine_version,
        )
        baseline_metrics = _plan_metrics(baseline_result)
        candidate_metrics = _plan_metrics(candidate_result)
        delta = {
            key: candidate_metrics[key] - baseline_metrics[key]
            for key in (
                "affected_components",
                "affected_operations",
                "critical_operations",
                "failed_components",
                "max_depth",
                "preserved_alternatives",
            )
        }
        delta["improved"] = [
            key
            for key, value in delta.items()
            if isinstance(value, int) and value < 0
        ]
        delta["regressed"] = [
            key
            for key, value in delta.items()
            if isinstance(value, int) and value > 0
        ]
        comparisons.append(
            {
                "scenario": scenario["name"],
                "baseline": baseline_metrics,
                "candidate": candidate_metrics,
                "delta": delta,
                "verdict": "improved"
                if delta["affected_operations"] < 0
                else ("regressed" if delta["affected_operations"] > 0 else "unchanged"),
                "comparison": compare_simulations(
                    [
                        {**baseline_result, "simulation_id": "baseline"},
                        {**candidate_result, "simulation_id": "candidate"},
                    ]
                ),
            }
        )
        baseline_rows.append(baseline_result["counts"])
        candidate_rows.append(candidate_result["counts"])

    payload = {
        "version": 1,
        "baseline_snapshot": baseline_snapshot.version_hash,
        "candidate_graph_version": candidate_graph.version,
        "scenarios": [scenario["name"] for scenario in scenarios],
        "comparisons": comparisons,
    }
    return {
        "name": name,
        "baseline_graph_version": baseline_graph.version,
        "candidate_graph_version": candidate_graph.version,
        "validation_warnings": warnings,
        "comparisons": comparisons,
        "summary": {
            "improved": sum(1 for row in comparisons if row["verdict"] == "improved"),
            "regressed": sum(1 for row in comparisons if row["verdict"] == "regressed"),
            "unchanged": sum(1 for row in comparisons if row["verdict"] == "unchanged"),
        },
        "comparison_hash": _hash(payload),
        "not_comparable": [],
        "assumptions": [
            "Both sides use the stored baseline snapshot and the same engine version.",
            "Candidate changes exist only in memory and in this evaluation.",
        ],
    }


# --------------------------------------------------------------------------
# Phase 4: recommendations and portfolio
# --------------------------------------------------------------------------


def recommendations(db: Session, workspace_id: str, run: SimulationRun) -> dict:
    """Generate only evidence-linked recommendations, each with a testable change."""
    graph = graph_from_snapshot(run.graph_snapshot or {})
    analysis = resilience_analysis(graph)
    scenario = [
        {
            "component_id": state["component_id"],
            "state": state["state"],
        }
        for state in (run.initial_states or [])
    ] or [
        {"component_id": c.id, "state": "unavailable"}
        for c in graph.infrastructure_nodes()[:1]
    ]
    candidates = []
    for finding in analysis["findings"]:
        if finding["kind"] == "single_point_of_failure":
            break_links = finding["detail"].get("break_links") or []
            if not break_links:
                continue
            link = break_links[0]
            temp_id = f"rec-{finding['id']}"
            overlay = {
                "version": 1,
                "operations": [
                    {
                        "op": "add_component",
                        "temp_id": temp_id,
                        "name": f"Independent alternative for {finding['component_name']}",
                        "component": {"type": "custom", "criticality": "critical"},
                    },
                    {
                        "op": "add_dependency",
                        "source_id": link["dependent_component_id"],
                        "target_id": temp_id,
                        "group_key": link["group_key"],
                        "policy": "ANY_REQUIRED",
                    },
                    {
                        "op": "update_dependency",
                        "dependency_id": "",
                        "group_key": link["group_key"],
                        "policy": "ANY_REQUIRED",
                    },
                ],
            }
            edge_id = next(
                (
                    edge.id
                    for edge in graph.edges
                    if edge.source_id == link["dependent_component_id"]
                    and edge.group_key == link["group_key"]
                ),
                "",
            )
            if not edge_id:
                continue
            overlay["operations"][2]["dependency_id"] = edge_id
            candidates.append(
                {
                    "id": f"rec-{finding['id']}",
                    "finding_id": finding["id"],
                    "problem": finding["title"],
                    "proposed_change": (
                        f"Add an independent provider to '{link['group_key']}' and switch "
                        "the group to ANY_REQUIRED."
                    ),
                    "expected_effect": "Reduce affected business operations when the provider fails.",
                    "effort": "M",
                    "cost": None,
                    "confidence": "model-implied",
                    "evidence": {
                        "component_id": finding["component_id"],
                        "group_key": link["group_key"],
                        "scenario": scenario,
                    },
                    "overlay": overlay,
                    "assumptions": ["The new provider is independent of the failing component."],
                }
            )
    evaluated = []
    for candidate in candidates:
        try:
            result = evaluate_change_plan(
                db,
                workspace_id,
                baseline_snapshot=GraphSnapshot(
                    id="in-memory",
                    workspace_id=workspace_id,
                    environment_id=run.environment_id or "",
                    version_hash=run.graph_version,
                    canonical_json=run.graph_snapshot or {},
                    component_count=len(graph.nodes),
                    dependency_count=len(graph.edges),
                    validation_errors=[],
                    validation_warnings=[],
                ),
                overlay=candidate["overlay"],
                scenarios=[{"name": run.name, "initial_states": scenario}],
                name=candidate["problem"],
            )
        except ValueError:
            continue
        improved = result["summary"]["improved"] > 0 and result["summary"]["regressed"] == 0
        if not improved:
            continue
        evaluated.append(
            {
                **{k: v for k, v in candidate.items() if k != "overlay"},
                "evaluation": {
                    "changed": True,
                    "improved_scenarios": result["summary"]["improved"],
                    "comparison_hash": result["comparison_hash"],
                    "comparisons": result["comparisons"],
                },
            }
        )
    return {
        "simulation_id": run.id,
        "graph_version": run.graph_version,
        "items": evaluated,
        "rejected": len(candidates) - len(evaluated),
        "note": "Recommendations are decision support. They are not guarantees.",
    }


def build_portfolio(items: list[dict], budget: int) -> dict:
    """Greedy benefit/effort selection with an explicit rejected list."""
    scored = []
    for item in items:
        points = _EFFORT_POINTS.get(item.get("effort", "M"), 2)
        benefit = float(
            sum(
                max(0, -row.get("delta", {}).get("affected_operations", 0))
                for row in item.get("evaluation", {}).get("comparisons", [])
            )
            + len(item.get("evidence", {}).get("scenario", []))
        )
        scored.append({**item, "effort_points": points, "benefit_score": benefit, "ratio": benefit / points})
    scored.sort(key=lambda row: (-row["ratio"], row["id"]))
    selected = []
    rejected = []
    remaining = max(0, int(budget))
    for row in scored:
        if row["effort_points"] <= remaining:
            selected.append({k: v for k, v in row.items() if k != "ratio"})
            remaining -= row["effort_points"]
        else:
            rejected.append(
                {
                    "id": row["id"],
                    "problem": row["problem"],
                    "reason": f"Needs {row['effort_points']} effort point(s); {remaining} remain.",
                }
            )
    return {
        "budget": budget,
        "used": budget - remaining,
        "selected": selected,
        "rejected": rejected,
        "total_benefit_score": round(sum(row["benefit_score"] for row in selected), 3),
        "note": "Greedy by benefit per effort point. Not a guaranteed optimum.",
    }


# --------------------------------------------------------------------------
# Phase 5: scenario suites and evidence packets
# --------------------------------------------------------------------------


def suite_dict(suite: ScenarioSuite, items: list[ScenarioSuiteItem]) -> dict:
    return {
        "id": suite.id,
        "workspace_id": suite.workspace_id,
        "environment_id": suite.environment_id,
        "name": suite.name,
        "description": suite.description,
        "is_generated": suite.is_generated,
        "items": [
            {"scenario_id": item.scenario_id, "weight": item.weight, "required": item.required}
            for item in items
        ],
        "created_at": iso(suite.created_at),
    }


def generated_scenarios(db: Session, workspace_id: str, environment_id: str) -> list[dict]:
    graph = load_graph(db, workspace_id, environment_id)
    analysis = resilience_analysis(graph)
    scenarios = []
    for finding in analysis["findings"]:
        if finding["kind"] == "single_point_of_failure" and finding["component_id"]:
            scenarios.append(
                {
                    "name": f"Failure: {finding['component_name']}",
                    "initial_states": [{"component_id": finding["component_id"], "state": "unavailable"}],
                }
            )
    if not scenarios:
        scenarios = [
            {"name": f"Failure: {node.name}", "initial_states": [{"component_id": node.id, "state": "unavailable"}]}
            for node in graph.infrastructure_nodes()[:5]
        ]
    return scenarios[:50]


def evidence_packet(db: Session, workspace_id: str, report: Report) -> dict:
    content = report.content or {}
    snapshot = content.get("graph_snapshot") or {}
    graph = graph_from_snapshot(snapshot)
    debt = model_debt(graph, provenance_map(db, workspace_id, graph))
    run = db.get(SimulationRun, report.simulation_id) if report.simulation_id else None
    return {
        "version": 1,
        "report": {
            "id": report.id,
            "title": report.title,
            "summary": report.summary,
            "created_at": iso(report.created_at),
        },
        "scope": {
            "workspace": content.get("workspace"),
            "environment": content.get("environment"),
            "graph_version": content.get("graph_version"),
            "simulation_id": report.simulation_id,
        },
        "graph_snapshot_hash": _hash(snapshot),
        "engine_version": run.engine_version if run else settings.engine_version,
        "scoring_version": "aftermath-scoring-v1",
        "assumptions": (content.get("assumptions") or (run.result or {}).get("assumptions", [])) if run else content.get("assumptions", []),
        "coverage": debt,
        "alternatives_considered": [
            {"plan": item.get("proposed_change"), "finding": item.get("problem")}
            for item in content.get("recommendations", [])
        ],
        "decision": {
            "status": "decision_support",
            "note": "No change is applied automatically. This packet records the evaluated model.",
        },
        "reproduction": {
            "inputs": {
                "graph_snapshot": snapshot,
                "engine_version": run.engine_version if run else settings.engine_version,
                "initial_states": run.initial_states if run else [],
            },
            "result_hash": content.get("result_hash") or (run.result_hash if run else None),
        },
    }


# --------------------------------------------------------------------------
# Phase 6: background jobs
# --------------------------------------------------------------------------


def _run_job(kind: str, payload: dict) -> dict:
    workspace_id = payload["workspace_id"]
    environment_id = payload.get("environment_id")
    with SessionLocal() as db:
        if kind == "resilience":
            graph = load_graph(db, workspace_id, environment_id)
            return resilience_analysis(graph)
        if kind == "blast_radius":
            from .engine import blast_radius

            return blast_radius(load_graph(db, workspace_id, environment_id))
        if kind == "scenario_suite":
            scenarios = payload.get("scenarios", [])
            results = []
            for scenario in scenarios:
                run = run_simulation(
                    db,
                    workspace_id,
                    environment_id,
                    scenario["initial_states"],
                    name=scenario["name"],
                    persist=False,
                )
                results.append(run)
            return {"scenarios": len(results), "results": results}
        if kind == "portfolio":
            run = db.get(SimulationRun, payload.get("simulation_id"))
            if run is None or run.workspace_id != workspace_id:
                raise NotFound("Simulation not found.")
            items = recommendations(db, workspace_id, run)["items"]
            return build_portfolio(items, int(payload.get("budget", 3)))
        if kind == "monte_carlo":
            graph = load_graph(db, workspace_id, environment_id)
            return monte_carlo(
                graph,
                payload.get("priors") or {},
                runs=int(payload.get("runs", 200)),
                seed=int(payload.get("seed", 0)),
            )
        raise ValueError(f"Unsupported job kind: {kind}")


def _execute_job(job_id: str) -> None:
    with SessionLocal() as db:
        job = db.get(AnalysisJob, job_id)
        if job is None:
            return
        job.status = "running"
        job.started_at = utcnow()
        job.progress = 10
        db.commit()
        try:
            result = _run_job(job.kind, job.input_json or {})
            job.result_json = result
            job.status = "completed"
            job.progress = 100
        except Exception as exc:  # job failure is recorded, never hidden
            job.status = "failed"
            job.error = str(exc)[:2000]
        job.finished_at = utcnow()
        db.commit()


def enqueue_job(db: Session, workspace_id: str, kind: str, payload: dict) -> AnalysisJob:
    environment_id = payload.get("environment_id")
    graph_version = ""
    if environment_id:
        graph_version = load_graph(db, workspace_id, environment_id).version
    job_key = _hash({"kind": kind, "payload": payload, "graph_version": graph_version})
    existing = db.scalar(
        select(AnalysisJob).where(
            AnalysisJob.workspace_id == workspace_id, AnalysisJob.job_key == job_key
        )
    )
    if existing is not None and existing.status == "completed":
        return existing
    job = AnalysisJob(
        workspace_id=workspace_id,
        environment_id=environment_id,
        kind=kind,
        status="queued",
        job_key=job_key,
        input_json={**payload, "workspace_id": workspace_id},
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    _JOBS.submit(_execute_job, job.id)
    return job


def job_dict(job: AnalysisJob) -> dict:
    return {
        "id": job.id,
        "kind": job.kind,
        "status": job.status,
        "progress": job.progress,
        "environment_id": job.environment_id,
        "input": job.input_json,
        "result": job.result_json if job.status == "completed" else {},
        "error": job.error,
        "created_at": iso(job.created_at),
        "started_at": iso(job.started_at),
        "finished_at": iso(job.finished_at),
    }


# --------------------------------------------------------------------------
# Phase 8: change-impact verdict and discovery proposals
# --------------------------------------------------------------------------


def change_verdict(comparison: dict, max_regressions: int = 0) -> dict:
    regressed = comparison.get("summary", {}).get("regressed", 0)
    improved = comparison.get("summary", {}).get("improved", 0)
    if regressed > max_regressions:
        status = "fail"
        reason = f"{regressed} scenario(s) regressed beyond the allowed {max_regressions}."
    elif improved:
        status = "pass"
        reason = f"{improved} scenario(s) improved and none regressed."
    else:
        status = "warn"
        reason = "No scenario improved or regressed in the evaluated suite."
    return {
        "verdict": status,
        "reason": reason,
        "improved": improved,
        "regressed": regressed,
        "comparison_hash": comparison.get("comparison_hash"),
        "policy": {"max_regressions": max_regressions},
    }
