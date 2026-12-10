"""Component, dependency and topology endpoints."""
from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..db import get_db
from ..engine import GraphValidationError, build_graph, simulate, validate_graph
from ..engine.graph import Edge, Node
from ..models import Component, ComponentNote, ComponentStatusHistory, Dependency, Environment, MaintenanceWindow
from ..schemas import ComponentCreate, ComponentUpdate, DependencyCreate, DependencyUpdate
from ..services import (
    Conflict,
    NotFound,
    audit,
    component_dict,
    dependency_dict,
    get_environment,
    get_workspace,
    load_graph,
    require_component,
    require_maintenance_window,
)

router = APIRouter(prefix="/api", tags=["infrastructure"])


def _related_payload(db: Session, workspace_id: str, component: Component) -> dict:
    graph = load_graph(db, workspace_id, component.environment_id)
    outgoing = [e for e in graph.edges if e.source_id == component.id]
    incoming = [e for e in graph.edges if e.target_id == component.id]
    operations = set()
    stack = [component.id]
    seen = set()
    while stack:
        current = stack.pop()
        if current in seen:
            continue
        seen.add(current)
        for dependent in graph.dependents.get(current, []):
            if graph.nodes[dependent].is_operation:
                operations.add(dependent)
            stack.append(dependent)
    return {
        "component": component_dict(component),
        "depends_on": [
            {
                "dependency_id": e.id,
                "group_key": e.group_key,
                "policy": e.policy,
                "threshold": e.threshold,
                "importance": e.importance,
                "fallback_exists": e.fallback_exists,
                "description": e.description,
                "component": component_dict(
                    db.get(Component, e.target_id)  # type: ignore[arg-type]
                ),
            }
            for e in sorted(outgoing, key=lambda e: (e.group_key, e.target_id))
        ],
        "depended_on_by": [
            {
                "dependency_id": e.id,
                "group_key": e.group_key,
                "policy": e.policy,
                "threshold": e.threshold,
                "importance": e.importance,
                "fallback_exists": e.fallback_exists,
                "description": e.description,
                "component": component_dict(
                    db.get(Component, e.source_id)  # type: ignore[arg-type]
                ),
            }
            for e in sorted(incoming, key=lambda e: (e.group_key, e.source_id))
        ],
        "reachable_operations": [
            {"id": oid, "name": graph.nodes[oid].name} for oid in sorted(operations)
        ],
        "graph_version": graph.version,
    }


@router.get("/components")
def list_components(
    environment_id: str | None = None,
    type: str | None = None,
    criticality: str | None = None,
    status: str | None = None,
    q: str | None = None,
    db: Session = Depends(get_db),
) -> dict:
    workspace = get_workspace(db)
    environment = get_environment(db, workspace.id, environment_id)
    stmt = select(Component).where(
        Component.workspace_id == workspace.id, Component.environment_id == environment.id
    )
    if type:
        stmt = stmt.where(Component.type == type)
    if criticality:
        stmt = stmt.where(Component.criticality == criticality)
    if status:
        stmt = stmt.where(Component.status == status)
    if q:
        stmt = stmt.where(func.lower(Component.name).contains(q.lower()))
    rows = db.scalars(stmt.order_by(Component.type, Component.name)).all()
    dependents = {}
    for row in rows:
        dependents[row.id] = 0
    graph = load_graph(db, workspace.id, environment.id)
    return {
        "environment_id": environment.id,
        "environment_name": environment.name,
        "items": [
            {
                **component_dict(c),
                "depends_on_count": len(graph.providers.get(c.id, [])),
                "depended_on_by_count": len(graph.dependents.get(c.id, [])),
                "is_operation": c.type == "business_operation",
            }
            for c in rows
        ],
        "total": len(rows),
        "graph_version": graph.version,
    }


@router.post("/components", status_code=201)
def create_component(
    payload: ComponentCreate, db: Session = Depends(get_db)
) -> dict:
    workspace = get_workspace(db)
    environment = db.get(Environment, payload.environment_id)
    if environment is None or environment.workspace_id != workspace.id:
        raise NotFound("Environment not found in this workspace.")
    component = Component(
        workspace_id=workspace.id,
        environment_id=environment.id,
        name=payload.name,
        description=payload.description,
        type=payload.type,
        status=payload.status,
        criticality=payload.criticality,
        owner=payload.owner,
        tags=payload.tags,
        cost_per_month=payload.cost_per_month,
        on_call_team=payload.on_call_team,
        escalation=payload.escalation,
        business_impact=payload.business_impact,
        slo_target=payload.slo_target,
    )
    db.add(component)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise Conflict("A component with this name already exists in the environment.")
    audit(db, workspace.id, "component.created", "component", component.id, {"name": component.name})
    db.commit()
    db.refresh(component)
    from ..planning import record_snapshot

    record_snapshot(db, workspace.id, environment.id, reason="component.created")
    return component_dict(component)


