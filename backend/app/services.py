"""Service helpers shared by routers: graph loading, serialisation, persistence."""
from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import get_settings
from .engine import Edge, Graph, Node, build_graph, result_hash, simulate
from .engine.graph import validate_graph
from .models import (
    AuditRecord,
    Component,
    Dependency,
    Environment,
    MaintenanceWindow,
    Report,
    Scenario,
    SimulationRun,
    Workspace,
    utcnow,
)

settings = get_settings()
DEFAULT_WORKSPACE_SLUG = "aft-demo-university"


class NotFound(Exception):
    pass


class Conflict(Exception):
    pass


def get_workspace(db: Session) -> Workspace:
    from .security import current_workspace_id

    selected = current_workspace_id()
    workspace = db.get(Workspace, selected) if selected else None
    if workspace is None:
        workspace = db.scalar(select(Workspace).order_by(Workspace.created_at).limit(1))
    if workspace is None:
        raise NotFound("No workspace has been initialised. Load the demonstration environment first.")
    return workspace


def get_environment(db: Session, workspace_id: str, environment_id: str | None) -> Environment:
    stmt = select(Environment).where(Environment.workspace_id == workspace_id)
    if environment_id:
        environment = db.scalar(stmt.where(Environment.id == environment_id))
    else:
        environment = db.scalar(stmt.order_by(Environment.created_at).limit(1))
    if environment is None:
        raise NotFound("Environment not found.")
    return environment


def require_component(db: Session, workspace_id: str, component_id: str) -> Component:
    """Return a component owned by the workspace, or raise NotFound.

    404 (not 403) is deliberate: it avoids revealing that a foreign id exists.
    """
    component = db.get(Component, component_id)
    if component is None or component.workspace_id != workspace_id:
        raise NotFound("Component not found.")
    return component


def require_maintenance_window(db: Session, workspace_id: str, window_id: str) -> MaintenanceWindow:
    window = db.get(MaintenanceWindow, window_id)
    if window is None:
        raise NotFound("Maintenance window not found.")
    component = db.get(Component, window.component_id)
    if component is None or component.workspace_id != workspace_id:
        raise NotFound("Maintenance window not found.")
    return window


def load_graph(db: Session, workspace_id: str, environment_id: str) -> Graph:
    components = db.scalars(
        select(Component).where(
            Component.workspace_id == workspace_id, Component.environment_id == environment_id
        )
    ).all()
    comp_ids = {c.id for c in components}
    dependencies = db.scalars(
        select(Dependency).where(Dependency.workspace_id == workspace_id)
    ).all()
    nodes = [
        Node(
            id=c.id,
            name=c.name,
            type=c.type,
            criticality=c.criticality,
            status=c.status,
            owner=c.owner,
            description=c.description,
            tags=tuple(c.tags or []),
            environment_id=c.environment_id,
        )
        for c in components
    ]
    edges = [
        Edge(
            id=d.id,
            source_id=d.source_id,
            target_id=d.target_id,
            group_key=d.group_key,
            policy=d.policy,
            threshold=d.threshold,
            importance=d.importance,
            description=d.description,
            fallback_exists=d.fallback_exists,
        )
        for d in dependencies
        if d.source_id in comp_ids and d.target_id in comp_ids
    ]
    return build_graph(nodes, edges)


def iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def component_dict(c: Component) -> dict[str, Any]:
    return {
        "id": c.id,
        "workspace_id": c.workspace_id,
        "environment_id": c.environment_id,
        "name": c.name,
        "description": c.description,
        "type": c.type,
        "status": c.status,
        "criticality": c.criticality,
        "owner": c.owner,
        "tags": list(c.tags or []),
        "cost_per_month": c.cost_per_month,
        "on_call_team": c.on_call_team,
        "escalation": c.escalation,
        "business_impact": c.business_impact,
        "slo_target": c.slo_target,
        "metadata": c.metadata_json or {},
        "created_at": iso(c.created_at),
        "updated_at": iso(c.updated_at),
    }


def dependency_dict(d: Dependency, graph: Graph) -> dict[str, Any]:
    return {
        "id": d.id,
        "workspace_id": d.workspace_id,
        "source_id": d.source_id,
        "source_name": graph.nodes[d.source_id].name if d.source_id in graph.nodes else "",
        "target_id": d.target_id,
        "target_name": graph.nodes[d.target_id].name if d.target_id in graph.nodes else "",
        "group_key": d.group_key,
        "policy": d.policy,
        "threshold": d.threshold,
        "description": d.description,
        "importance": d.importance,
        "fallback_exists": d.fallback_exists,
        "metadata": d.metadata_json or {},
        "created_at": iso(d.created_at),
        "updated_at": iso(d.updated_at),
    }


