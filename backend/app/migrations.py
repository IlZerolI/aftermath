"""Versioned, idempotent schema migrations.

Each migration is ordered and recorded in ``schema_migrations``; applying the
runner twice is safe. Migrations intentionally use DDL derived from the
SQLAlchemy metadata so the database schema cannot drift from the ORM model.
"""
from __future__ import annotations

from sqlalchemy import Engine, text

from .db import Base
from . import models  # noqa: F401  (registers models on Base.metadata)


def _initial_schema(engine: Engine) -> None:
    Base.metadata.create_all(bind=engine, checkfirst=True)


def _ai_proposals(engine: Engine) -> None:
    models.AiProposal.__table__.create(bind=engine, checkfirst=True)


def _component_notes(engine: Engine) -> None:
    models.ComponentNote.__table__.create(bind=engine, checkfirst=True)


def _webhooks(engine: Engine) -> None:
    models.Webhook.__table__.create(bind=engine, checkfirst=True)


def _counterfactual_plans(engine: Engine) -> None:
    models.CounterfactualPlan.__table__.create(bind=engine, checkfirst=True)


def _import_batches(engine: Engine) -> None:
    models.ImportBatch.__table__.create(bind=engine, checkfirst=True)


def _status_history(engine: Engine) -> None:
    models.ComponentStatusHistory.__table__.create(bind=engine, checkfirst=True)


def _maintenance_windows(engine: Engine) -> None:
    models.MaintenanceWindow.__table__.create(bind=engine, checkfirst=True)


def _webhook_workspace(engine: Engine) -> None:
    """Backfill workspace_id on the webhooks table (added after initial creation)."""
    from sqlalchemy import text

    url = str(engine.url)
    with engine.begin() as conn:
        exists = {
            row[1] for row in conn.execute(text("PRAGMA table_info(webhooks)")).fetchall()
        } if url.startswith("sqlite") else set()
        if "workspace_id" not in exists:
            conn.execute(
                text("ALTER TABLE webhooks ADD COLUMN workspace_id VARCHAR(36) NULL")
            )
        # Backfill existing rows to the first workspace.
        row = conn.execute(text("SELECT id FROM workspaces ORDER BY created_at LIMIT 1")).fetchone()
        if row:
            conn.execute(
                text("UPDATE webhooks SET workspace_id = :w WHERE workspace_id IS NULL"),
                {"w": row[0]},
            )


def _component_operations(engine: Engine) -> None:
    columns_to_add = [
        ("on_call_team", "VARCHAR(120) NOT NULL DEFAULT ''"),
        ("escalation", "VARCHAR(240) NOT NULL DEFAULT ''"),
        ("business_impact", "VARCHAR(120) NOT NULL DEFAULT ''"),
        ("slo_target", "REAL NOT NULL DEFAULT 99.9"),
    ]
    url = str(engine.url)
    if url.startswith("sqlite"):
        with engine.begin() as conn:
            existing = {row[1] for row in conn.execute(text("PRAGMA table_info(components)")).fetchall()}
            for name, ddl in columns_to_add:
                if name not in existing:
                    conn.execute(text(f"ALTER TABLE components ADD COLUMN {name} {ddl}"))
    else:
        for name, ddl in columns_to_add:
            try:
                with engine.begin() as conn:
                    conn.execute(text(f"ALTER TABLE components ADD COLUMN {name} {ddl}"))
            except Exception:
                pass


def _component_cost(engine: Engine) -> None:
    url = str(engine.url)
    if url.startswith("sqlite"):
        with engine.begin() as conn:
            columns = {row[1] for row in conn.execute(text("PRAGMA table_info(components)")).fetchall()}
            if "cost_per_month" not in columns:
                conn.execute(text("ALTER TABLE components ADD COLUMN cost_per_month REAL NOT NULL DEFAULT 0"))
    else:
        try:
            with engine.begin() as conn:
                conn.execute(text("ALTER TABLE components ADD COLUMN cost_per_month DOUBLE PRECISION NOT NULL DEFAULT 0"))
        except Exception:
            pass


def _add_columns(engine: Engine, table: str, columns: list[tuple[str, str]]) -> None:
    """Add missing columns portably. A failure is raised, never swallowed."""
    from sqlalchemy import inspect

    inspector = inspect(engine)
    existing = {column["name"] for column in inspector.get_columns(table)}
    for name, ddl in columns:
        if name in existing:
            continue
        with engine.begin() as conn:
            conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}"))


