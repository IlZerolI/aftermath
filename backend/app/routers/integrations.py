"""Read-only external database connector endpoints."""
from __future__ import annotations

import hashlib
import re
from typing import Any
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from ..db import get_db
from ..engine import build_graph, validate_graph
from ..engine.graph import Edge, Node
from ..models import Component, Dependency, ImportBatch, utcnow
from ..services import audit, get_environment, get_workspace, load_graph

router = APIRouter(prefix="/api/integrations/database", tags=["integrations"])

MAX_ROWS = 5000


class DatabaseConnectionRequest(BaseModel):
    database_url: str = Field(..., min_length=1)
    components_query: str = Field(
        default="SELECT name, description, type, status, criticality, owner, tags FROM components"
    )
    dependencies_query: str = Field(
        default="SELECT source, target, policy, group_key, threshold, importance, description, fallback_exists FROM dependencies"
    )
    environment_id: str | None = None


class DatabaseTestResponse(BaseModel):
    ok: bool
    component_columns: list[str]
    dependency_columns: list[str]
    component_sample: list[dict[str, Any]]
    dependency_sample: list[dict[str, Any]]
    component_rows: int
    dependency_rows: int
    message: str | None = None


class DatabaseImportResponse(BaseModel):
    components_created: int
    components_updated: int
    dependencies_created: int
    dependencies_updated: int
    batch_id: str | None = None
    warnings: list[str]


class DatabasePreviewResponse(BaseModel):
    """What an import would change, without writing anything."""

    environment_id: str
    components_created: list[str]
    components_updated: list[str]
    components_unchanged: list[str]
    dependencies_created: int
    dependencies_updated: int
    warnings: list[str]


def _redact_url(value: str) -> str:
    """Remove credentials from any connection string before it is shown or logged."""
    return re.sub(r"//[^/@\s]+@", "//***@", value)


def _source_label(url: str) -> str:
    parsed = urlparse(_redact_url(url))
    host = parsed.hostname or "unknown-host"
    database = parsed.path.lstrip("/") or ""
    return f"{parsed.scheme}://{host}" + (f"/{database}" if database else "")


def _hash_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:32]


def _validate_query(query: str, label: str) -> str:
    cleaned = query.strip()
    if not cleaned:
        raise HTTPException(status_code=400, detail=f"{label} query is required.")
    if not re.match(r"^\s*select\b", cleaned, re.IGNORECASE):
        raise HTTPException(status_code=400, detail=f"{label} query must start with SELECT.")
    # Reject obvious multi-statement input.
    if ";" in cleaned.rstrip(";"):
        raise HTTPException(status_code=400, detail=f"{label} query must contain a single statement.")
    return cleaned.rstrip(";")


def _engine(url: str):
    from sqlalchemy import create_engine

    connect_args = {}
    lowered = url.lower()
    if lowered.startswith("postgresql"):
        connect_args = {"connect_timeout": 5}
    elif lowered.startswith("mysql"):
        connect_args = {"connect_timeout": 5}
    try:
        return create_engine(url, pool_pre_ping=True, connect_args=connect_args)
    except Exception as exc:  # pragma: no cover - defensive
        raise HTTPException(
            status_code=400, detail=f"Invalid database URL: {_redact_url(str(exc))}"
        ) from exc


def _run_query(url: str, query: str) -> list[dict[str, Any]]:
    engine = _engine(url)
    try:
        with engine.connect() as connection:
            # Enforce read-only access where the backend supports it.
            lowered = url.lower()
            if lowered.startswith("postgresql"):
                connection.execute(text("SET TRANSACTION READ ONLY"))
                connection.execute(text("SET statement_timeout = 15000"))
            elif lowered.startswith("sqlite"):
                connection.exec_driver_sql("PRAGMA query_only = ON")
            result = connection.execute(text(query))
            columns = list(result.keys())
            rows = result.fetchmany(MAX_ROWS)
            return [dict(zip(columns, row)) for row in rows]
    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=400,
            detail="Database query failed: "
            + _redact_url(str(exc.orig if getattr(exc, "orig", None) else exc)),
        )
    finally:
        engine.dispose()


def _normalise(value: Any) -> Any:
    if isinstance(value, (bytes, bytearray)):
        return value.decode("utf-8", "replace")
    return value


def _column_map(columns: list[str]) -> dict[str, str]:
    return {column.lower(): column for column in columns}


def _get(row: dict[str, Any], columns: dict[str, str], *names: str) -> Any:
    for name in names:
        actual = columns.get(name.lower())
        if actual is not None and actual in row:
            return _normalise(row[actual])
    return None


def _as_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    if isinstance(value, str):
        return [item.strip() for item in value.split(",") if item.strip()]
    return [str(value).strip()]