def scenario_dict(db: Session, scenario: Scenario) -> dict[str, Any]:
    env = db.get(Environment, scenario.environment_id) if scenario.environment_id else None
    last_run = db.scalar(
        select(SimulationRun)
        .where(SimulationRun.scenario_id == scenario.id)
        .order_by(SimulationRun.created_at.desc())
        .limit(1)
    )
    resolved = []
    for entry in scenario.initial_states or []:
        component = db.get(Component, entry.get("component_id"))
        resolved.append(
            {
                "component_id": entry.get("component_id"),
                "state": entry.get("state", "unavailable"),
                "reason": entry.get("reason"),
                "name": component.name if component else "Deleted component",
                "type": component.type if component else "unknown",
            }
        )
    return {
        "id": scenario.id,
        "name": scenario.name,
        "description": scenario.description,
        "environment_id": scenario.environment_id,
        "environment_name": env.name if env else None,
        "initial_states": scenario.initial_states or [],
        "resolved_components": resolved,
        "is_demo": scenario.is_demo,
        "created_at": iso(scenario.created_at),
        "updated_at": iso(scenario.updated_at),
        "last_run": run_summary(last_run) if last_run else None,
    }


def run_summary(run: SimulationRun | None) -> dict[str, Any] | None:
    if run is None:
        return None
    return {
        "id": run.id,
        "name": run.name,
        "scenario_id": run.scenario_id,
        "impact": run.impact_classification,
        "affected_components": run.affected_count,
        "affected_operations": run.affected_operations,
        "graph_version": run.graph_version,
        "environment": run.environment_name,
        "created_at": iso(run.created_at),
        "result_hash": run.result_hash,
    }


def run_simulation(
    db: Session,
    workspace_id: str,
    environment_id: str,
    initial_states: list[dict],
    *,
    name: str,
    description: str = "",
    scenario_id: str | None = None,
    persist: bool = True,
) -> SimulationRun | dict:
    environment = get_environment(db, workspace_id, environment_id)
    graph = load_graph(db, workspace_id, environment_id)
    result = simulate(
        graph,
        initial_states,
        scenario_name=name,
        scenario_description=description,
        environment_name=environment.name,
        engine_version=settings.engine_version,
    )
    if not persist:
        result["environment_id"] = environment.id
        return result
    run = SimulationRun(
        workspace_id=workspace_id,
        scenario_id=scenario_id,
        environment_id=environment.id,
        environment_name=environment.name,
        name=name,
        scenario_description=description,
        initial_states=initial_states,
        graph_snapshot=graph.snapshot(),
        graph_version=graph.version,
        engine_version=settings.engine_version,
        result={**result, "simulation_id": None},
        result_hash=result["result_hash"],
        impact_classification=result["impact"]["classification"],
        affected_count=result["counts"]["affected_components"],
        affected_operations=result["counts"]["affected_operations"],
        duration_ms=result["duration_ms"],
    )
    db.add(run)
    db.flush()
    run.result = {**result, "simulation_id": run.id}
    db.add(run)
    db.commit()
    db.refresh(run)
    return run


def run_dict(run: SimulationRun, *, include_result: bool = True) -> dict[str, Any]:
    payload = {
        **run_summary(run),
        "description": run.scenario_description,
        "initial_states": run.initial_states or [],
        "engine_version": run.engine_version,
        "duration_ms": run.duration_ms,
    }
    if include_result:
        result = dict(run.result or {})
        # Guarantee historical output is served exactly as stored.
        result["simulation_id"] = run.id
        payload["result"] = result
        payload["graph_snapshot"] = run.graph_snapshot
    return payload


def audit(db: Session, workspace_id: str, action: str, entity_type: str, entity_id: str | None, detail: dict | None = None) -> None:
    from .security import current_actor

    actor = current_actor()
    db.add(
        AuditRecord(
            workspace_id=workspace_id,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            detail=detail or {},
            actor_id=actor.get("user_id"),
            actor_type=actor.get("actor_type", "local"),
            ip=actor.get("ip", ""),
            user_agent=actor.get("user_agent", ""),
            request_id=actor.get("request_id", ""),
        )
    )


def graph_from_snapshot(snapshot: dict | None) -> Graph:
    """Rebuild a Graph from a stored simulation snapshot.

    Historical reports must be generated against the graph that existed at
    simulation time, never against the live (possibly mutated) database.
    """
    if not snapshot:
        return build_graph([], [])
    nodes = [
        Node(
            id=n["id"],
            name=n["name"],
            type=n["type"],
            criticality=n["criticality"],
            status=n["status"],
            owner=n.get("owner", ""),
            description=n.get("description", ""),
            tags=tuple(n.get("tags", [])),
            environment_id=n.get("environment_id", ""),
        )
        for n in snapshot.get("nodes", [])
    ]
    edges = [
        Edge(
            id=e["id"],
            source_id=e["source_id"],
            target_id=e["target_id"],
            group_key=e["group_key"],
            policy=e["policy"],
            threshold=e["threshold"],
            importance=e.get("importance", "medium"),
            description=e.get("description", ""),
            fallback_exists=e.get("fallback_exists", False),
        )
        for e in snapshot.get("dependencies", [])
    ]
    return build_graph(nodes, edges)


