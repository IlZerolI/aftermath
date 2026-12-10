"""Relational model for AFTERMATH.

Database-level constraints mirror the validation performed in the service layer:
foreign keys with explicit delete behaviour, unique names per environment,
unique dependency triples and no self-dependencies.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def uuid4_str() -> str:
    return str(uuid.uuid4())


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


COMPONENT_TYPES = [
    "application",
    "api_service",
    "database",
    "auth_provider",
    "network",
    "dns",
    "storage",
    "cloud",
    "external_provider",
    "message_queue",
    "monitoring",
    "business_operation",
    "custom",
]

COMPONENT_STATUSES = ["healthy", "degraded", "unavailable", "maintenance", "unknown"]
CRITICALITIES = ["low", "medium", "high", "critical"]
ENVIRONMENT_KINDS = ["development", "staging", "production"]
DEPENDENCY_POLICIES = ["ALL_REQUIRED", "ANY_REQUIRED", "OPTIONAL", "CUSTOM_THRESHOLD"]


class Workspace(Base):
    __tablename__ = "workspaces"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid4_str)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    slug: Mapped[str] = mapped_column(String(80), nullable=False, unique=True)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    environments: Mapped[list["Environment"]] = relationship(
        back_populates="workspace", cascade="all, delete-orphan"
    )


class Environment(Base):
    __tablename__ = "environments"
    __table_args__ = (
        UniqueConstraint("workspace_id", "slug", name="uq_environment_workspace_slug"),
        CheckConstraint(
            "kind IN ('development','staging','production')", name="ck_environment_kind"
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid4_str)
    workspace_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    slug: Mapped[str] = mapped_column(String(80), nullable=False)
    kind: Mapped[str] = mapped_column(String(24), default="production", nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    workspace: Mapped[Workspace] = relationship(back_populates="environments")
    components: Mapped[list["Component"]] = relationship(
        back_populates="environment", cascade="all, delete-orphan"
    )


class Component(Base):
    __tablename__ = "components"
    __table_args__ = (
        UniqueConstraint("environment_id", "name", name="uq_component_environment_name"),
        CheckConstraint(
            "type IN ('application','api_service','database','auth_provider','network','dns',"
            "'storage','cloud','external_provider','message_queue','monitoring',"
            "'business_operation','custom')",
            name="ck_component_type",
        ),
        CheckConstraint(
            "status IN ('healthy','degraded','unavailable','maintenance','unknown')",
            name="ck_component_status",
        ),
        CheckConstraint(
            "criticality IN ('low','medium','high','critical')", name="ck_component_criticality"
        ),
        CheckConstraint("length(name) > 0", name="ck_component_name_nonempty"),
        Index("ix_component_workspace_type", "workspace_id", "type"),
        Index("ix_component_workspace_criticality", "workspace_id", "criticality"),
        Index("ix_component_environment_status", "environment_id", "status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid4_str)
    workspace_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    environment_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("environments.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(24), default="healthy", nullable=False)
    criticality: Mapped[str] = mapped_column(String(16), default="medium", nullable=False)
    owner: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    tags: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    cost_per_month: Mapped[float] = mapped_column(default=0.0, nullable=False)
    on_call_team: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    escalation: Mapped[str] = mapped_column(String(240), default="", nullable=False)
    business_impact: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    slo_target: Mapped[float] = mapped_column(default=99.9, nullable=False)
    metadata_json: Mapped[dict] = mapped_column("metadata", JSON, default=dict, nullable=False)
    provenance_source: Mapped[str] = mapped_column(
        String(16), default="manual", nullable=False, index=True
    )
    confidence: Mapped[str] = mapped_column(String(16), default="reported", nullable=False)
    external_id: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    last_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    business_service_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("business_services.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    environment: Mapped[Environment] = relationship(back_populates="components")
    outgoing: Mapped[list["Dependency"]] = relationship(
        back_populates="source",
        foreign_keys="Dependency.source_id",
        cascade="all, delete-orphan",
    )
    incoming: Mapped[list["Dependency"]] = relationship(
        back_populates="target",
        foreign_keys="Dependency.target_id",
        cascade="all, delete-orphan",
    )


class Dependency(Base):
    """A requirement edge.

    ``source_id`` depends on ``target_id``. Failure therefore propagates from the
    target to the source. Dependencies that share ``(source_id, group_key)`` are
    evaluated together as one requirement group according to ``policy``.
    """

    __tablename__ = "dependencies"
    __table_args__ = (
        UniqueConstraint("source_id", "target_id", "group_key", name="uq_dependency_edge_group"),
        CheckConstraint("source_id <> target_id", name="ck_dependency_no_self"),
        CheckConstraint("threshold >= 0", name="ck_dependency_threshold"),
        CheckConstraint(
            "policy IN ('ALL_REQUIRED','ANY_REQUIRED','OPTIONAL','CUSTOM_THRESHOLD')",
            name="ck_dependency_policy",
        ),
        CheckConstraint(
            "importance IN ('low','medium','high','critical')", name="ck_dependency_importance"
        ),
        Index("ix_dependency_workspace_source", "workspace_id", "source_id"),
        Index("ix_dependency_workspace_target", "workspace_id", "target_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid4_str)
    workspace_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    source_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("components.id", ondelete="CASCADE"), nullable=False, index=True
    )
    target_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("components.id", ondelete="CASCADE"), nullable=False, index=True
    )
    group_key: Mapped[str] = mapped_column(String(80), default="default", nullable=False)
    policy: Mapped[str] = mapped_column(String(24), default="ALL_REQUIRED", nullable=False)
    threshold: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    importance: Mapped[str] = mapped_column(String(16), default="medium", nullable=False)
    fallback_exists: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    metadata_json: Mapped[dict] = mapped_column("metadata", JSON, default=dict, nullable=False)
    provenance_source: Mapped[str] = mapped_column(String(16), default="manual", nullable=False)
    confidence: Mapped[str] = mapped_column(String(16), default="reported", nullable=False)
    external_id: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    last_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    source: Mapped[Component] = relationship(back_populates="outgoing", foreign_keys=[source_id])
    target: Mapped[Component] = relationship(back_populates="incoming", foreign_keys=[target_id])


class Scenario(Base):
    __tablename__ = "scenarios"
    __table_args__ = (
        UniqueConstraint("workspace_id", "name", name="uq_scenario_workspace_name"),
        Index("ix_scenario_workspace", "workspace_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid4_str)
    workspace_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    environment_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("environments.id", ondelete="SET NULL"), nullable=True
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    # [{"component_id": ..., "state": "unavailable"|"degraded"|"available"}]
    initial_states: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )


class SimulationRun(Base):
    """Immutable record of a simulation, including the graph it was run against."""

    __tablename__ = "simulation_runs"
    __table_args__ = (
        Index("ix_simulation_workspace_created", "workspace_id", "created_at"),
        Index("ix_simulation_scenario", "scenario_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid4_str)
    workspace_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    scenario_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("scenarios.id", ondelete="SET NULL"), nullable=True
    )
    environment_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("environments.id", ondelete="SET NULL"), nullable=True
    )
    environment_name: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    scenario_description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    initial_states: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    graph_snapshot: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    graph_version: Mapped[str] = mapped_column(String(64), nullable=False)
    engine_version: Mapped[str] = mapped_column(String(24), nullable=False)
    result: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    result_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    impact_classification: Mapped[str] = mapped_column(String(16), nullable=False)
    affected_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    affected_operations: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False, index=True
    )


class Report(Base):
    __tablename__ = "reports"
    __table_args__ = (Index("ix_report_workspace_created", "workspace_id", "created_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid4_str)
    workspace_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    simulation_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("simulation_runs.id", ondelete="SET NULL"), nullable=True
    )
    scenario_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("scenarios.id", ondelete="SET NULL"), nullable=True
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    summary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    content: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False, index=True
    )


class ResilienceFinding(Base):
    __tablename__ = "resilience_findings"
    __table_args__ = (
        Index("ix_finding_workspace_graph", "workspace_id", "graph_version"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid4_str)
    workspace_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    component_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    kind: Mapped[str] = mapped_column(String(48), nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    title: Mapped[str] = mapped_column(String(240), nullable=False)
    detail: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    graph_version: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class AuditRecord(Base):
    __tablename__ = "audit_records"
    __table_args__ = (Index("ix_audit_workspace_created", "workspace_id", "created_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid4_str)
    workspace_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(48), nullable=False)
    entity_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    detail: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    actor_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    actor_type: Mapped[str] = mapped_column(String(16), default="local", nullable=False)
    ip: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    user_agent: Mapped[str] = mapped_column(String(240), default="", nullable=False)
    request_id: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    before_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    after_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class AiProposal(Base):
    """AI-generated graph proposal. Never applied automatically."""

    __tablename__ = "ai_proposals"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid4_str)
    workspace_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    kind: Mapped[str] = mapped_column(String(48), nullable=False)
    prompt: Mapped[str] = mapped_column(Text, default="", nullable=False)
    payload: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="pending", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class ComponentNote(Base):
    """Free-form annotation attached to a component."""
    __tablename__ = "component_notes"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid4_str)
    component_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("components.id", ondelete="CASCADE"), nullable=False, index=True
    )
    author: Mapped[str] = mapped_column(String(120), default="operator", nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class MaintenanceWindow(Base):
    """Scheduled maintenance window for a component."""
    __tablename__ = "maintenance_windows"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid4_str)
    component_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("components.id", ondelete="CASCADE"), nullable=False, index=True
    )
    start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    reason: Mapped[str] = mapped_column(Text, default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class ComponentStatusHistory(Base):
    """Historical status changes for a component."""
    __tablename__ = "component_status_history"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid4_str)
    component_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("components.id", ondelete="CASCADE"), nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    note: Mapped[str] = mapped_column(Text, default="", nullable=False)


class Webhook(Base):
    """Outbound webhook configuration, scoped to a workspace."""
    __tablename__ = "webhooks"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid4_str)
    workspace_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    url: Mapped[str] = mapped_column(String(500), nullable=False)
    event: Mapped[str] = mapped_column(String(80), nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class ImportBatch(Base):
    """One database-import attempt, used as provenance for imported rows."""

    __tablename__ = "import_batches"
    __table_args__ = (Index("ix_import_batch_workspace", "workspace_id", "created_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid4_str)
    workspace_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    environment_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("environments.id", ondelete="SET NULL"), nullable=True
    )
    source_label: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    queries_hash: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="running", nullable=False)
    counts: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    warnings: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class CounterfactualPlan(Base):
    """A hypothetical infrastructure-change proposal evaluated against the
    deterministic engine without touching the persisted graph."""

    __tablename__ = "counterfactual_plans"
    __table_args__ = (
        Index("ix_counterfactual_workspace", "workspace_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid4_str)
    workspace_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    baseline_run_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("simulation_runs.id", ondelete="SET NULL"), nullable=True
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    # Proposed changes applied to a copy of the baseline graph snapshot.
    changes: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    # The baseline simulation result (for comparison).
    baseline_result: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    # The proposed simulation result (evaluated against the hypothetical graph).
    proposed_result: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    # Comparison between baseline and proposed.
    comparison: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    graph_version: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="evaluated", nullable=False)
    environment_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class GraphSnapshot(Base):
    """An immutable, deduplicated model version for one environment."""

    __tablename__ = "graph_snapshots"
    __table_args__ = (
        UniqueConstraint("environment_id", "version_hash", name="uq_snapshot_environment_hash"),
        Index("ix_snapshot_workspace_created", "workspace_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid4_str)
    workspace_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    environment_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("environments.id", ondelete="CASCADE"), nullable=False, index=True
    )
    version_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    canonical_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    reason: Mapped[str] = mapped_column(String(120), default="manual", nullable=False)
    created_by: Mapped[str] = mapped_column(String(120), default="system", nullable=False)
    component_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    dependency_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    validation_errors: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    validation_warnings: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False, index=True
    )


class FailureDomain(Base):
    """A shared-fate boundary such as a provider, region or network segment."""

    __tablename__ = "failure_domains"
    __table_args__ = (
        UniqueConstraint("environment_id", "name", name="uq_domain_environment_name"),
        CheckConstraint(
            "kind IN ('provider','region','network','platform','other')", name="ck_domain_kind"
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid4_str)
    workspace_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    environment_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("environments.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    kind: Mapped[str] = mapped_column(String(24), default="other", nullable=False)
    provider: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    scope: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class FailureDomainMember(Base):
    __tablename__ = "failure_domain_members"
    __table_args__ = (UniqueConstraint("domain_id", "component_id", name="uq_domain_member"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid4_str)
    domain_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("failure_domains.id", ondelete="CASCADE"), nullable=False, index=True
    )
    component_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("components.id", ondelete="CASCADE"), nullable=False, index=True
    )
    role: Mapped[str] = mapped_column(String(40), default="member", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class BusinessService(Base):
    """A business service with impact and recovery attributes.

    Attributes are optional because an unquantified service must never be
    reported as zero impact.
    """

    __tablename__ = "business_services"
    __table_args__ = (
        UniqueConstraint("workspace_id", "name", name="uq_service_workspace_name"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid4_str)
    workspace_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    owner: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    tier: Mapped[str] = mapped_column(String(24), default="tier-2", nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    revenue_per_hour_low: Mapped[float | None] = mapped_column(nullable=True)
    revenue_per_hour_high: Mapped[float | None] = mapped_column(nullable=True)
    users_affected_low: Mapped[int | None] = mapped_column(Integer, nullable=True)
    users_affected_high: Mapped[int | None] = mapped_column(Integer, nullable=True)
    regulatory_impact: Mapped[str] = mapped_column(String(16), default="none", nullable=False)
    contractual_impact: Mapped[str] = mapped_column(String(16), default="none", nullable=False)
    reputation_impact: Mapped[str] = mapped_column(String(16), default="none", nullable=False)
    rto_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    rpo_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    recovery_tier: Mapped[str] = mapped_column(String(24), default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class ScenarioSuite(Base):
    __tablename__ = "scenario_suites"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid4_str)
    workspace_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    environment_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("environments.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    is_generated: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class ScenarioSuiteItem(Base):
    __tablename__ = "scenario_suite_items"
    __table_args__ = (UniqueConstraint("suite_id", "scenario_id", name="uq_suite_scenario"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid4_str)
    suite_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("scenario_suites.id", ondelete="CASCADE"), nullable=False, index=True
    )
    scenario_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("scenarios.id", ondelete="CASCADE"), nullable=False, index=True
    )
    weight: Mapped[float] = mapped_column(default=1.0, nullable=False)
    required: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class AnalysisJob(Base):
    """A background analysis. Result is cached by a deterministic job key."""

    __tablename__ = "analysis_jobs"
    __table_args__ = (
        UniqueConstraint("workspace_id", "job_key", name="uq_job_workspace_key"),
        Index("ix_job_workspace_created", "workspace_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid4_str)
    workspace_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    environment_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    kind: Mapped[str] = mapped_column(String(48), nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="queued", nullable=False)
    progress: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    job_key: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    input_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    result_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    error: Mapped[str] = mapped_column(Text, default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class User(Base):
    """A locally issued API identity. OIDC is not implemented in this build."""

    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid4_str)
    email: Mapped[str] = mapped_column(String(200), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), default="", nullable=False, index=True)
    token_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class Membership(Base):
    __tablename__ = "memberships"
    __table_args__ = (UniqueConstraint("user_id", "workspace_id", name="uq_membership_user_workspace"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid4_str)
    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    workspace_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    role: Mapped[str] = mapped_column(String(16), default="viewer", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