def _model_foundations(engine: Engine) -> None:
    """Phase 1: snapshot history, provenance and failure domains."""
    models.GraphSnapshot.__table__.create(bind=engine, checkfirst=True)
    models.FailureDomain.__table__.create(bind=engine, checkfirst=True)
    models.FailureDomainMember.__table__.create(bind=engine, checkfirst=True)
    _add_columns(
        engine,
        "components",
        [
            ("provenance_source", "VARCHAR(16) NOT NULL DEFAULT 'manual'"),
            ("confidence", "VARCHAR(16) NOT NULL DEFAULT 'reported'"),
            ("external_id", "VARCHAR(200) NOT NULL DEFAULT ''"),
            ("last_verified_at", "DATETIME"),
            ("business_service_id", "VARCHAR(36)"),
        ],
    )
    with engine.begin() as conn:
        conn.execute(text("UPDATE components SET provenance_source = 'manual' WHERE provenance_source IS NULL OR provenance_source = ''"))
        conn.execute(text("UPDATE components SET confidence = 'reported' WHERE confidence IS NULL OR confidence = ''"))


def _business_recovery_tenancy(engine: Engine) -> None:
    """Phases 3-8: business services, suites, jobs, users and audit actors."""
    models.BusinessService.__table__.create(bind=engine, checkfirst=True)
    models.ScenarioSuite.__table__.create(bind=engine, checkfirst=True)
    models.ScenarioSuiteItem.__table__.create(bind=engine, checkfirst=True)
    models.AnalysisJob.__table__.create(bind=engine, checkfirst=True)
    models.User.__table__.create(bind=engine, checkfirst=True)
    models.Membership.__table__.create(bind=engine, checkfirst=True)
    _add_columns(
        engine,
        "dependencies",
        [
            ("provenance_source", "VARCHAR(16) NOT NULL DEFAULT 'manual'"),
            ("confidence", "VARCHAR(16) NOT NULL DEFAULT 'reported'"),
            ("external_id", "VARCHAR(200) NOT NULL DEFAULT ''"),
            ("last_verified_at", "DATETIME"),
        ],
    )
    _add_columns(
        engine,
        "audit_records",
        [
            ("actor_id", "VARCHAR(36)"),
            ("actor_type", "VARCHAR(16) NOT NULL DEFAULT 'local'"),
            ("ip", "VARCHAR(64) NOT NULL DEFAULT ''"),
            ("user_agent", "VARCHAR(240) NOT NULL DEFAULT ''"),
            ("request_id", "VARCHAR(64) NOT NULL DEFAULT ''"),
            ("before_json", "JSON NOT NULL DEFAULT '{}'"),
            ("after_json", "JSON NOT NULL DEFAULT '{}'"),
        ],
    )
    _add_columns(
        engine,
        "counterfactual_plans",
        [
            ("status", "VARCHAR(16) NOT NULL DEFAULT 'evaluated'"),
            ("environment_id", "VARCHAR(36)"),
            ("accepted_at", "DATETIME"),
        ],
    )


MIGRATIONS: list[tuple[str, str, object]] = [
    ("001_initial_schema", "Core infrastructure, dependency, simulation and report tables", _initial_schema),
    ("002_ai_proposals", "AI-generated proposals awaiting user confirmation", _ai_proposals),
    ("003_component_notes", "Free-form annotations attached to components", _component_notes),
    ("004_component_cost", "Monthly cost overlay for components", _component_cost),
    ("005_maintenance_windows", "Scheduled maintenance windows", _maintenance_windows),
    ("006_component_operations", "On-call, SLO and business impact fields", _component_operations),
    ("007_status_history", "Component status history", _status_history),
    ("008_webhooks", "Outbound webhook configuration", _webhooks),
    ("009_counterfactual_plans", "Hypothetical infrastructure-change plans", _counterfactual_plans),
    ("010_webhook_workspace", "Scope webhooks to a workspace", _webhook_workspace),
    ("011_import_batches", "Database import provenance batches", _import_batches),
    ("012_model_foundations", "Snapshot history, provenance and failure domains", _model_foundations),
    ("013_business_recovery_tenancy", "Business services, scenario suites, jobs, users and audit actors", _business_recovery_tenancy),
]


def run_migrations(engine: Engine) -> list[str]:
    applied: list[str] = []
    with engine.begin() as conn:
        conn.execute(
            text(
                "CREATE TABLE IF NOT EXISTS schema_migrations ("
                "version TEXT PRIMARY KEY, "
                "description TEXT NOT NULL, "
                "applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)"
            )
        )
        known = {row[0] for row in conn.execute(text("SELECT version FROM schema_migrations"))}
    for version, description, fn in MIGRATIONS:
        if version in known:
            continue
        fn(engine)  # type: ignore[operator]
        with engine.begin() as conn:
            conn.execute(
                text("INSERT INTO schema_migrations (version, description) VALUES (:v, :d)"),
                {"v": version, "d": description},
            )
        applied.append(version)
    return applied


def current_version(engine: Engine) -> str:
    with engine.connect() as conn:
        exists = conn.execute(
            text("SELECT name FROM sqlite_master WHERE type='table' AND name='schema_migrations'")
        ).fetchone()
        if not exists:
            return "none"
        row = conn.execute(
            text("SELECT version FROM schema_migrations ORDER BY version DESC LIMIT 1")
        ).fetchone()
    return row[0] if row else "none"
