"""Counterfactual resilience planning: evaluate hypothetical infrastructure
changes against a temporary graph without touching the persisted graph."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..engine import build_graph, compare_simulations, simulate
from ..engine.graph import Edge, Node
from ..models import CounterfactualPlan, SimulationRun, Workspace
from ..schemas import (
    CounterfactualChange,
    CounterfactualPlanCreate,
    CounterfactualPlanOut,
    InitialState,
)
from ..services import (
    NotFound,
    audit,
    get_workspace,
    graph_from_snapshot,
)

router = APIRouter(prefix="/api/counterfactual", tags=["counterfactual"])


def _plan_out(plan: CounterfactualPlan) -> CounterfactualPlanOut:
    return CounterfactualPlanOut(
        id=plan.id,
        workspace_id=plan.workspace_id,
        baseline_run_id=plan.baseline_run_id,
        name=plan.name,
        description=plan.description,
        changes=plan.changes or [],
        baseline_result=plan.baseline_result or {},
        proposed_result=plan.proposed_result or {},
        comparison=plan.comparison or {},
        graph_version=plan.graph_version,
        created_at=plan.created_at,
    )


def _apply_changes_to_graph(
    graph_nodes: list[Node],
    graph_edges: list[Edge],
    changes: list[CounterfactualChange],
    workspace_id: str,
    environment_id: str,
) -> tuple[list[Node], list[Edge]]:
    """Apply proposed changes to in-memory node/edge lists. Returns new lists."""
    nodes = list(graph_nodes)
    edges = list(graph_edges)
    node_by_id = {n.id: n for n in nodes}
    edge_by_id = {e.id: e for e in edges}

    for change in changes:
        kind = change.kind
        if kind == "add_component":
            cid = change.component_id or change.name or f"temp-{len(nodes)}"
            nodes.append(
                Node(
                    id=cid,
                    name=change.name or cid,
                    type=change.type or "custom",
                    criticality=change.criticality or "medium",
                    status=change.status or "healthy",
                    owner=change.owner or "",
                    description="",
                    tags=(),
                    environment_id=change.environment_id or environment_id,
                )
            )
            node_by_id[cid] = nodes[-1]
        elif kind == "add_dependency":
            if not change.source_id or not change.target_id:
                continue
            eid = f"hypothetical:{change.source_id}->{change.target_id}:{change.group_key or 'default'}"
            edges.append(
                Edge(
                    id=eid,
                    source_id=change.source_id,
                    target_id=change.target_id,
                    group_key=change.group_key or "default",
                    policy=change.policy or "ALL_REQUIRED",
                    threshold=change.threshold or 1,
                    importance="medium",
                    description="",
                    fallback_exists=False,
                )
            )
            edge_by_id[eid] = edges[-1]
        elif kind == "update_dependency_policy":
            if not change.dependency_id or change.dependency_id not in edge_by_id:
                continue
            edge = edge_by_id[change.dependency_id]
            edge = Edge(
                id=edge.id,
                source_id=edge.source_id,
                target_id=edge.target_id,
                group_key=change.group_key or edge.group_key,
                policy=change.policy or edge.policy,
                threshold=change.threshold if change.threshold is not None else edge.threshold,
                importance=edge.importance,
                description=edge.description,
                fallback_exists=edge.fallback_exists,
            )
            edges = [edge if e.id == edge.id else e for e in edges]
            edge_by_id[edge.id] = edge
        elif kind == "remove_dependency":
            if change.dependency_id and change.dependency_id in edge_by_id:
                edges = [e for e in edges if e.id != change.dependency_id]
                edge_by_id.pop(change.dependency_id, None)
        elif kind == "set_component_status":
            if not change.component_id or change.component_id not in node_by_id:
                continue
            node = node_by_id[change.component_id]
            node = Node(
                id=node.id,
                name=node.name,
                type=node.type,
                criticality=node.criticality,
                status=change.status or node.status,
                owner=node.owner,
                description=node.description,
                tags=node.tags,
                environment_id=node.environment_id,
            )
            nodes = [node if n.id == node.id else n for n in nodes]
            node_by_id[node.id] = node

    return nodes, edges


@router.post("/plans", status_code=201, response_model=CounterfactualPlanOut)
def create_plan(payload: CounterfactualPlanCreate, db: Session = Depends(get_db)):
    workspace = get_workspace(db)

    baseline_run = db.get(SimulationRun, payload.baseline_run_id)
    if baseline_run is None or baseline_run.workspace_id != workspace.id:
        raise NotFound("Baseline simulation run not found.")

    initial_states = payload.initial_states or baseline_run.initial_states or []
    states = [
        s.model_dump() if hasattr(s, "model_dump") else s for s in initial_states
    ]

    # Reconstruct the baseline graph from the stored snapshot.
    baseline_graph = graph_from_snapshot(baseline_run.graph_snapshot or {})
    baseline_result = dict(baseline_run.result or {})
    baseline_result["simulation_id"] = baseline_run.id

    # Apply proposed changes to a temporary copy of the graph.
    hyp_nodes, hyp_edges = _apply_changes_to_graph(
        list(baseline_graph.nodes.values()),
        list(baseline_graph.edges),
        payload.changes,
        workspace.id,
        baseline_run.environment_id or "",
    )
    hypothetical_graph = build_graph(hyp_nodes, hyp_edges)

    # Run the same deterministic engine against the hypothetical graph.
    try:
        proposed = simulate(
            hypothetical_graph,
            states,
            scenario_name=f"Counterfactual: {payload.name}",
            scenario_description=payload.description,
            environment_name=baseline_run.environment_name,
            engine_version=baseline_run.engine_version,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=422,
            detail={
                "message": "The proposed changes produce an invalid graph or simulation.",
                "errors": [{"code": "invalid_proposed_graph", "message": str(exc)}],
            },
        ) from exc

    proposed["simulation_id"] = "counterfactual-proposed"
    proposed["is_hypothetical"] = True

    # Compare baseline vs proposed.
    comparison = compare_simulations([baseline_result, proposed])

    plan = CounterfactualPlan(
        workspace_id=workspace.id,
        baseline_run_id=baseline_run.id,
        name=payload.name,
        description=payload.description,
        changes=[c.model_dump() for c in payload.changes],
        baseline_result=baseline_result,
        proposed_result=proposed,
        comparison=comparison,
        graph_version=hypothetical_graph.version,
    )
    db.add(plan)
    db.flush()
    audit(
        db,
        workspace.id,
        "counterfactual.plan.created",
        "counterfactual_plan",
        plan.id,
        {"baseline_run_id": baseline_run.id, "changes": len(payload.changes)},
    )
    db.commit()
    db.refresh(plan)
    return _plan_out(plan)


@router.get("/plans", response_model=dict)
def list_plans(db: Session = Depends(get_db)):
    workspace = get_workspace(db)
    rows = db.scalars(
        select(CounterfactualPlan)
        .where(CounterfactualPlan.workspace_id == workspace.id)
        .order_by(CounterfactualPlan.created_at.desc())
    ).all()
    return {
        "items": [_plan_out(p) for p in rows],
        "total": len(rows),
    }


@router.get("/plans/{plan_id}", response_model=CounterfactualPlanOut)
def get_plan(plan_id: str, db: Session = Depends(get_db)):
    workspace = get_workspace(db)
    plan = db.get(CounterfactualPlan, plan_id)
    if plan is None or plan.workspace_id != workspace.id:
        raise NotFound("Counterfactual plan not found.")
    return _plan_out(plan)