@router.get("/components/{component_id}")
def get_component(component_id: str, db: Session = Depends(get_db)) -> dict:
    workspace = get_workspace(db)
    component = db.get(Component, component_id)
    if component is None or component.workspace_id != workspace.id:
        raise NotFound("Component not found.")
    return _related_payload(db, workspace.id, component)


@router.patch("/components/{component_id}")
def update_component(
    component_id: str, payload: ComponentUpdate, db: Session = Depends(get_db)
) -> dict:
    workspace = get_workspace(db)
    component = db.get(Component, component_id)
    if component is None or component.workspace_id != workspace.id:
        raise NotFound("Component not found.")
    changes = payload.model_dump(exclude_unset=True)
    if not changes:
        raise Conflict("No fields were supplied.")
    if "status" in changes and changes["status"] is not None and changes["status"] != component.status:
        db.add(ComponentStatusHistory(component_id=component.id, status=changes["status"]))
    for key, value in changes.items():
        if value is not None:
            setattr(component, key, value)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise Conflict("A component with this name already exists in the environment.")
    audit(db, workspace.id, "component.updated", "component", component.id, {"fields": list(changes)})
    db.commit()
    db.refresh(component)
    from ..planning import record_snapshot

    record_snapshot(db, workspace.id, component.environment_id, reason="component.updated")
    return component_dict(component)


@router.delete("/components/{component_id}", status_code=204)
def delete_component(component_id: str, db: Session = Depends(get_db)) -> Response:
    workspace = get_workspace(db)
    component = db.get(Component, component_id)
    if component is None or component.workspace_id != workspace.id:
        raise NotFound("Component not found.")
    name = component.name
    environment_id = component.environment_id
    db.delete(component)
    audit(db, workspace.id, "component.deleted", "component", component_id, {"name": name})
    db.commit()
    from ..planning import record_snapshot

    record_snapshot(db, workspace.id, environment_id, reason="component.deleted")
    return Response(status_code=204)


@router.get("/dependencies")
def list_dependencies(environment_id: str | None = None, db: Session = Depends(get_db)) -> dict:
    workspace = get_workspace(db)
    environment = get_environment(db, workspace.id, environment_id)
    graph = load_graph(db, workspace.id, environment.id)
    rows = db.scalars(
        select(Dependency)
        .where(Dependency.workspace_id == workspace.id)
        .order_by(Dependency.group_key, Dependency.created_at)
    ).all()
    comp_ids = set(graph.nodes)
    return {
        "items": [
            dependency_dict(d, graph)
            for d in rows
            if d.source_id in comp_ids and d.target_id in comp_ids
        ],
        "environment_id": environment.id,
        "graph_version": graph.version,
    }


def _validate_new_edge(db: Session, workspace_id: str, dependency: DependencyCreate) -> None:
    source = db.get(Component, dependency.source_id)
    target = db.get(Component, dependency.target_id)
    if source is None or target is None or source.workspace_id != workspace_id or target.workspace_id != workspace_id:
        raise NotFound("Both components must exist in this workspace.")
    if source.environment_id != target.environment_id:
        raise Conflict("Dependencies must connect components in the same environment.")
    existing = db.scalars(
        select(Dependency).where(
            Dependency.workspace_id == workspace_id,
            Dependency.source_id == dependency.source_id,
            Dependency.group_key == dependency.group_key,
        )
    ).all()
    for row in existing:
        if row.policy != dependency.policy:
            raise Conflict(
                f"Requirement group '{dependency.group_key}' already uses policy {row.policy}."
            )
        if row.threshold != dependency.threshold:
            raise Conflict(
                f"Requirement group '{dependency.group_key}' already uses threshold {row.threshold}."
            )
        if row.target_id == dependency.target_id:
            raise Conflict("This dependency already exists in the group.")


