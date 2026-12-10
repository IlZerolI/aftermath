"""Workspace, environment, health and demo lifecycle endpoints."""
from __future__ import annotations

import ipaddress
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_db
from ..engine.graph import validate_graph
from ..models import Component, Dependency, Environment, Report, Scenario, SimulationRun, Webhook, Workspace
from ..schemas import DependencyOut
from ..seed import reset_demo, seed_demo
from ..services import NotFound, component_dict, get_workspace, load_graph, run_summary, audit
from ..models import AuditRecord

router = APIRouter(prefix="/api", tags=["system"])
settings = get_settings()


@router.get("/health")
def health(db: Session = Depends(get_db)) -> dict:
    db.execute(select(1))
    workspace = db.scalar(select(Workspace).limit(1))
    return {
        "status": "ok",
        "app": settings.app_name,
        "engine_version": settings.engine_version,
        "workspace": workspace.slug if workspace else None,
        "ai_enabled": settings.ai_enabled,
    }


@router.get("/settings")
def read_settings() -> dict:
    return settings.public_dict()


@router.get("/workspace")
def workspace_overview(db: Session = Depends(get_db)) -> dict:
    workspace = get_workspace(db)
    environments = db.scalars(
        select(Environment)
        .where(Environment.workspace_id == workspace.id)
        .order_by(Environment.created_at)
    ).all()
    env_payload = []
    for environment in environments:
        counts = {
            "components": db.scalar(
                select(func.count(Component.id)).where(Component.environment_id == environment.id)
            )
            or 0,
            "operations": db.scalar(
                select(func.count(Component.id)).where(
                    Component.environment_id == environment.id,
                    Component.type == "business_operation",
                )
            )
            or 0,
            "dependencies": db.scalar(
                select(func.count(Dependency.id)).where(
                    Dependency.workspace_id == workspace.id,
                    Dependency.source_id.in_(
                        select(Component.id).where(Component.environment_id == environment.id)
                    ),
                )
            )
            or 0,
        }
        env_payload.append(
            {
                "id": environment.id,
                "name": environment.name,
                "slug": environment.slug,
                "kind": environment.kind,
                "description": environment.description,
                "component_count": counts["components"],
                "operation_count": counts["operations"],
                "created_at": environment.created_at.isoformat(),
            }
        )
    default_env = next((e for e in environments if e.kind == "production"), environments[0] if environments else None)
    recent_runs = db.scalars(
        select(SimulationRun)
        .where(SimulationRun.workspace_id == workspace.id)
        .order_by(SimulationRun.created_at.desc())
        .limit(5)
    ).all()
    totals = {
        "components": db.scalar(
            select(func.count(Component.id)).where(Component.workspace_id == workspace.id)
        )
        or 0,
        "operations": db.scalar(
            select(func.count(Component.id)).where(
                Component.workspace_id == workspace.id, Component.type == "business_operation"
            )
        )
        or 0,
        "dependencies": db.scalar(
            select(func.count(Dependency.id)).where(Dependency.workspace_id == workspace.id)
        )
        or 0,
        "scenarios": db.scalar(
            select(func.count(Scenario.id)).where(Scenario.workspace_id == workspace.id)
        )
        or 0,
        "simulations": db.scalar(
            select(func.count(SimulationRun.id)).where(SimulationRun.workspace_id == workspace.id)
        )
        or 0,
        "reports": db.scalar(
            select(func.count(Report.id)).where(Report.workspace_id == workspace.id)
        )
        or 0,
    }
    critical = db.scalars(
        select(Component).where(
            Component.workspace_id == workspace.id,
            Component.type != "business_operation",
            Component.criticality == "critical",
        )
    ).all()
    return {
        "workspace": {
            "id": workspace.id,
            "name": workspace.name,
            "slug": workspace.slug,
            "description": workspace.description,
            "is_demo": workspace.is_demo,
            "created_at": workspace.created_at.isoformat(),
        },
        "environments": env_payload,
        "default_environment_id": default_env.id if default_env else None,
        "totals": totals,
        "recent_simulations": [run_summary(run) for run in recent_runs],
        "critical_components": [component_dict(c) for c in critical],
        "settings": settings.public_dict(),
    }


