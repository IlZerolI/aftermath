"""Optional AI endpoints. All AI output is advisory and clearly attributed."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..ai import AiResponseError, AiUnavailable, explain_evidence, chat_json, validate_proposal, PROPOSE_SYSTEM
from ..config import get_settings
from ..db import get_db
from ..engine import resilience_analysis
from ..engine.narrative import describe_result
from ..models import AiProposal, Component, Dependency, SimulationRun
from ..schemas import AiExplainRequest, AiProposalRequest
from ..services import Conflict, NotFound, audit, get_workspace, graph_from_snapshot

router = APIRouter(prefix="/api/ai", tags=["ai"])
settings = get_settings()


@router.get("/status")
def ai_status() -> dict:
    return {
        "enabled": settings.ai_enabled,
        "model": settings.ai_model if settings.ai_enabled else None,
        "mode": "provider" if settings.ai_enabled else "deterministic-only",
        "message": (
            "AI assistance is enabled. Simulation results always come from the deterministic engine."
            if settings.ai_enabled
            else "AI assistance is not configured. Every other feature works; deterministic explanations are available."
        ),
    }


@router.post("/explain")
def explain(payload: AiExplainRequest, db: Session = Depends(get_db)) -> dict:
    workspace = get_workspace(db)
    run = db.get(SimulationRun, payload.simulation_id)
    if run is None or run.workspace_id != workspace.id:
        raise NotFound("Simulation not found.")
    result = dict(run.result or {})
    # Findings must describe the graph at simulation time, never the live model.
    graph = graph_from_snapshot(run.graph_snapshot or {})
    findings = resilience_analysis(graph)["findings"]
    analysis_source = "simulation_snapshot" if run.graph_snapshot else "unavailable"
    if not settings.ai_enabled:
        return {
            "source": "deterministic",
            "ai_enabled": False,
            "analysis_source": analysis_source,
            "graph_version": run.graph_version,
            "summary": describe_result(result),
            "key_points": [
                f"Impact classification: {result['impact']['classification']}.",
                f"{result['counts']['affected_components']} of {result['counts']['total_components']} components changed state.",
                f"{result['counts']['affected_operations']} business operation(s) affected.",
            ],
            "uncertainties": result.get("assumptions", [])
            + ["No AI provider is configured; this text is generated directly from engine output."],
            "recommendations": [],
            "provider_error": None,
        }
    try:
        explanation = explain_evidence(result, findings, payload.audience)
    except (AiUnavailable, AiResponseError) as exc:
        return {
            "source": "deterministic",
            "ai_enabled": True,
            "summary": describe_result(result),
            "key_points": [],
            "uncertainties": [f"AI explanation unavailable: {exc}"],
            "recommendations": [],
            "provider_error": str(exc),
        }
    return {
        "source": "ai",
        "ai_enabled": True,
        "model": settings.ai_model,
        "provider_error": None,
        **explanation,
        "evidence": {
            "result_hash": run.result_hash,
            "graph_version": run.graph_version,
            "analysis_source": analysis_source,
            "impact": result["impact"]["classification"],
        },
    }


@router.post("/propose-model")
def propose_model(payload: AiProposalRequest, db: Session = Depends(get_db)) -> dict:
    workspace = get_workspace(db)
    if not settings.ai_enabled:
        raise AiUnavailable(
            "AI model proposals require a configured AI provider. You can still model "
            "infrastructure manually — the platform is fully functional without AI."
        )
    try:
        raw = chat_json(
            PROPOSE_SYSTEM,
            "Infrastructure description to model:\n" + payload.description,
        )
        proposal = validate_proposal(raw)
    except AiResponseError as exc:
        raise Conflict(str(exc))
    record = AiProposal(
        workspace_id=workspace.id,
        kind="model_proposal",
        prompt=payload.description,
        payload=proposal,
        status="pending",
    )
    db.add(record)
    audit(db, workspace.id, "ai.proposal.created", "ai_proposal", record.id, {"components": len(proposal["components"])})
    db.commit()
    db.refresh(record)
    return {
        "id": record.id,
        "status": record.status,
        "proposal": proposal,
        "note": "Review every component and dependency. Nothing is applied until you confirm.",
    }


@router.get("/proposals")
def list_proposals(db: Session = Depends(get_db)) -> dict:
    workspace = get_workspace(db)
    rows = db.scalars(
        select(AiProposal).where(AiProposal.workspace_id == workspace.id).order_by(AiProposal.created_at.desc())
    ).all()
    return {
        "items": [
            {
                "id": r.id,
                "kind": r.kind,
                "status": r.status,
                "prompt": r.prompt,
                "payload": r.payload,
                "created_at": r.created_at.isoformat(),
            }
            for r in rows
        ]
    }


@router.post("/proposals/{proposal_id}/apply")
def apply_proposal(proposal_id: str, environment_id: str, db: Session = Depends(get_db)) -> dict:
    """Apply a reviewed proposal. Explicit user action is required by the client."""
    workspace = get_workspace(db)
    proposal = db.get(AiProposal, proposal_id)
    if proposal is None or proposal.workspace_id != workspace.id:
        raise NotFound("Proposal not found.")
    if proposal.status != "pending":
        raise Conflict("This proposal has already been applied or dismissed.")
    from ..services import get_environment
    from ..models import Environment

    environment = get_environment(db, workspace.id, environment_id)
    payload = proposal.payload or {}
    created: dict[str, Component] = {}
    existing = db.scalars(
        select(Component).where(
            Component.workspace_id == workspace.id, Component.environment_id == environment.id
        )
    ).all()
    by_name = {c.name.lower(): c for c in existing}
    added = 0
    for spec in payload.get("components", []):
        key = spec["name"].lower()
        if key in by_name:
            created[key] = by_name[key]
            continue
        component = Component(
            workspace_id=workspace.id,
            environment_id=environment.id,
            name=spec["name"],
            description=spec.get("description", ""),
            type=spec.get("type", "custom"),
            status="unknown",
            criticality=spec.get("criticality", "medium"),
            owner=spec.get("owner", ""),
            tags=["ai-proposed"],
            metadata_json={"source": "ai_proposal", "proposal_id": proposal.id},
        )
        db.add(component)
        db.flush()
        created[key] = component
        added += 1
    deps_added = 0
    for spec in payload.get("dependencies", []):
        source = created.get(spec["source_name"].lower())
        target = created.get(spec["target_name"].lower())
        if source is None or target is None:
            continue
        exists = db.scalar(
            select(Dependency).where(
                Dependency.source_id == source.id,
                Dependency.target_id == target.id,
                Dependency.group_key == spec["group_key"],
            )
        )
        if exists:
            continue
        db.add(
            Dependency(
                workspace_id=workspace.id,
                source_id=source.id,
                target_id=target.id,
                group_key=spec["group_key"],
                policy=spec["policy"],
                threshold=spec["threshold"],
                description=spec.get("description", ""),
                importance="medium",
                metadata_json={"source": "ai_proposal", "proposal_id": proposal.id},
            )
        )
        deps_added += 1
    proposal.status = "applied"
    audit(db, workspace.id, "ai.proposal.applied", "ai_proposal", proposal.id, {"components": added, "dependencies": deps_added})
    db.commit()
    return {
        "status": "applied",
        "components_created": added,
        "dependencies_created": deps_added,
        "environment_id": environment.id,
        "note": "New components start with status 'unknown', which the engine treats as available and flags as an assumption.",
    }