def _component_changed(existing: Component, proposed: dict) -> bool:
    return any(
        getattr(existing, field) != proposed[field]
        for field in ("description", "type", "status", "criticality", "owner")
    ) or list(existing.tags or []) != proposed["tags"]


def _dependency_changed(existing: Dependency, proposed: dict) -> bool:
    return any(
        getattr(existing, field) != proposed[field]
        for field in ("policy", "threshold", "importance", "description", "fallback_exists")
    )


@router.post("/test", response_model=DatabaseTestResponse)
def test_connection(payload: DatabaseConnectionRequest, db: Session = Depends(get_db)):
    components_query = _validate_query(payload.components_query, "Components")
    dependencies_query = _validate_query(payload.dependencies_query, "Dependencies")

    component_rows = _run_query(payload.database_url, components_query)
    dependency_rows = _run_query(payload.database_url, dependencies_query)

    component_columns = list(component_rows[0].keys()) if component_rows else []
    dependency_columns = list(dependency_rows[0].keys()) if dependency_rows else []

    return DatabaseTestResponse(
        ok=True,
        component_columns=component_columns,
        dependency_columns=dependency_columns,
        component_sample=component_rows[:5],
        dependency_sample=dependency_rows[:5],
        component_rows=len(component_rows),
        dependency_rows=len(dependency_rows),
    )


@router.post("/import", response_model=DatabaseImportResponse)
def import_data(payload: DatabaseConnectionRequest, db: Session = Depends(get_db)):
    return _execute_import(payload, db, persist=True)


@router.post("/preview", response_model=DatabasePreviewResponse)
def preview_import(payload: DatabaseConnectionRequest, db: Session = Depends(get_db)):
    """Show exactly what an import would create or update, without writing."""
    return _execute_import(payload, db, persist=False)


