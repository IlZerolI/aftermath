"""Scenarios, simulations, analysis and comparison endpoints."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Response
from sqlalchemy import delete, false, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..db import get_db
from ..engine import blast_radius, compare_simulations, resilience_analysis, spof_analysis, validate_graph
from ..engine.graph import GraphValidationError
from ..models import Component, Environment, ResilienceFinding, Scenario, SimulationRun
from ..schemas import CompareRequest, ScenarioCreate, ScenarioUpdate, SimulationRequest
from ..services import (
    Conflict,
    NotFound,
    audit,
    get_environment,
    get_workspace,
    load_graph,
    run_dict,
    run_simulation,
    run_summary,
    scenario_dict,
)

router = APIRouter(prefix="/api", tags=["simulation"])


def _scenario_or_404(db: Session, workspace_id: str, scenario_id: str) -> Scenario:
    scenario = db.get(Scenario, scenario_id)
    if scenario is None or scenario.workspace_id != workspace_id:
        raise NotFound("Scenario not found.")
    return scenario


def _check_states(db: Session, workspace_id: str, environment_id: str, states) -> None:
    environment = get_environment(db, workspace_id, environment_id)
    ids = {s.component_id for s in states}
    found = db.scalars(
        select(Component.id).where(
            Component.workspace_id == workspace_id,
            Component.environment_id == environment.id,
            Component.id.in_(ids) if ids else false(),
        )
    ).all()
    missing = ids - set(found)
    if missing:
        raise Conflict(
            "Scenario references components that do not belong to the selected environment. "
            "Reload the graph and rebuild the scenario."
        )


@router.get("/scenarios")
def list_scenarios(db: Session = Depends(get_db)) -> dict:
    workspace = get_workspace(db)
    rows = db.scalars(
        select(Scenario)
        .where(Scenario.workspace_id == workspace.id)
        .order_by(Scenario.name)
    ).all()
    return {"items": [scenario_dict(db, s) for s in rows], "total": len(rows)}


@router.post("/scenarios", status_code=201)
def create_scenario(payload: ScenarioCreate, db: Session = Depends(get_db)) -> dict:
    workspace = get_workspace(db)
    _check_states(db, workspace.id, payload.environment_id, payload.initial_states)
    scenario = Scenario(
        workspace_id=workspace.id,
        environment_id=payload.environment_id,
        name=payload.name,
        description=payload.description,
        initial_states=[s.model_dump() for s in payload.initial_states],
    )
    db.add(scenario)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise Conflict("A scenario with this name already exists.")
    audit(db, workspace.id, "scenario.created", "scenario", scenario.id, {"name": scenario.name})
    db.commit()
    db.refresh(scenario)
    return scenario_dict(db, scenario)


@router.get("/scenarios/{scenario_id}")
def get_scenario(scenario_id: str, db: Session = Depends(get_db)) -> dict:
    workspace = get_workspace(db)
    return scenario_dict(db, _scenario_or_404(db, workspace.id, scenario_id))


@router.patch("/scenarios/{scenario_id}")
def update_scenario(
    scenario_id: str, payload: ScenarioUpdate, db: Session = Depends(get_db)
) -> dict:
    workspace = get_workspace(db)
    scenario = _scenario_or_404(db, workspace.id, scenario_id)
    changes = payload.model_dump(exclude_unset=True)
    if "initial_states" in changes and changes["initial_states"] is not None:
        states = payload.initial_states or []
        _check_states(db, workspace.id, scenario.environment_id or "", states)
        changes["initial_states"] = [s.model_dump() for s in states]
    for key, value in changes.items():
        if value is not None:
            setattr(scenario, key, value)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise Conflict("A scenario with this name already exists.")
    audit(db, workspace.id, "scenario.updated", "scenario", scenario.id, {"fields": list(changes)})
    db.commit()
    db.refresh(scenario)
    return scenario_dict(db, scenario)


@router.delete("/scenarios/{scenario_id}", status_code=204)
def delete_scenario(scenario_id: str, db: Session = Depends(get_db)) -> Response:
    workspace = get_workspace(db)
    scenario = _scenario_or_404(db, workspace.id, scenario_id)
    db.delete(scenario)
    audit(db, workspace.id, "scenario.deleted", "scenario", scenario_id, {"name": scenario.name})
    db.commit()
    return Response(status_code=204)


@router.post("/scenarios/{scenario_id}/duplicate", status_code=201)
def duplicate_scenario(scenario_id: str, db: Session = Depends(get_db)) -> dict:
    workspace = get_workspace(db)
    scenario = _scenario_or_404(db, workspace.id, scenario_id)
    copy = Scenario(
        workspace_id=workspace.id,
        environment_id=scenario.environment_id,
        name=f"{scenario.name} (copy)",
        description=scenario.description,
        initial_states=scenario.initial_states,
    )
    db.add(copy)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise Conflict("A scenario with that copy name already exists. Rename the original first.")
    audit(db, workspace.id, "scenario.duplicated", "scenario", copy.id, {"source": scenario.id})
    db.commit()
    db.refresh(copy)
    return scenario_dict(db, copy)


@router.post("/scenarios/{scenario_id}/run", status_code=201)
def run_scenario(scenario_id: str, db: Session = Depends(get_db)) -> dict:
    workspace = get_workspace(db)
    scenario = _scenario_or_404(db, workspace.id, scenario_id)
    environment = get_environment(db, workspace.id, scenario.environment_id)
    _check_states(db, workspace.id, environment.id, _as_states(scenario.initial_states))
    run = run_simulation(
        db,
        workspace.id,
        environment.id,
        scenario.initial_states or [],
        name=scenario.name,
        description=scenario.description,
        scenario_id=scenario.id,
    )
    audit(
        db,
        workspace.id,
        "simulation.executed",
        "simulation",
        run.id,
        {"scenario_id": scenario.id, "impact": run.impact_classification},
    )
    db.commit()
    return run_dict(run)


def _as_states(raw: list[dict]):
    from ..schemas import InitialState

    return [InitialState(**entry) for entry in raw]


@router.post("/simulations", status_code=201)
def create_simulation(payload: SimulationRequest, db: Session = Depends(get_db)) -> dict:
    workspace = get_workspace(db)
    _check_states(db, workspace.id, payload.environment_id, payload.initial_states)
    result = run_simulation(
        db,
        workspace.id,
        payload.environment_id,
        [s.model_dump() for s in payload.initial_states],
        name=payload.name,
        description="Ad-hoc simulation defined in the simulation workspace.",
        persist=payload.persist,
    )
    if isinstance(result, dict):
        return result
    audit(db, workspace.id, "simulation.executed", "simulation", result.id, {"impact": result.impact_classification})
    db.commit()
    return run_dict(result)


@router.get("/simulations")
def list_simulations(db: Session = Depends(get_db), limit: int = 50) -> dict:
    workspace = get_workspace(db)
    rows = db.scalars(
        select(SimulationRun)
        .where(SimulationRun.workspace_id == workspace.id)
        .order_by(SimulationRun.created_at.desc())
        .limit(min(max(limit, 1), 200))
    ).all()
    return {"items": [run_summary(r) for r in rows], "total": len(rows)}


@router.post("/simulations/compare")
def compare(payload: CompareRequest, db: Session = Depends(get_db)) -> dict:
    workspace = get_workspace(db)
    runs = db.scalars(
        select(SimulationRun).where(
            SimulationRun.workspace_id == workspace.id,
            SimulationRun.id.in_(payload.simulation_ids),
        )
    ).all()
    by_id = {r.id: r for r in runs}
    missing = [sid for sid in payload.simulation_ids if sid not in by_id]
    if missing:
        raise NotFound("One or more simulations were not found.")
    results = []
    for sid in payload.simulation_ids:
        run = by_id[sid]
        result = dict(run.result or {})
        result["simulation_id"] = run.id
        results.append(result)
    return compare_simulations(results)


@router.get("/simulations/{simulation_id}")
def get_simulation(simulation_id: str, db: Session = Depends(get_db)) -> dict:
    workspace = get_workspace(db)
    run = db.get(SimulationRun, simulation_id)
    if run is None or run.workspace_id != workspace.id:
        raise NotFound("Simulation not found.")
    return run_dict(run)


@router.delete("/simulations/{simulation_id}", status_code=204)
def delete_simulation(simulation_id: str, db: Session = Depends(get_db)) -> Response:
    workspace = get_workspace(db)
    run = db.get(SimulationRun, simulation_id)
    if run is None or run.workspace_id != workspace.id:
        raise NotFound("Simulation not found.")
    db.delete(run)
    audit(db, workspace.id, "simulation.deleted", "simulation", simulation_id, {})
    db.commit()
    return Response(status_code=204)


@router.get("/analysis/blast-radius")
def get_blast_radius(environment_id: str | None = None, db: Session = Depends(get_db)) -> dict:
    workspace = get_workspace(db)
    environment = get_environment(db, workspace.id, environment_id)
    graph = load_graph(db, workspace.id, environment.id)
    data = blast_radius(graph)
    data["environment"] = {"id": environment.id, "name": environment.name}
    return data


@router.get("/analysis/spof")
def get_spof(environment_id: str | None = None, db: Session = Depends(get_db)) -> dict:
    workspace = get_workspace(db)
    environment = get_environment(db, workspace.id, environment_id)
    graph = load_graph(db, workspace.id, environment.id)
    data = spof_analysis(graph)
    data["environment"] = {"id": environment.id, "name": environment.name}
    return data


@router.get("/analysis/resilience")
def get_resilience(environment_id: str | None = None, db: Session = Depends(get_db)) -> dict:
    workspace = get_workspace(db)
    environment = get_environment(db, workspace.id, environment_id)
    graph = load_graph(db, workspace.id, environment.id)
    data = resilience_analysis(graph)
    data["environment"] = {"id": environment.id, "name": environment.name}
    return data


@router.post("/analysis/resilience/refresh")
def refresh_resilience(environment_id: str | None = None, db: Session = Depends(get_db)) -> dict:
    workspace = get_workspace(db)
    environment = get_environment(db, workspace.id, environment_id)
    graph = load_graph(db, workspace.id, environment.id)
    data = resilience_analysis(graph)
    db.execute(
        delete(ResilienceFinding).where(
            ResilienceFinding.workspace_id == workspace.id,
            ResilienceFinding.graph_version == graph.version,
        )
    )
    for finding in data["findings"]:
        db.add(
            ResilienceFinding(
                workspace_id=workspace.id,
                component_id=finding.get("component_id"),
                kind=finding["kind"],
                severity=finding["severity"],
                title=finding["title"],
                detail=finding["detail"],
                graph_version=graph.version,
            )
        )
    audit(db, workspace.id, "resilience.refreshed", "environment", environment.id, {"findings": len(data["findings"])})
    db.commit()
    data["environment"] = {"id": environment.id, "name": environment.name}
    data["persisted"] = True
    return data


@router.get("/graph/validation")
def graph_validation(environment_id: str | None = None, db: Session = Depends(get_db)) -> dict:
    workspace = get_workspace(db)
    environment = get_environment(db, workspace.id, environment_id)
    graph = load_graph(db, workspace.id, environment.id)
    errors, warnings = validate_graph(graph)
    return {
        "errors": errors,
        "warnings": warnings,
        "graph_version": graph.version,
        "components": len(graph.nodes),
        "dependencies": len(graph.edges),
    }


@router.get("/simulations/{left_id}/diff/{right_id}")
def diff_simulations(left_id: str, right_id: str, db: Session = Depends(get_db)) -> dict:
    workspace = get_workspace(db)
    left = db.get(SimulationRun, left_id)
    right = db.get(SimulationRun, right_id)
    if left is None or right is None or left.workspace_id != workspace.id or right.workspace_id != workspace.id:
        raise NotFound("Simulation run not found.")
    left_nodes = {n["id"]: n for n in (left.graph_snapshot or {}).get("nodes", [])}
    right_nodes = {n["id"]: n for n in (right.graph_snapshot or {}).get("nodes", [])}
    left_edges = {e["id"]: e for e in (left.graph_snapshot or {}).get("dependencies", [])}
    right_edges = {e["id"]: e for e in (right.graph_snapshot or {}).get("dependencies", [])}
    return {
        "left_id": left_id,
        "right_id": right_id,
        "nodes": {
            "added": [right_nodes[nid] for nid in right_nodes if nid not in left_nodes],
            "removed": [left_nodes[nid] for nid in left_nodes if nid not in right_nodes],
        },
        "dependencies": {
            "added": [right_edges[eid] for eid in right_edges if eid not in left_edges],
            "removed": [left_edges[eid] for eid in left_edges if eid not in right_edges],
        },
    }