@router.post("/dependencies", status_code=201)
def create_dependency(payload: DependencyCreate, db: Session = Depends(get_db)) -> dict:
    workspace = get_workspace(db)
    _validate_new_edge(db, workspace.id, payload)
    dependency = Dependency(
        workspace_id=workspace.id,
        source_id=payload.source_id,
        target_id=payload.target_id,
        group_key=payload.group_key,
        policy=payload.policy,
        threshold=payload.threshold,
        description=payload.description,
        importance=payload.importance,
        fallback_exists=payload.fallback_exists,
    )
    db.add(dependency)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise Conflict("This dependency already exists.")
    source = db.get(Component, payload.source_id)
    graph = load_graph(db, workspace.id, source.environment_id)  # type: ignore[union-attr]
    errors, _ = validate_graph(graph)
    if errors:
        db.rollback()
        raise GraphValidationError(errors)
    audit(
        db,
        workspace.id,
        "dependency.created",
        "dependency",
        dependency.id,
        {"source": payload.source_id, "target": payload.target_id, "group": payload.group_key},
    )
    db.commit()
    db.refresh(dependency)
    from ..planning import record_snapshot

    record_snapshot(db, workspace.id, source.environment_id, reason="dependency.created")
    return dependency_dict(dependency, graph)


@router.patch("/dependencies/{dependency_id}")
def update_dependency(
    dependency_id: str, payload: DependencyUpdate, db: Session = Depends(get_db)
) -> dict:
    workspace = get_workspace(db)
    dependency = db.get(Dependency, dependency_id)
    if dependency is None or dependency.workspace_id != workspace.id:
        raise NotFound("Dependency not found.")
    changes = payload.model_dump(exclude_unset=True)
    if not changes:
        raise Conflict("No fields were supplied.")
    for key, value in changes.items():
        if value is not None:
            setattr(dependency, key, value)
    if dependency.policy == "CUSTOM_THRESHOLD" and dependency.threshold < 1:
        db.rollback()
        raise Conflict("CUSTOM_THRESHOLD requires a threshold of at least 1.")
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise Conflict("The updated dependency conflicts with an existing relationship.")
    source = db.get(Component, dependency.source_id)
    graph = load_graph(db, workspace.id, source.environment_id)  # type: ignore[union-attr]
    errors, _ = validate_graph(graph)
    if errors:
        db.rollback()
        raise GraphValidationError(errors)
    audit(db, workspace.id, "dependency.updated", "dependency", dependency.id, {"fields": list(changes)})
    db.commit()
    db.refresh(dependency)
    from ..planning import record_snapshot

    record_snapshot(db, workspace.id, source.environment_id, reason="dependency.updated")
    return dependency_dict(dependency, graph)


@router.delete("/dependencies/{dependency_id}", status_code=204)
def delete_dependency(dependency_id: str, db: Session = Depends(get_db)) -> Response:
    workspace = get_workspace(db)
    dependency = db.get(Dependency, dependency_id)
    if dependency is None or dependency.workspace_id != workspace.id:
        raise NotFound("Dependency not found.")
    source = db.get(Component, dependency.source_id)
    environment_id = source.environment_id if source else None
    db.delete(dependency)
    audit(db, workspace.id, "dependency.deleted", "dependency", dependency_id, {})
    db.commit()
    if environment_id:
        from ..planning import record_snapshot

        record_snapshot(db, workspace.id, environment_id, reason="dependency.deleted")
    return Response(status_code=204)


@router.get("/graph")
def get_graph(environment_id: str | None = None, db: Session = Depends(get_db)) -> dict:
    workspace = get_workspace(db)
    environment = get_environment(db, workspace.id, environment_id)
    graph = load_graph(db, workspace.id, environment.id)
    errors, warnings = validate_graph(graph)
    return {
        "environment": {
            "id": environment.id,
            "name": environment.name,
            "kind": environment.kind,
        },
        "graph_version": graph.version,
        "nodes": [
            {
                "id": n.id,
                "name": n.name,
                "type": n.type,
                "criticality": n.criticality,
                "status": n.status,
                "owner": n.owner,
                "description": n.description,
                "tags": list(n.tags),
                "environment_id": n.environment_id,
                "is_operation": n.is_operation,
                "dependency_count": len(graph.providers.get(n.id, [])),
                "dependent_count": len(graph.dependents.get(n.id, [])),
            }
            for n in sorted(graph.nodes.values(), key=lambda n: (n.name, n.id))
        ],
        "edges": [
            {
                "id": e.id,
                "source": e.source_id,
                "target": e.target_id,
                "group_key": e.group_key,
                "policy": e.policy,
                "threshold": e.threshold,
                "importance": e.importance,
                "description": e.description,
                "fallback_exists": e.fallback_exists,
            }
            for e in sorted(graph.edges, key=lambda e: (e.source_id, e.group_key, e.target_id))
        ],
        "validation": {"errors": errors, "warnings": warnings},
    }