def build_report_content(db: Session, run: SimulationRun, include_resilience: bool = True) -> dict:
    from .engine import resilience_analysis
    from .engine.narrative import describe_paths, describe_result, executive_summary

    workspace = get_workspace(db)
    environment = db.get(Environment, run.environment_id) if run.environment_id else None
    result = run.result or {}
    snapshot = run.graph_snapshot or {}
    findings: list[dict] = []
    spofs: list[dict] = []
    graph_source = "simulation_snapshot" if snapshot else "unavailable"
    if include_resilience and snapshot:
        # Reconstruct the historical graph from the stored snapshot so the
        # report is reproducible regardless of later infrastructure changes.
        graph = graph_from_snapshot(snapshot)
        analysis = resilience_analysis(graph)
        findings = analysis["findings"]
        spofs = [f for f in findings if f["kind"] == "single_point_of_failure"]
    missing_snapshot_note = (
        "Not available: this simulation has no stored graph snapshot."
        if include_resilience and not snapshot
        else None
    )

    operations = [o for o in result.get("operations", [])]
    sections = [
        {
            "heading": "Executive summary",
            "body": executive_summary(result, findings),
        },
        {
            "heading": "Scenario definition",
            "body": (
                f"Hypothetical simulation '{run.name}' in the {environment.name if environment else run.environment_name} "
                f"environment. Initial conditions: "
                + ", ".join(
                    f"{i['component_name']} → {i['to_state']}" for i in result.get("initial_conditions", [])
                )
                + f". Graph version {run.graph_version}. This is a modelled scenario, not a live incident."
            ),
        },
        {"heading": "Propagation summary", "body": describe_result(result)},
        {
            "heading": "Propagation paths",
            "body": "\n".join(describe_paths(result)) or "No propagation paths.",
        },
        {
            "heading": "Affected business operations",
            "body": "\n".join(
                f"{o['name']} — {o['state']} (criticality {o['criticality']}); path: "
                + (" → ".join(o["path_names"]) if o["path_names"] else "direct")
                for o in operations
            )
            or "No business operations modelled.",
        },
        {
            "heading": "Preserved alternatives",
            "body": "\n".join(
                f"{p['component_name']} / {p['group_key']}: {p['explanation']}"
                for p in result.get("preserved_alternatives", [])
            )
            or "No alternative provider preserved availability in this scenario.",
        },
        {
            "heading": "Single points of failure",
            "body": missing_snapshot_note
            or "\n".join(
                f"{f['title']} ({f['severity']}): {f['detail']['why']} Recommendation: {f['detail']['recommendation']}"
                for f in spofs
            )
            or "No single points of failure were found in the simulation-time graph.",
        },
        {
            "heading": "Resilience observations",
            "body": "\n".join(
                f"[{f['severity'].upper()}] {f['title']}: "
                + (f["detail"].get("recommendation") or "")
                for f in findings
                if f["kind"] != "single_point_of_failure"
            )
            or "No additional resilience observations.",
        },
        {
            "heading": "Impact classification",
            "body": (
                f"{result['impact']['classification']} — {result['impact']['rule']} "
                + "; ".join(
                    f"{factor['label']}: {factor['value']} ({factor['detail']})"
                    for factor in result["impact"]["factors"]
                )
            ),
        },
        {
            "heading": "Assumptions and limitations",
            "body": " ".join(
                result.get("assumptions", [])
                + [
                    "Results describe the modelled dependency graph only. They are not measurements of real availability.",
                    f"Simulation duration {run.duration_ms} ms; engine {run.engine_version}; result hash {run.result_hash}.",
                ]
            ),
        },
    ]
    return {
        "report_type": "hypothetical_simulation",
        "generated_at": utcnow().isoformat(),
        "workspace": workspace.name,
        "environment": environment.name if environment else run.environment_name,
        "scenario": run.name,
        "simulation_id": run.id,
        "simulation_created_at": iso(run.created_at),
        "impact": result.get("impact"),
        "counts": result.get("counts"),
        "result_hash": run.result_hash,
        "graph_version": run.graph_version,
        "simulation_graph_version": run.graph_version,
        "graph_snapshot": snapshot,
        # Every analytical section below is derived from stored simulation
        # output or the stored snapshot. No live database state is used.
        "analysis_sources": {
            "propagation": "stored_result",
            "impact": "stored_result",
            "resilience_findings": graph_source if include_resilience else "disabled",
            "graph": graph_source,
        },
        "sections": [{**section, "source": "simulation_output"} for section in sections],
        "findings": findings,
        "disclaimer": (
            "HYPOTHETICAL SCENARIO. AFTERMATH simulations are derived from a manually modelled "
            "dependency graph. They are not live monitoring data and must not be presented as "
            "observed production incidents."
        ),
    }