@router.post("/demo/load")
def load_demo(db: Session = Depends(get_db)) -> dict:
    workspace = get_workspace(db) if db.scalar(select(Workspace).limit(1)) else None
    if workspace is not None:
        return {"status": "exists", "workspace_id": workspace.id, "message": "Demonstration environment is already loaded."}
    workspace = seed_demo(db)
    return {"status": "seeded", "workspace_id": workspace.id, "message": "Demonstration environment loaded."}


@router.post("/demo/reset")
def restore_demo(db: Session = Depends(get_db)) -> dict:
    reset_demo(db)
    workspace = seed_demo(db)
    return {
        "status": "reset",
        "workspace_id": workspace.id,
        "message": "Demonstration data restored. All local edits were removed.",
    }


@router.get("/audit")
def list_audit(db: Session = Depends(get_db), limit: int = 30) -> dict:
    workspace = get_workspace(db)
    rows = db.scalars(
        select(AuditRecord)
        .where(AuditRecord.workspace_id == workspace.id)
        .order_by(AuditRecord.created_at.desc())
        .limit(min(max(limit, 1), 200))
    ).all()
    return {
        "items": [
            {
                "id": r.id,
                "action": r.action,
                "entity_type": r.entity_type,
                "entity_id": r.entity_id,
                "detail": r.detail,
                "created_at": r.created_at.isoformat(),
            }
            for r in rows
        ]
    }


class WebhookCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    url: str = Field(..., min_length=1, max_length=500)
    event: str = Field(..., min_length=1, max_length=80)
    enabled: bool = True


def _is_internal_host(host: str) -> bool:
    if host in {"localhost", "localhost.localdomain"}:
        return True
    if host.endswith(".local") or host.endswith(".internal"):
        return True
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return False
    return (
        address.is_loopback
        or address.is_private
        or address.is_link_local
        or address.is_unspecified
    )


def _webhook_url_error(url: str) -> str | None:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"}:
        return "Webhook URL must use http or https."
    host = (parsed.hostname or "").strip().lower()
    if not host:
        return "Webhook URL must include a host."
    if settings.allow_insecure_webhooks:
        return None
    if parsed.scheme != "https":
        return "Webhook URL must use https."
    if _is_internal_host(host):
        return "Webhook URL must not target a loopback, private or link-local address."
    return None


@router.get("/webhooks")
def list_webhooks(db: Session = Depends(get_db)):
    workspace = get_workspace(db)
    rows = db.scalars(
        select(Webhook)
        .where(Webhook.workspace_id == workspace.id)
        .order_by(Webhook.name)
    ).all()
    return {"items": [{"id": w.id, "name": w.name, "url": w.url, "event": w.event, "enabled": w.enabled, "created_at": w.created_at.isoformat()} for w in rows]}


@router.post("/webhooks", status_code=201)
def create_webhook(payload: WebhookCreate, db: Session = Depends(get_db)):
    workspace = get_workspace(db)
    url_error = _webhook_url_error(payload.url.strip())
    if url_error:
        raise HTTPException(status_code=422, detail=url_error)
    webhook = Webhook(
        workspace_id=workspace.id,
        name=payload.name,
        url=payload.url.strip(),
        event=payload.event,
        enabled=payload.enabled,
    )
    db.add(webhook)
    db.commit()
    db.refresh(webhook)
    audit(db, workspace.id, "webhook.created", "webhook", webhook.id, {"event": payload.event})
    return {"id": webhook.id, "name": webhook.name, "url": webhook.url, "event": webhook.event, "enabled": webhook.enabled, "created_at": webhook.created_at.isoformat()}


@router.delete("/webhooks/{webhook_id}", status_code=204)
def delete_webhook(webhook_id: str, db: Session = Depends(get_db)) -> Response:
    workspace = get_workspace(db)
    webhook = db.get(Webhook, webhook_id)
    if webhook is None or webhook.workspace_id != workspace.id:
        raise NotFound("Webhook not found.")
    db.delete(webhook)
    db.commit()
    return Response(status_code=204)