@router.get("/graph/export")
def export_graph(environment_id: str | None = None, db: Session = Depends(get_db)) -> dict:
    workspace = get_workspace(db)
    environment = get_environment(db, workspace.id, environment_id)
    graph = load_graph(db, workspace.id, environment.id)
    payload = graph.snapshot()
    payload["environment"] = environment.name
    payload["workspace"] = workspace.slug
    return payload


class NoteCreate(BaseModel):
    body: str
    author: str = "operator"


@router.get("/components/{component_id}/notes")
def list_component_notes(component_id: str, db: Session = Depends(get_db)):
    workspace = get_workspace(db)
    require_component(db, workspace.id, component_id)
    notes = db.scalars(
        select(ComponentNote).where(ComponentNote.component_id == component_id).order_by(ComponentNote.created_at.desc())
    ).all()
    return {
        "items": [
            {"id": n.id, "author": n.author, "body": n.body, "created_at": n.created_at.isoformat()}
            for n in notes
        ]
    }


@router.post("/components/{component_id}/notes")
def create_component_note(component_id: str, payload: NoteCreate, db: Session = Depends(get_db)):
    workspace = get_workspace(db)
    require_component(db, workspace.id, component_id)
    note = ComponentNote(component_id=component_id, author=payload.author, body=payload.body)
    db.add(note)
    db.commit()
    audit(db, workspace.id, "component.note.created", "component", component_id, {"author": payload.author})
    return {"id": note.id, "author": note.author, "body": note.body, "created_at": note.created_at.isoformat()}


class MaintenanceWindowCreate(BaseModel):
    component_id: str
    start_at: str
    end_at: str
    reason: str = ""


@router.get("/maintenance-windows")
def list_maintenance_windows(component_id: str | None = None, db: Session = Depends(get_db)):
    workspace = get_workspace(db)
    stmt = (
        select(MaintenanceWindow)
        .join(Component, MaintenanceWindow.component_id == Component.id)
        .where(Component.workspace_id == workspace.id)
    )
    if component_id:
        stmt = stmt.where(MaintenanceWindow.component_id == component_id)
    rows = db.scalars(stmt.order_by(MaintenanceWindow.start_at)).all()
    return {
        "items": [
            {
                "id": w.id,
                "component_id": w.component_id,
                "start_at": w.start_at.isoformat(),
                "end_at": w.end_at.isoformat(),
                "reason": w.reason,
            }
            for w in rows
        ]
    }


@router.post("/maintenance-windows", status_code=201)
def create_maintenance_window(payload: MaintenanceWindowCreate, db: Session = Depends(get_db)):
    workspace = get_workspace(db)
    require_component(db, workspace.id, payload.component_id)
    try:
        start = datetime.fromisoformat(payload.start_at.replace("Z", "+00:00"))
        end = datetime.fromisoformat(payload.end_at.replace("Z", "+00:00"))
    except ValueError:
        raise Conflict("Invalid ISO datetime.")
    if end <= start:
        raise Conflict("End must be after start.")
    window = MaintenanceWindow(component_id=payload.component_id, start_at=start, end_at=end, reason=payload.reason)
    db.add(window)
    db.commit()
    db.refresh(window)
    audit(db, workspace.id, "maintenance_window.created", "component", payload.component_id, {"reason": payload.reason})
    return {"id": window.id, "component_id": window.component_id, "start_at": window.start_at.isoformat(), "end_at": window.end_at.isoformat(), "reason": window.reason}


@router.delete("/maintenance-windows/{window_id}", status_code=204)
def delete_maintenance_window(window_id: str, db: Session = Depends(get_db)) -> Response:
    workspace = get_workspace(db)
    window = require_maintenance_window(db, workspace.id, window_id)
    db.delete(window)
    db.commit()
    return Response(status_code=204)


@router.get("/components/{component_id}/status-history")
def list_status_history(component_id: str, db: Session = Depends(get_db)):
    workspace = get_workspace(db)
    require_component(db, workspace.id, component_id)
    rows = db.scalars(
        select(ComponentStatusHistory)
        .where(ComponentStatusHistory.component_id == component_id)
        .order_by(ComponentStatusHistory.recorded_at.desc())
    ).all()
    return {"items": [{"id": r.id, "status": r.status, "recorded_at": r.recorded_at.isoformat(), "note": r.note} for r in rows]}
