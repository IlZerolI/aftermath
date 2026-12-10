"""Planning, snapshot, domain, impact, suite, job and tenancy endpoints."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..engine.graph import validate_graph
from ..models import (
    AnalysisJob,
    BusinessService,
    Component,
    CounterfactualPlan,
    Environment,
    FailureDomain,
    FailureDomainMember,
    GraphSnapshot,
    Membership,
    Report,
    Scenario,
    ScenarioSuite,
    ScenarioSuiteItem,
    SimulationRun,
    User,
    Workspace,
    utcnow,
)
from ..planning import (
    apply_overlay,
    build_portfolio,
    change_verdict,
    enqueue_job,
    environment_risk,
    evaluate_change_plan,
    evidence_packet,
    generated_scenarios,
    impact_report,
    job_dict,
    record_snapshot,
    recommendations,
    snapshot_dict,
    snapshot_diff,
    suite_dict,
)
from ..schemas import InitialState
from ..security import current_actor, hash_token, new_token
from ..services import (
    Conflict,
    NotFound,
    audit,
    get_environment,
    get_workspace,
    graph_from_snapshot,
    iso,
    run_dict,
    run_simulation,
)

router = APIRouter(prefix="/api", tags=["planning"])


# --------------------------------------------------------------------------
# Snapshots (Phase 1.1)
# --------------------------------------------------------------------------


class SnapshotCreate(BaseModel):
    reason: str = Field(default="manual", max_length=120)


@router.post("/environments/{environment_id}/snapshots", status_code=201)
def create_snapshot(environment_id: str, payload: SnapshotCreate, db: Session = Depends(get_db)) -> dict:
    workspace = get_workspace(db)
    environment = get_environment(db, workspace.id, environment_id)
    actor = current_actor()
    created = record_snapshot(
        db,
        workspace.id,
        environment.id,
        reason=payload.reason,
        created_by=actor.get("email") or "local",
    )
    if created is None:
        latest = db.scalar(
            select(GraphSnapshot)
            .where(GraphSnapshot.environment_id == environment.id)
            .order_by(GraphSnapshot.created_at.desc())
            .limit(1)
        )
        return {"status": "unchanged", "snapshot": snapshot_dict(latest) if latest else None}
    audit(db, workspace.id, "snapshot.created", "graph_snapshot", created.id, {"reason": payload.reason})
    db.commit()
    return {"status": "created", "snapshot": snapshot_dict(created)}


@router.get("/environments/{environment_id}/snapshots")
def list_snapshots(environment_id: str, db: Session = Depends(get_db)) -> dict:
    workspace = get_workspace(db)
    environment = get_environment(db, workspace.id, environment_id)
    rows = db.scalars(
        select(GraphSnapshot)
        .where(GraphSnapshot.environment_id == environment.id)
        .order_by(GraphSnapshot.created_at.desc())
        .limit(100)
    ).all()
    return {"items": [snapshot_dict(row) for row in rows], "total": len(rows)}


@router.get("/snapshots/{snapshot_id}")
def get_snapshot(snapshot_id: str, db: Session = Depends(get_db)) -> dict:
    workspace = get_workspace(db)
    row = db.get(GraphSnapshot, snapshot_id)
    if row is None or row.workspace_id != workspace.id:
        raise NotFound("Snapshot not found.")
    return snapshot_dict(row, include_graph=True)


@router.get("/snapshots/{first_id}/diff/{second_id}")
def diff_snapshots(first_id: str, second_id: str, db: Session = Depends(get_db)) -> dict:
    workspace = get_workspace(db)
    first = db.get(GraphSnapshot, first_id)
    second = db.get(GraphSnapshot, second_id)
    if (
        first is None
        or second is None
        or first.workspace_id != workspace.id
        or second.workspace_id != workspace.id
    ):
        raise NotFound("Snapshot not found.")
    if first.environment_id != second.environment_id:
        raise Conflict("Snapshots belong to different environments and cannot be diffed.")
    return snapshot_diff(first, second)


# --------------------------------------------------------------------------
# Model debt, confidence and failure domains (Phase 1.2-1.3)
# --------------------------------------------------------------------------


@router.get("/environments/{environment_id}/risk")
def environment_model_risk(environment_id: str, db: Session = Depends(get_db)) -> dict:
    workspace = get_workspace(db)
    environment = get_environment(db, workspace.id, environment_id)
    return environment_risk(db, workspace.id, environment.id)


class DomainCreate(BaseModel):
    environment_id: str
    name: str = Field(min_length=1, max_length=120)
    kind: Literal["provider", "region", "network", "platform", "other"] = "other"
    provider: str = Field(default="", max_length=120)
    scope: str = Field(default="", max_length=200)
    description: str = Field(default="", max_length=2000)


class DomainMemberCreate(BaseModel):
    component_id: str
    role: str = Field(default="member", max_length=40)


def _domain_dict(domain: FailureDomain, members: list[dict]) -> dict:
    return {
        "id": domain.id,
        "workspace_id": domain.workspace_id,
        "environment_id": domain.environment_id,
        "name": domain.name,
        "kind": domain.kind,
        "provider": domain.provider,
        "scope": domain.scope,
        "description": domain.description,
        "members": members,
        "created_at": iso(domain.created_at),
    }


@router.post("/failure-domains", status_code=201)
def create_domain(payload: DomainCreate, db: Session = Depends(get_db)) -> dict:
    workspace = get_workspace(db)
    environment = get_environment(db, workspace.id, payload.environment_id)
    duplicate = db.scalar(
        select(FailureDomain).where(
            FailureDomain.environment_id == environment.id, FailureDomain.name == payload.name
        )
    )
    if duplicate is not None:
        raise Conflict("A failure domain with this name already exists in the environment.")
    domain = FailureDomain(
        workspace_id=workspace.id,
        environment_id=environment.id,
        name=payload.name.strip(),
        kind=payload.kind,
        provider=payload.provider.strip(),
        scope=payload.scope.strip(),
        description=payload.description.strip(),
    )
    db.add(domain)
    audit(db, workspace.id, "failure_domain.created", "failure_domain", domain.id, {"name": domain.name})
    db.commit()
    db.refresh(domain)
    return _domain_dict(domain, [])


@router.get("/failure-domains")
def list_domains(environment_id: str | None = None, db: Session = Depends(get_db)) -> dict:
    workspace = get_workspace(db)
    environment = get_environment(db, workspace.id, environment_id)
    domains = db.scalars(
        select(FailureDomain)
        .where(FailureDomain.environment_id == environment.id)
        .order_by(FailureDomain.name)
    ).all()
    memberships = db.scalars(
        select(FailureDomainMember).where(
            FailureDomainMember.domain_id.in_([d.id for d in domains])
        )
    ).all()
    by_domain: dict[str, list[dict]] = {}
    for member in memberships:
        component = db.get(Component, member.component_id)
        by_domain.setdefault(member.domain_id, []).append(
            {
                "component_id": member.component_id,
                "component_name": component.name if component else "Deleted component",
                "role": member.role,
            }
        )
    return {
        "items": [_domain_dict(domain, by_domain.get(domain.id, [])) for domain in domains],
        "environment_id": environment.id,
    }


@router.post("/failure-domains/{domain_id}/members", status_code=201)
def add_domain_member(domain_id: str, payload: DomainMemberCreate, db: Session = Depends(get_db)) -> dict:
    workspace = get_workspace(db)
    domain = db.get(FailureDomain, domain_id)
    if domain is None or domain.workspace_id != workspace.id:
        raise NotFound("Failure domain not found.")
    component = db.get(Component, payload.component_id)
    if component is None or component.workspace_id != workspace.id:
        raise NotFound("Component not found.")
    if component.environment_id != domain.environment_id:
        raise Conflict("The component and the failure domain belong to different environments.")
    existing = db.scalar(
        select(FailureDomainMember).where(
            FailureDomainMember.domain_id == domain.id,
            FailureDomainMember.component_id == component.id,
        )
    )
    if existing is not None:
        raise Conflict("The component is already a member of this domain.")
    member = FailureDomainMember(
        domain_id=domain.id, component_id=component.id, role=payload.role
    )
    db.add(member)
    audit(db, workspace.id, "failure_domain.member_added", "failure_domain", domain.id, {"component_id": component.id})
    db.commit()
    return {"domain_id": domain.id, "component_id": component.id, "role": member.role}


class DomainSimulate(BaseModel):
    name: str | None = Field(default=None, max_length=160)
    persist: bool = True


@router.post("/failure-domains/{domain_id}/simulate", status_code=201)
def simulate_domain(domain_id: str, payload: DomainSimulate | None = None, db: Session = Depends(get_db)) -> dict:
    """Fail every member of a domain at t0, then propagate deterministically."""
    workspace = get_workspace(db)
    domain = db.get(FailureDomain, domain_id)
    if domain is None or domain.workspace_id != workspace.id:
        raise NotFound("Failure domain not found.")
    members = db.scalars(
        select(FailureDomainMember).where(FailureDomainMember.domain_id == domain.id)
    ).all()
    if not members:
        raise Conflict("The failure domain has no members.")
    initial_states = [
        {
            "component_id": member.component_id,
            "state": "unavailable",
            "reason": f"Failure domain '{domain.name}' is unavailable.",
        }
        for member in members
    ]
    run = run_simulation(
        db,
        workspace.id,
        domain.environment_id,
        initial_states,
        name=(payload.name if payload and payload.name else f"Domain failure: {domain.name}"),
        description=f"All members of failure domain '{domain.name}' fail together.",
        persist=payload.persist if payload else True,
    )
    if isinstance(run, dict):
        return {"domain": domain.name, "members": len(members), "result": run}
    return {"domain": domain.name, "members": len(members), "run": run_dict(run)}


@router.delete("/failure-domains/{domain_id}/members/{component_id}", status_code=204)
def remove_domain_member(domain_id: str, component_id: str, db: Session = Depends(get_db)):
    from fastapi import Response

    workspace = get_workspace(db)
    domain = db.get(FailureDomain, domain_id)
    if domain is None or domain.workspace_id != workspace.id:
        raise NotFound("Failure domain not found.")
    member = db.scalar(
        select(FailureDomainMember).where(
            FailureDomainMember.domain_id == domain.id,
            FailureDomainMember.component_id == component_id,
        )
    )
    if member is None:
        raise NotFound("Domain member not found.")
    db.delete(member)
    db.commit()
    return Response(status_code=204)


# --------------------------------------------------------------------------
# Business services and impact (Phase 3)
# --------------------------------------------------------------------------


class ServiceCreate(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    owner: str = Field(default="", max_length=120)
    tier: str = Field(default="tier-2", max_length=24)
    description: str = Field(default="", max_length=4000)
    revenue_per_hour_low: float | None = Field(default=None, ge=0)
    revenue_per_hour_high: float | None = Field(default=None, ge=0)
    users_affected_low: int | None = Field(default=None, ge=0)
    users_affected_high: int | None = Field(default=None, ge=0)
    regulatory_impact: Literal["none", "low", "moderate", "high"] = "none"
    contractual_impact: Literal["none", "low", "moderate", "high"] = "none"
    reputation_impact: Literal["none", "low", "moderate", "high"] = "none"
    rto_minutes: int | None = Field(default=None, ge=0)
    rpo_minutes: int | None = Field(default=None, ge=0)
    recovery_tier: str = Field(default="", max_length=24)


class ServiceUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    owner: str | None = Field(default=None, max_length=120)
    tier: str | None = Field(default=None, max_length=24)
    description: str | None = Field(default=None, max_length=4000)
    revenue_per_hour_low: float | None = Field(default=None, ge=0)
    revenue_per_hour_high: float | None = Field(default=None, ge=0)
    users_affected_low: int | None = Field(default=None, ge=0)
    users_affected_high: int | None = Field(default=None, ge=0)
    regulatory_impact: Literal["none", "low", "moderate", "high"] | None = None
    contractual_impact: Literal["none", "low", "moderate", "high"] | None = None
    reputation_impact: Literal["none", "low", "moderate", "high"] | None = None
    rto_minutes: int | None = Field(default=None, ge=0)
    rpo_minutes: int | None = Field(default=None, ge=0)
    recovery_tier: str | None = Field(default=None, max_length=24)


def _service_out(service: BusinessService) -> dict:
    return {
        "id": service.id,
        "workspace_id": service.workspace_id,
        "name": service.name,
        "owner": service.owner,
        "tier": service.tier,
        "description": service.description,
        "revenue_per_hour_low": service.revenue_per_hour_low,
        "revenue_per_hour_high": service.revenue_per_hour_high,
        "users_affected_low": service.users_affected_low,
        "users_affected_high": service.users_affected_high,
        "regulatory_impact": service.regulatory_impact,
        "contractual_impact": service.contractual_impact,
        "reputation_impact": service.reputation_impact,
        "rto_minutes": service.rto_minutes,
        "rpo_minutes": service.rpo_minutes,
        "recovery_tier": service.recovery_tier,
        "created_at": iso(service.created_at),
    }


@router.post("/business-services", status_code=201)
def create_service(payload: ServiceCreate, db: Session = Depends(get_db)) -> dict:
    workspace = get_workspace(db)
    if payload.revenue_per_hour_low is not None and payload.revenue_per_hour_high is not None:
        if payload.revenue_per_hour_low > payload.revenue_per_hour_high:
            raise Conflict("Low revenue bound must not exceed the high bound.")
    service = BusinessService(workspace_id=workspace.id, **payload.model_dump())
    db.add(service)
    audit(db, workspace.id, "business_service.created", "business_service", service.id, {"name": service.name})
    db.commit()
    db.refresh(service)
    return _service_out(service)


@router.get("/business-services")
def list_services(db: Session = Depends(get_db)) -> dict:
    workspace = get_workspace(db)
    rows = db.scalars(
        select(BusinessService)
        .where(BusinessService.workspace_id == workspace.id)
        .order_by(BusinessService.name)
    ).all()
    return {"items": [_service_out(row) for row in rows], "total": len(rows)}


@router.patch("/business-services/{service_id}")
def update_service(service_id: str, payload: ServiceUpdate, db: Session = Depends(get_db)) -> dict:
    workspace = get_workspace(db)
    service = db.get(BusinessService, service_id)
    if service is None or service.workspace_id != workspace.id:
        raise NotFound("Business service not found.")
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(service, key, value)
    audit(db, workspace.id, "business_service.updated", "business_service", service.id, {})
    db.commit()
    db.refresh(service)
    return _service_out(service)


class RecoveryUpdate(BaseModel):
    mttr_minutes: int | None = Field(default=None, ge=0, le=100000)
    rpo_minutes: int | None = Field(default=None, ge=0, le=100000)


@router.post("/components/{component_id}/recovery")
def set_recovery(component_id: str, payload: RecoveryUpdate, db: Session = Depends(get_db)) -> dict:
    """Declare recovery attributes used by the model-implied temporal analysis."""
    workspace = get_workspace(db)
    component = db.get(Component, component_id)
    if component is None or component.workspace_id != workspace.id:
        raise NotFound("Component not found.")
    metadata = dict(component.metadata_json or {})
    if payload.mttr_minutes is not None:
        metadata["mttr_minutes"] = payload.mttr_minutes
    if payload.rpo_minutes is not None:
        metadata["rpo_minutes"] = payload.rpo_minutes
    component.metadata_json = metadata
    audit(db, workspace.id, "component.recovery_updated", "component", component.id, payload.model_dump(exclude_none=True))
    db.commit()
    return {"component_id": component.id, "recovery": metadata}


class AssignService(BaseModel):
    business_service_id: str | None = None


@router.post("/components/{component_id}/business-service")
def assign_service(component_id: str, payload: AssignService, db: Session = Depends(get_db)) -> dict:
    workspace = get_workspace(db)
    component = db.get(Component, component_id)
    if component is None or component.workspace_id != workspace.id:
        raise NotFound("Component not found.")
    service = None
    if payload.business_service_id:
        service = db.get(BusinessService, payload.business_service_id)
        if service is None or service.workspace_id != workspace.id:
            raise NotFound("Business service not found.")
    component.business_service_id = service.id if service else None
    audit(db, workspace.id, "component.service_assigned", "component", component.id, {"service_id": component.business_service_id})
    db.commit()
    return {"component_id": component.id, "business_service_id": component.business_service_id}


@router.get("/impact/{simulation_id}")
def simulation_impact(simulation_id: str, db: Session = Depends(get_db)) -> dict:
    workspace = get_workspace(db)
    run = db.get(SimulationRun, simulation_id)
    if run is None or run.workspace_id != workspace.id:
        raise NotFound("Simulation not found.")
    return impact_report(db, workspace.id, run)


# --------------------------------------------------------------------------
# Change plans (Phase 2)
# --------------------------------------------------------------------------


class ChangePlanCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=4000)
    baseline_snapshot_id: str | None = None
    baseline_run_id: str | None = None
    overlay: dict | None = None
    changes: list[dict] = Field(default_factory=list)
    scenario_ids: list[str] = Field(default_factory=list)
    scenarios: list[dict] = Field(default_factory=list)


class ChangePlanUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=4000)
    overlay: dict | None = None


class PlanEvaluate(BaseModel):
    name: str | None = None
    scenarios: list[dict] = Field(default_factory=list)
    scenario_ids: list[str] = Field(default_factory=list)


def _plan_out(plan: CounterfactualPlan) -> dict:
    return {
        "id": plan.id,
        "workspace_id": plan.workspace_id,
        "environment_id": plan.environment_id,
        "baseline_run_id": plan.baseline_run_id,
        "name": plan.name,
        "description": plan.description,
        "status": plan.status,
        "overlay": {"version": 1, "operations": plan.changes or []},
        "comparison": plan.comparison or {},
        "baseline_graph_version": (plan.baseline_result or {}).get("graph_version"),
        "candidate_graph_version": plan.graph_version,
        "accepted_at": iso(plan.accepted_at),
        "created_at": iso(plan.created_at),
    }


def _baseline_snapshot(db: Session, workspace_id: str, payload: ChangePlanCreate) -> GraphSnapshot:
    if payload.baseline_snapshot_id:
        snapshot = db.get(GraphSnapshot, payload.baseline_snapshot_id)
        if snapshot is None or snapshot.workspace_id != workspace_id:
            raise NotFound("Baseline snapshot not found.")
        return snapshot
    if payload.baseline_run_id:
        run = db.get(SimulationRun, payload.baseline_run_id)
        if run is None or run.workspace_id != workspace_id:
            raise NotFound("Baseline simulation not found.")
        return GraphSnapshot(
            id=f"run-{run.id}",
            workspace_id=workspace_id,
            environment_id=run.environment_id or "",
            version_hash=run.graph_version,
            canonical_json=run.graph_snapshot or {},
            component_count=len((run.graph_snapshot or {}).get("nodes", [])),
            dependency_count=len((run.graph_snapshot or {}).get("dependencies", [])),
            validation_errors=[],
            validation_warnings=[],
        )
    latest = db.scalar(
        select(GraphSnapshot)
        .where(GraphSnapshot.workspace_id == workspace_id)
        .order_by(GraphSnapshot.created_at.desc())
        .limit(1)
    )
    if latest is None:
        raise NotFound("No baseline snapshot exists. Save a model version first.")
    return latest


def _plan_scenarios(db: Session, workspace_id: str, payload: ChangePlanCreate, snapshot: GraphSnapshot) -> list[dict]:
    scenarios: list[dict] = []
    if payload.scenarios:
        scenarios.extend(
            {
                "name": item.get("name", f"Scenario {index + 1}"),
                "initial_states": item.get("initial_states", []),
            }
            for index, item in enumerate(payload.scenarios)
        )
    for scenario_id in payload.scenario_ids:
        row = db.get(Scenario, scenario_id)
        if row is None or row.workspace_id != workspace_id:
            raise NotFound(f"Scenario {scenario_id} not found.")
        scenarios.append(
            {"name": row.name, "initial_states": row.initial_states or []}
        )
    if not scenarios and snapshot.environment_id:
        scenarios = generated_scenarios(db, workspace_id, snapshot.environment_id)[:5]
    scenarios = [s for s in scenarios if s["initial_states"]]
    if not scenarios:
        raise Conflict("No scenarios are available. Add a scenario or a generated suite first.")
    return scenarios


@router.post("/change-plans", status_code=201)
def create_change_plan(payload: ChangePlanCreate, db: Session = Depends(get_db)) -> dict:
    workspace = get_workspace(db)
    snapshot = _baseline_snapshot(db, workspace.id, payload)
    overlay = payload.overlay or {"version": 1, "operations": payload.changes}
    base_graph = graph_from_snapshot(snapshot.canonical_json)
    try:
        candidate, _warnings = apply_overlay(base_graph, overlay)
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail={"message": "The overlay is invalid.", "errors": [{"code": "invalid_overlay", "message": str(exc)}]},
        )
    scenarios = _plan_scenarios(db, workspace.id, payload, snapshot)
    plan = CounterfactualPlan(
        workspace_id=workspace.id,
        environment_id=snapshot.environment_id,
        baseline_run_id=payload.baseline_run_id,
        name=payload.name,
        description=payload.description,
        changes=overlay.get("operations", []),
        baseline_result={
            "graph_version": base_graph.version,
            "snapshot_id": snapshot.id,
            "scenarios": scenarios,
        },
        proposed_result={"graph_version": candidate.version},
        comparison={},
        graph_version=candidate.version,
        status="draft",
    )
    db.add(plan)
    audit(db, workspace.id, "change_plan.created", "change_plan", plan.id, {"name": plan.name})
    db.commit()
    db.refresh(plan)
    return _plan_out(plan)


def _own_plan(db: Session, workspace_id: str, plan_id: str) -> CounterfactualPlan:
    plan = db.get(CounterfactualPlan, plan_id)
    if plan is None or plan.workspace_id != workspace_id:
        raise NotFound("Change plan not found.")
    return plan


@router.get("/change-plans")
def list_change_plans(db: Session = Depends(get_db)) -> dict:
    workspace = get_workspace(db)
    rows = db.scalars(
        select(CounterfactualPlan)
        .where(CounterfactualPlan.workspace_id == workspace.id)
        .order_by(CounterfactualPlan.created_at.desc())
    ).all()
    return {"items": [_plan_out(row) for row in rows], "total": len(rows)}


@router.get("/change-plans/{plan_id}")
def get_change_plan(plan_id: str, db: Session = Depends(get_db)) -> dict:
    workspace = get_workspace(db)
    return _plan_out(_own_plan(db, workspace.id, plan_id))


@router.patch("/change-plans/{plan_id}")
def update_change_plan(plan_id: str, payload: ChangePlanUpdate, db: Session = Depends(get_db)) -> dict:
    workspace = get_workspace(db)
    plan = _own_plan(db, workspace.id, plan_id)
    if payload.name is not None:
        plan.name = payload.name
    if payload.description is not None:
        plan.description = payload.description
    if payload.overlay is not None:
        snapshot = db.get(GraphSnapshot, plan.baseline_result.get("snapshot_id"))
        if snapshot is None:
            raise NotFound("The baseline snapshot for this plan is missing.")
        base_graph = graph_from_snapshot(snapshot.canonical_json)
        try:
            candidate, _ = apply_overlay(base_graph, payload.overlay)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail={"message": str(exc)})
        plan.changes = payload.overlay.get("operations", [])
        plan.graph_version = candidate.version
        plan.status = "draft"
    audit(db, workspace.id, "change_plan.updated", "change_plan", plan.id, {})
    db.commit()
    db.refresh(plan)
    return _plan_out(plan)


@router.post("/change-plans/{plan_id}/validate")
def validate_change_plan(plan_id: str, db: Session = Depends(get_db)) -> dict:
    workspace = get_workspace(db)
    plan = _own_plan(db, workspace.id, plan_id)
    snapshot = db.get(GraphSnapshot, (plan.baseline_result or {}).get("snapshot_id"))
    if snapshot is None:
        raise NotFound("The baseline snapshot for this plan is missing.")
    base_graph = graph_from_snapshot(snapshot.canonical_json)
    try:
        candidate, warnings = apply_overlay(
            base_graph, {"version": 1, "operations": plan.changes or []}
        )
    except ValueError as exc:
        return {"valid": False, "errors": [{"code": "invalid_overlay", "message": str(exc)}], "warnings": []}
    errors, graph_warnings = validate_graph(candidate)
    return {
        "valid": not errors,
        "errors": errors,
        "warnings": warnings + graph_warnings,
        "candidate_graph_version": candidate.version,
        "baseline_graph_version": base_graph.version,
    }


@router.post("/change-plans/{plan_id}/evaluate")
def evaluate_plan(plan_id: str, payload: PlanEvaluate | None = None, db: Session = Depends(get_db)) -> dict:
    workspace = get_workspace(db)
    plan = _own_plan(db, workspace.id, plan_id)
    snapshot = db.get(GraphSnapshot, (plan.baseline_result or {}).get("snapshot_id"))
    if snapshot is None:
        if plan.baseline_run_id:
            run = db.get(SimulationRun, plan.baseline_run_id)
            if run is None or run.workspace_id != workspace.id:
                raise NotFound("Baseline simulation not found.")
            snapshot = GraphSnapshot(
                id=f"run-{run.id}",
                workspace_id=workspace.id,
                environment_id=run.environment_id or "",
                version_hash=run.graph_version,
                canonical_json=run.graph_snapshot or {},
                component_count=0,
                dependency_count=0,
                validation_errors=[],
                validation_warnings=[],
            )
        else:
            raise NotFound("The baseline snapshot for this plan is missing.")
    stored = (plan.baseline_result or {}).get("scenarios") or []
    if payload and (payload.scenarios or payload.scenario_ids):
        scenarios = _plan_scenarios(db, workspace.id, payload, snapshot)
    elif stored:
        scenarios = stored
    else:
        scenarios = _plan_scenarios(db, workspace.id, PlanEvaluate(), snapshot)
    try:
        comparison = evaluate_change_plan(
            db,
            workspace.id,
            baseline_snapshot=snapshot,
            overlay={"version": 1, "operations": plan.changes or []},
            scenarios=scenarios,
            name=plan.name,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail={"message": str(exc)})
    plan.comparison = comparison
    plan.status = "evaluated"
    audit(db, workspace.id, "change_plan.evaluated", "change_plan", plan.id, {"comparison_hash": comparison["comparison_hash"]})
    db.commit()
    return {"plan_id": plan.id, "status": plan.status, "comparison": comparison}


@router.get("/change-plans/{plan_id}/comparison")
def plan_comparison(plan_id: str, db: Session = Depends(get_db)) -> dict:
    workspace = get_workspace(db)
    plan = _own_plan(db, workspace.id, plan_id)
    return {"plan_id": plan.id, "status": plan.status, "comparison": plan.comparison or {}}


@router.post("/change-plans/{plan_id}/accept")
def accept_plan(plan_id: str, db: Session = Depends(get_db)) -> dict:
    workspace = get_workspace(db)
    plan = _own_plan(db, workspace.id, plan_id)
    if not plan.comparison:
        raise Conflict("Evaluate the plan before accepting it.")
    plan.status = "accepted"
    plan.accepted_at = utcnow()
    audit(db, workspace.id, "change_plan.accepted", "change_plan", plan.id, {})
    db.commit()
    return {
        "plan_id": plan.id,
        "status": plan.status,
        "note": "Accepted as a decision record only. The live model was not changed.",
    }


@router.post("/change-plans/{plan_id}/archive")
def archive_plan(plan_id: str, db: Session = Depends(get_db)) -> dict:
    workspace = get_workspace(db)
    plan = _own_plan(db, workspace.id, plan_id)
    plan.status = "archived"
    db.commit()
    return {"plan_id": plan.id, "status": plan.status}


@router.post("/change-plans/{plan_id}/verdict")
def plan_verdict(plan_id: str, max_regressions: int = 0, db: Session = Depends(get_db)) -> dict:
    workspace = get_workspace(db)
    plan = _own_plan(db, workspace.id, plan_id)
    return change_verdict(plan.comparison or {}, max_regressions=max_regressions)


# --------------------------------------------------------------------------
# Recommendations and portfolio (Phase 4)
# --------------------------------------------------------------------------


@router.get("/recommendations/{simulation_id}")
def simulation_recommendations(
    simulation_id: str, budget: int = 3, db: Session = Depends(get_db)
) -> dict:
    workspace = get_workspace(db)
    run = db.get(SimulationRun, simulation_id)
    if run is None or run.workspace_id != workspace.id:
        raise NotFound("Simulation not found.")
    result = recommendations(db, workspace.id, run)
    return {**result, "portfolio": build_portfolio(result["items"], budget)}


# --------------------------------------------------------------------------
# Scenario suites (Phase 5)
# --------------------------------------------------------------------------


class SuiteCreate(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    description: str = Field(default="", max_length=4000)
    environment_id: str
    scenario_ids: list[str] = Field(default_factory=list)
    generate: bool = False


@router.post("/scenario-suites", status_code=201)
def create_suite(payload: SuiteCreate, db: Session = Depends(get_db)) -> dict:
    workspace = get_workspace(db)
    environment = get_environment(db, workspace.id, payload.environment_id)
    suite = ScenarioSuite(
        workspace_id=workspace.id,
        environment_id=environment.id,
        name=payload.name,
        description=payload.description,
        is_generated=payload.generate,
    )
    db.add(suite)
    db.flush()
    items: list[ScenarioSuiteItem] = []
    if payload.generate:
        for spec in generated_scenarios(db, workspace.id, environment.id)[:20]:
            scenario = Scenario(
                workspace_id=workspace.id,
                environment_id=environment.id,
                name=spec["name"],
                description="Generated from the current graph.",
                initial_states=spec["initial_states"],
                is_demo=False,
            )
            db.add(scenario)
            db.flush()
            item = ScenarioSuiteItem(suite_id=suite.id, scenario_id=scenario.id)
            db.add(item)
            items.append(item)
    for scenario_id in payload.scenario_ids:
        scenario = db.get(Scenario, scenario_id)
        if scenario is None or scenario.workspace_id != workspace.id:
            raise NotFound(f"Scenario {scenario_id} not found.")
        item = ScenarioSuiteItem(suite_id=suite.id, scenario_id=scenario.id)
        db.add(item)
        items.append(item)
    audit(db, workspace.id, "scenario_suite.created", "scenario_suite", suite.id, {"items": len(items)})
    db.commit()
    return suite_dict(suite, items)


@router.get("/scenario-suites")
def list_suites(db: Session = Depends(get_db)) -> dict:
    workspace = get_workspace(db)
    suites = db.scalars(
        select(ScenarioSuite)
        .where(ScenarioSuite.workspace_id == workspace.id)
        .order_by(ScenarioSuite.created_at.desc())
    ).all()
    items = db.scalars(
        select(ScenarioSuiteItem).where(ScenarioSuiteItem.suite_id.in_([s.id for s in suites]))
    ).all()
    by_suite: dict[str, list[ScenarioSuiteItem]] = {}
    for item in items:
        by_suite.setdefault(item.suite_id, []).append(item)
    return {"items": [suite_dict(suite, by_suite.get(suite.id, [])) for suite in suites]}


@router.post("/scenario-suites/{suite_id}/run")
def run_suite(suite_id: str, db: Session = Depends(get_db)) -> dict:
    workspace = get_workspace(db)
    suite = db.get(ScenarioSuite, suite_id)
    if suite is None or suite.workspace_id != workspace.id:
        raise NotFound("Scenario suite not found.")
    items = db.scalars(
        select(ScenarioSuiteItem).where(ScenarioSuiteItem.suite_id == suite.id)
    ).all()
    results = []
    for item in items:
        scenario = db.get(Scenario, item.scenario_id)
        if scenario is None:
            continue
        launched = db.scalar(
            select(SimulationRun)
            .where(SimulationRun.scenario_id == scenario.id)
            .order_by(SimulationRun.created_at.desc())
            .limit(1)
        )
        results.append(
            {
                "scenario_id": scenario.id,
                "name": scenario.name,
                "last_run": {
                    "id": launched.id,
                    "impact": launched.impact_classification,
                    "affected_operations": launched.affected_operations,
                    "result_hash": launched.result_hash,
                }
                if launched
                else None,
            }
        )
    return {
        "suite_id": suite.id,
        "name": suite.name,
        "scenarios": results,
        "missing_runs": [row["name"] for row in results if row["last_run"] is None],
        "note": "Run each scenario through its normal endpoint to refresh the result.",
    }


# --------------------------------------------------------------------------
# Evidence packets (Phase 5)
# --------------------------------------------------------------------------


@router.get("/reports/{report_id}/evidence")
def report_evidence(report_id: str, db: Session = Depends(get_db)) -> dict:
    workspace = get_workspace(db)
    report = db.get(Report, report_id)
    if report is None or report.workspace_id != workspace.id:
        raise NotFound("Report not found.")
    return evidence_packet(db, workspace.id, report)


# --------------------------------------------------------------------------
# Background jobs (Phase 6)
# --------------------------------------------------------------------------


class JobCreate(BaseModel):
    kind: Literal["resilience", "blast_radius", "scenario_suite", "portfolio", "monte_carlo"]
    environment_id: str | None = None
    simulation_id: str | None = None
    budget: int = 3
    scenarios: list[dict] = Field(default_factory=list)
    priors: dict[str, float] = Field(default_factory=dict)
    runs: int = Field(default=200, ge=1, le=2000)
    seed: int = 0


@router.post("/jobs", status_code=202)
def create_job(payload: JobCreate, db: Session = Depends(get_db)) -> dict:
    workspace = get_workspace(db)
    if payload.environment_id:
        get_environment(db, workspace.id, payload.environment_id)
    job = enqueue_job(db, workspace.id, payload.kind, payload.model_dump())
    return job_dict(job)


@router.get("/jobs")
def list_jobs(db: Session = Depends(get_db)) -> dict:
    workspace = get_workspace(db)
    rows = db.scalars(
        select(AnalysisJob)
        .where(AnalysisJob.workspace_id == workspace.id)
        .order_by(AnalysisJob.created_at.desc())
        .limit(50)
    ).all()
    return {"items": [job_dict(row) for row in rows]}


@router.get("/jobs/{job_id}")
def get_job(job_id: str, db: Session = Depends(get_db)) -> dict:
    workspace = get_workspace(db)
    job = db.get(AnalysisJob, job_id)
    if job is None or job.workspace_id != workspace.id:
        raise NotFound("Job not found.")
    return job_dict(job)


# --------------------------------------------------------------------------
# Tenancy and local identities (Phase 7)
# --------------------------------------------------------------------------


class WorkspaceCreate(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    slug: str = Field(min_length=1, max_length=80)
    description: str = Field(default="", max_length=2000)


@router.get("/workspaces")
def list_workspaces(db: Session = Depends(get_db)) -> dict:
    actor = current_actor()
    if actor.get("user_id"):
        rows = db.scalars(
            select(Workspace)
            .join(Membership, Membership.workspace_id == Workspace.id)
            .where(Membership.user_id == actor["user_id"])
            .order_by(Workspace.created_at)
        ).all()
    else:
        rows = db.scalars(select(Workspace).order_by(Workspace.created_at)).all()
    return {
        "items": [
            {
                "id": row.id,
                "name": row.name,
                "slug": row.slug,
                "description": row.description,
                "is_demo": row.is_demo,
            }
            for row in rows
        ]
    }


@router.post("/workspaces", status_code=201)
def create_workspace(payload: WorkspaceCreate, db: Session = Depends(get_db)) -> dict:
    existing = db.scalar(select(Workspace).where(Workspace.slug == payload.slug))
    if existing is not None:
        raise Conflict("A workspace with this slug already exists.")
    workspace = Workspace(name=payload.name, slug=payload.slug, description=payload.description)
    db.add(workspace)
    db.flush()
    environment = Environment(
        workspace_id=workspace.id,
        name="Production",
        slug="production",
        kind="production",
        description="Created with the workspace.",
    )
    db.add(environment)
    actor = current_actor()
    if actor.get("user_id"):
        db.add(Membership(user_id=actor["user_id"], workspace_id=workspace.id, role="owner"))
    audit(db, workspace.id, "workspace.created", "workspace", workspace.id, {"name": workspace.name})
    db.commit()
    return {"id": workspace.id, "name": workspace.name, "slug": workspace.slug, "environment_id": environment.id}


class UserCreate(BaseModel):
    email: str = Field(min_length=3, max_length=200)
    name: str = Field(default="", max_length=120)
    workspace_id: str
    role: Literal["owner", "editor", "viewer", "auditor"] = "viewer"


@router.post("/users", status_code=201)
def create_user(payload: UserCreate, db: Session = Depends(get_db)) -> dict:
    actor = current_actor()
    if actor.get("role") not in (None, "owner"):
        raise HTTPException(status_code=403, detail={"code": "forbidden", "message": "Only an owner can create users."})
    workspace = db.get(Workspace, payload.workspace_id)
    if workspace is None:
        raise NotFound("Workspace not found.")
    if db.scalar(select(User).where(User.email == payload.email.lower())) is not None:
        raise Conflict("A user with this email already exists.")
    token = new_token()
    user = User(
        email=payload.email.lower(),
        name=payload.name,
        token_hash=hash_token(token),
        token_expires_at=datetime.now(timezone.utc) + timedelta(days=30),
    )
    db.add(user)
    db.flush()
    db.add(Membership(user_id=user.id, workspace_id=workspace.id, role=payload.role))
    audit(db, workspace.id, "user.created", "user", user.id, {"email": user.email, "role": payload.role})
    db.commit()
    return {
        "id": user.id,
        "email": user.email,
        "role": payload.role,
        "workspace_id": workspace.id,
        "token": token,
        "note": "Store this token now. It is shown once and expires in 30 days.",
    }


@router.get("/workspaces/{workspace_id}/members")
def list_members(workspace_id: str, db: Session = Depends(get_db)) -> dict:
    workspace = db.get(Workspace, workspace_id)
    if workspace is None:
        raise NotFound("Workspace not found.")
    rows = db.scalars(select(Membership).where(Membership.workspace_id == workspace.id)).all()
    items = []
    for row in rows:
        user = db.get(User, row.user_id)
        items.append(
            {
                "user_id": row.user_id,
                "email": user.email if user else None,
                "name": user.name if user else None,
                "role": row.role,
            }
        )
    return {"items": items}


class MemberCreate(BaseModel):
    user_id: str
    role: Literal["owner", "editor", "viewer", "auditor"] = "viewer"


@router.post("/workspaces/{workspace_id}/members", status_code=201)
def add_member(workspace_id: str, payload: MemberCreate, db: Session = Depends(get_db)) -> dict:
    workspace = db.get(Workspace, workspace_id)
    if workspace is None:
        raise NotFound("Workspace not found.")
    user = db.get(User, payload.user_id)
    if user is None:
        raise NotFound("User not found.")
    existing = db.scalar(
        select(Membership).where(
            Membership.user_id == user.id, Membership.workspace_id == workspace.id
        )
    )
    if existing is not None:
        raise Conflict("The user is already a member of this workspace.")
    db.add(Membership(user_id=user.id, workspace_id=workspace.id, role=payload.role))
    audit(db, workspace.id, "membership.created", "membership", user.id, {"role": payload.role})
    db.commit()
    return {"workspace_id": workspace.id, "user_id": user.id, "role": payload.role}


@router.delete("/auth/session", status_code=204)
def revoke_session(db: Session = Depends(get_db)):
    from fastapi import Response

    actor = current_actor()
    if not actor.get("user_id"):
        raise NotFound("No authenticated session.")
    user = db.get(User, actor["user_id"])
    if user is not None:
        user.token_hash = ""
        user.token_expires_at = None
        db.commit()
    return Response(status_code=204)


# --------------------------------------------------------------------------
# Probabilistic stress test (Phase 8)
# --------------------------------------------------------------------------


class StressRequest(BaseModel):
    environment_id: str
    priors: dict[str, float]
    runs: int = Field(default=200, ge=1, le=2000)
    seed: int = 0


@router.post("/stress-test")
def stress_test(payload: StressRequest, db: Session = Depends(get_db)) -> dict:
    from ..engine.extended import monte_carlo

    workspace = get_workspace(db)
    environment = get_environment(db, workspace.id, payload.environment_id)
    from ..services import load_graph

    if not payload.priors:
        raise HTTPException(
            status_code=422,
            detail={"code": "priors_required", "message": "Declare a probability for at least one component."},
        )
    return monte_carlo(
        load_graph(db, workspace.id, environment.id),
        payload.priors,
        runs=payload.runs,
        seed=payload.seed,
    )