def _execute_import(
    payload: DatabaseConnectionRequest, db: Session, *, persist: bool
) -> DatabaseImportResponse | DatabasePreviewResponse:
    workspace = get_workspace(db)
    environment = get_environment(db, workspace.id, payload.environment_id)

    components_query = _validate_query(payload.components_query, "Components")
    dependencies_query = _validate_query(payload.dependencies_query, "Dependencies")

    component_rows = _run_query(payload.database_url, components_query)
    dependency_rows = _run_query(payload.database_url, dependencies_query)

    component_columns = _column_map(list(component_rows[0].keys()) if component_rows else [])
    dependency_columns = _column_map(list(dependency_rows[0].keys()) if dependency_rows else [])

    VALID_TYPES = {
        "application", "api_service", "database", "auth_provider", "network", "dns",
        "storage", "cloud", "external_provider", "message_queue", "monitoring",
        "business_operation", "custom",
    }
    VALID_STATUSES = {"healthy", "degraded", "unavailable", "maintenance", "unknown"}
    VALID_CRITICALITIES = {"low", "medium", "high", "critical"}
    VALID_POLICIES = {"ALL_REQUIRED", "ANY_REQUIRED", "OPTIONAL", "CUSTOM_THRESHOLD"}

    warnings: list[str] = []
    errors: list[dict] = []

    # Load existing components in the environment for name resolution.
    existing_components = db.scalars(
        select(Component).where(Component.environment_id == environment.id)
    ).all()
    existing_by_name = {c.name: c for c in existing_components}

    # --- Phase A: parse and normalise everything in memory. Nothing is written yet. ---
    proposed_components: dict[str, dict] = {}
    name_to_temp_id: dict[str, str] = {c.name: c.id for c in existing_components}
    for c in existing_components:
        name_to_temp_id[c.id] = c.id

    for row in component_rows:
        name = _get(row, component_columns, "name", "component", "component_name", "title")
        if not name:
            warnings.append("Skipped a component row without a name.")
            continue
        name = str(name).strip()
        component_type = str(_get(row, component_columns, "type", "component_type") or "application").strip().lower()
        if component_type not in VALID_TYPES:
            warnings.append(f"Unknown type '{component_type}' for {name}; defaulted to custom.")
            component_type = "custom"
        status = str(_get(row, component_columns, "status", "health", "state") or "healthy").strip().lower()
        if status not in VALID_STATUSES:
            warnings.append(f"Unknown status '{status}' for {name}; defaulted to unknown.")
            status = "unknown"
        criticality = str(_get(row, component_columns, "criticality", "severity", "priority") or "medium").strip().lower()
        if criticality not in VALID_CRITICALITIES:
            warnings.append(f"Unknown criticality '{criticality}' for {name}; defaulted to medium.")
            criticality = "medium"
        owner = str(_get(row, component_columns, "owner", "team", "maintainer") or "").strip()
        description = str(_get(row, component_columns, "description", "details", "notes") or "").strip()
        tags = _as_list(_get(row, component_columns, "tags", "labels"))

        proposed_components[name] = {
            "name": name,
            "type": component_type,
            "status": status,
            "criticality": criticality,
            "owner": owner,
            "description": description,
            "tags": tags,
            "environment_id": environment.id,
        }
        name_to_temp_id[name] = name  # temporary id used while building the validation graph

    # --- Phase B: parse dependencies into the validation graph. Collect fatal errors. ---
    proposed_dependencies: list[dict] = []
    seen_edges: set[tuple[str, str, str]] = set()

    for row in dependency_rows:
        source_name = str(_get(row, dependency_columns, "source", "source_name", "from", "dependent") or "").strip()
        target_name = str(_get(row, dependency_columns, "target", "target_name", "to", "dependency") or "").strip()
        if not source_name or not target_name:
            warnings.append("Skipped a dependency row without source and target.")
            continue
        if source_name not in name_to_temp_id or target_name not in name_to_temp_id:
            errors.append({
                "code": "missing_component",
                "message": f"Dependency {source_name} -> {target_name}: component not found in imported data or environment.",
            })
            continue
        source_id = name_to_temp_id[source_name]
        target_id = name_to_temp_id[target_name]
        if source_id == target_id:
            errors.append({
                "code": "self_dependency",
                "message": f"{source_name} cannot depend on itself.",
            })
            continue

        policy = str(_get(row, dependency_columns, "policy", "requirement_policy") or "ALL_REQUIRED").strip().upper()
        if policy not in VALID_POLICIES:
            errors.append({
                "code": "invalid_policy",
                "message": f"Unknown policy '{policy}' for {source_name} -> {target_name}.",
            })
            continue
        group_key = str(_get(row, dependency_columns, "group_key", "group", "requirement_group") or "default").strip() or "default"
        threshold = _get(row, dependency_columns, "threshold", "custom_threshold")
        try:
            threshold = int(threshold) if threshold is not None else 1
        except (TypeError, ValueError):
            errors.append({
                "code": "invalid_threshold",
                "message": f"Invalid threshold for {source_name} -> {target_name}.",
            })
            continue
        importance = str(_get(row, dependency_columns, "importance") or "medium").strip().lower()
        if importance not in VALID_CRITICALITIES:
            importance = "medium"
        description = str(_get(row, dependency_columns, "description", "details", "notes") or "").strip()
        fallback_exists = bool(_get(row, dependency_columns, "fallback_exists", "fallback", "redundant"))

        edge_key = (source_id, target_id, group_key)
        if edge_key in seen_edges:
            errors.append({
                "code": "duplicate_dependency",
                "message": f"Duplicate dependency {source_name} -> {target_name} in group '{group_key}'.",
            })
            continue
        seen_edges.add(edge_key)

        proposed_dependencies.append({
            "source_id": source_id,
            "target_id": target_id,
            "source_name": source_name,
            "target_name": target_name,
            "group_key": group_key,
            "policy": policy,
            "threshold": threshold,
            "importance": importance,
            "description": description,
            "fallback_exists": fallback_exists,
        })

    # --- Phase C: build the full hypothetical graph (existing + proposed) and validate it. ---
    existing_graph = load_graph(db, workspace.id, environment.id)

    proposed_nodes = []
    for name, comp in proposed_components.items():
        if name in existing_by_name:
            continue  # already represented in the existing graph
        proposed_nodes.append(
            Node(
                id=name,
                name=name,
                type=comp["type"],
                criticality=comp["criticality"],
                status=comp["status"],
                owner=comp["owner"],
                description=comp["description"],
                tags=tuple(comp["tags"]),
                environment_id=comp["environment_id"],
            )
        )

    proposed_edges = []
    for dep in proposed_dependencies:
        proposed_edges.append(
            Edge(
                id=f"import:{dep['source_id']}->{dep['target_id']}:{dep['group_key']}",
                source_id=dep["source_id"],
                target_id=dep["target_id"],
                group_key=dep["group_key"],
                policy=dep["policy"],
                threshold=dep["threshold"],
                importance=dep["importance"],
                description=dep["description"],
                fallback_exists=dep["fallback_exists"],
            )
        )

    validation_graph = build_graph(
        list(existing_graph.nodes.values()) + proposed_nodes,
        list(existing_graph.edges) + proposed_edges,
    )
    graph_errors, _ = validate_graph(validation_graph)
    errors.extend(graph_errors)

    # --- Phase D: reject the whole import if anything is fatally invalid. ---
    if errors:
        db.rollback()
        raise HTTPException(
            status_code=422,
            detail={
                "message": "Import rejected: the imported infrastructure would produce an invalid graph. Nothing was saved.",
                "errors": errors,
            },
        )

    # --- Phase E: classify changes, then either preview or persist. ---
    existing_deps = db.scalars(
        select(Dependency).where(Dependency.workspace_id == workspace.id)
    ).all()
    deps_by_key = {(d.source_id, d.target_id, d.group_key): d for d in existing_deps}

    to_create: list[str] = []
    to_update: list[str] = []
    unchanged: list[str] = []
    for name, comp in proposed_components.items():
        existing = existing_by_name.get(name)
        if existing is None:
            to_create.append(name)
        elif _component_changed(existing, comp):
            to_update.append(name)
        else:
            unchanged.append(name)

    def dependency_state(dep: dict) -> str:
        source = existing_by_name.get(dep["source_name"])
        target = existing_by_name.get(dep["target_name"])
        row = deps_by_key.get((source.id, target.id, dep["group_key"])) if source and target else None
        if row is None:
            return "create"
        return "update" if _dependency_changed(row, dep) else "unchanged"

    dep_states = [dependency_state(dep) for dep in proposed_dependencies]

    if not persist:
        return DatabasePreviewResponse(
            environment_id=environment.id,
            components_created=sorted(to_create),
            components_updated=sorted(to_update),
            components_unchanged=sorted(unchanged),
            dependencies_created=dep_states.count("create"),
            dependencies_updated=dep_states.count("update"),
            warnings=warnings,
        )

    batch = ImportBatch(
        workspace_id=workspace.id,
        environment_id=environment.id,
        source_label=_source_label(payload.database_url),
        queries_hash=_hash_text(
            payload.components_query + "|" + payload.dependencies_query
        ),
        status="running",
        warnings=warnings,
        started_at=utcnow(),
    )
    db.add(batch)
    db.flush()
    provenance = {
        "source": "database_import",
        "import_batch_id": batch.id,
        "source_label": batch.source_label,
        "last_verified_at": batch.started_at.isoformat(),
    }

    name_to_id: dict[str, str] = {c.name: c.id for c in existing_components}
    for name, comp in proposed_components.items():
        existing = existing_by_name.get(name)
        if existing is not None:
            for field in ("description", "type", "status", "criticality", "owner", "tags"):
                setattr(existing, field, comp[field])
            existing.metadata_json = {**(existing.metadata_json or {}), **provenance}
            existing.provenance_source = "import"
            existing.confidence = "reported"
            existing.last_verified_at = utcnow()
            name_to_id[name] = existing.id
            continue
        component = Component(
            workspace_id=workspace.id,
            environment_id=environment.id,
            name=comp["name"],
            description=comp["description"],
            type=comp["type"],
            status=comp["status"],
            criticality=comp["criticality"],
                            owner=comp["owner"],
                tags=comp["tags"],
                metadata_json=dict(provenance),
                provenance_source="import",
                confidence="reported",
                last_verified_at=utcnow(),
            )
        db.add(component)
        db.flush()
        name_to_id[name] = component.id

    dependencies_created = 0
    dependencies_updated = 0
    for dep, state in zip(proposed_dependencies, dep_states):
        source_id = name_to_id[dep["source_name"]]
        target_id = name_to_id[dep["target_name"]]
        row = deps_by_key.get((source_id, target_id, dep["group_key"]))
        if row is not None:
            if state == "update":
                for field in ("policy", "threshold", "importance", "description", "fallback_exists"):
                    setattr(row, field, dep[field])
                dependencies_updated += 1
            row.metadata_json = {**(row.metadata_json or {}), **provenance}
            row.provenance_source = "import"
            row.confidence = "reported"
            row.last_verified_at = utcnow()
            continue
        db.add(
            Dependency(
                workspace_id=workspace.id,
                source_id=source_id,
                target_id=target_id,
                group_key=dep["group_key"],
                policy=dep["policy"],
                threshold=dep["threshold"],
                importance=dep["importance"],
                description=dep["description"],
                fallback_exists=dep["fallback_exists"],
                metadata_json=dict(provenance),
                provenance_source="import",
                confidence="reported",
                last_verified_at=utcnow(),
            )
        )
        dependencies_created += 1

    counts = {
        "components_created": len(to_create),
        "components_updated": len(to_update),
        "components_unchanged": len(unchanged),
        "dependencies_created": dependencies_created,
        "dependencies_updated": dependencies_updated,
    }
    batch.status = "completed"
    batch.finished_at = utcnow()
    batch.counts = counts
    audit(db, workspace.id, "database_import", "environment", environment.id, {
        "batch_id": batch.id,
        **counts,
        "warnings": len(warnings),
    })
    db.commit()
    from ..planning import record_snapshot

    record_snapshot(db, workspace.id, environment.id, reason="database.import")
    return DatabaseImportResponse(
        components_created=counts["components_created"],
        components_updated=counts["components_updated"],
        dependencies_created=dependencies_created,
        dependencies_updated=dependencies_updated,
        batch_id=batch.id,
        warnings=warnings,
    )
