"""Demonstration environment: a fictional university digital estate.

All data is clearly labelled as demonstration data. The topology is deliberately
realistic: a redundant database pair, a single external identity provider, a
single payment provider and several business operations spanning them.
"""
from __future__ import annotations

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .models import (
    AiProposal,
    AuditRecord,
    Component,
    Dependency,
    Environment,
    Report,
    ResilienceFinding,
    Scenario,
    SimulationRun,
    Workspace,
)
from .services import (
    DEFAULT_WORKSPACE_SLUG,
    build_report_content,
    run_simulation,
)

COMPONENTS = [
    # key, name, type, criticality, owner, tags, status, description
    ("portal", "Student Portal", "application", "critical", "Academic Technology",
     ["student-facing", "web"], "healthy",
     "Primary web application students use for enrolment, results and account management."),
    ("lms", "Learning Management System", "application", "critical", "Academic Technology",
     ["teaching", "web"], "healthy",
     "Course delivery platform hosting modules, assignments and grades."),
    ("records_api", "Student Records API", "api_service", "high", "Data Services",
     ["internal", "records"], "healthy",
     "Service layer exposing student record reads and writes to internal applications."),
    ("records_db_primary", "Student Records DB (Primary)", "database", "critical", "Data Services",
     ["database", "primary"], "healthy",
     "Primary relational database holding authoritative student records."),
    ("records_db_replica", "Student Records DB (Replica)", "database", "critical", "Data Services",
     ["database", "replica", "failover"], "healthy",
     "Read replica maintained for failover and reporting workloads."),
    ("auth", "University Auth Service", "auth_provider", "critical", "Identity & Access",
     ["identity", "sso"], "healthy",
     "Brokers single sign-on for staff and student applications."),
    ("idp", "Campus Identity Provider", "external_provider", "critical", "Identity & Access",
     ["identity", "external", "saml"], "healthy",
     "Externally operated SAML identity provider holding campus credentials."),
    ("payment", "Payment Gateway", "external_provider", "critical", "Finance Systems",
     ["payments", "external", "pci"], "healthy",
     "Third-party card processing provider for tuition and fee payments."),
    ("billing", "Tuition Billing Service", "api_service", "high", "Finance Systems",
     ["payments", "internal"], "healthy",
     "Internal billing orchestration in front of the payment gateway."),
    ("email", "Email Provider", "external_provider", "high", "Platform Engineering",
     ["email", "external"], "healthy",
     "Transactional email delivery provider."),
    ("storage_docs", "Document Storage", "storage", "high", "Platform Engineering",
     ["storage", "documents"], "healthy",
     "Object storage for assignments, transcripts and course material."),
    ("dns", "Campus DNS", "dns", "critical", "Network Operations",
     ["network", "dns"], "healthy",
     "Authoritative and recursive DNS for university domains."),
    ("network", "Network Gateway", "network", "critical", "Network Operations",
     ["network", "edge"], "healthy",
     "Edge routing, firewalling and connectivity into campus networks."),
    ("cloud_primary", "Primary Cloud Region", "cloud", "critical", "Platform Engineering",
     ["cloud", "region-a"], "healthy",
     "Primary cloud region hosting most production workloads."),
    ("cloud_secondary", "Secondary Cloud Region", "cloud", "high", "Platform Engineering",
     ["cloud", "region-b"], "healthy",
     "Secondary region used for the records replica and backups."),
    ("mq", "Notification Queue", "message_queue", "medium", "Platform Engineering",
     ["queue", "async"], "healthy",
     "Durable queue backing asynchronous notification delivery."),
    ("monitoring", "Monitoring Service", "monitoring", "medium", "Security Operations",
     ["observability"], "degraded",
     "Metrics, logs and alerting. Currently degraded: dashboards are delayed."),
    ("notifications", "Notification Service", "api_service", "high", "Platform Engineering",
     ["notifications", "internal"], "healthy",
     "Sends enrolment, payment and deadline notifications."),
    ("cdn", "Content Delivery CDN", "external_provider", "medium", "Academic Technology",
     ["cdn", "external"], "healthy",
     "External CDN serving recorded lectures and static course assets."),
    ("backup", "Backup Storage", "storage", "medium", "Platform Engineering",
     ["storage", "backup"], "healthy",
     "Encrypted backup target in the secondary region."),
    # Business operations -----------------------------------------------------------------
    ("op_login", "Student login", "business_operation", "critical", "Academic Technology",
     ["operation", "student"], "healthy",
     "Students authenticate and reach their account."),
    ("op_course", "Course access", "business_operation", "critical", "Academic Technology",
     ["operation", "teaching"], "healthy",
     "Students and lecturers can open course modules and materials."),
    ("op_assign", "Assignment submission", "business_operation", "high", "Academic Technology",
     ["operation", "teaching"], "healthy",
     "Students upload assessed work before deadlines."),
    ("op_tuition", "Tuition payment", "business_operation", "critical", "Finance Systems",
     ["operation", "finance"], "healthy",
     "Students pay tuition and fees online."),
    ("op_notify", "Student notifications", "business_operation", "medium", "Platform Engineering",
     ["operation", "communications"], "healthy",
     "Enrolment, payment and deadline notifications reach students."),
    ("op_reporting", "Staff reporting", "business_operation", "medium", "Data Services",
     ["operation", "staff"], "healthy",
     "Staff retrieve enrolment and progression reports from student records."),
]

STAGING_COMPONENTS = [
    ("stg_portal", "Staging Student Portal", "application", "high", "Academic Technology",
     ["staging"], "healthy", "Pre-production copy of the student portal."),
    ("stg_lms", "Staging Learning Platform", "application", "high", "Academic Technology",
     ["staging"], "healthy", "Pre-production learning platform used for release verification."),
    ("stg_db", "Staging Student Database", "database", "high", "Data Services",
     ["staging", "database"], "healthy", "Non-production student record database."),
    ("stg_auth", "Staging Auth Service", "auth_provider", "high", "Identity & Access",
     ["staging", "identity"], "healthy", "Authentication service for non-production environments."),
    ("stg_validation", "Release validation", "business_operation", "high", "Platform Engineering",
     ["staging", "operation"], "healthy", "Smoke test suite that must pass before a production release."),
]

DEV_COMPONENTS = [
    ("dev_api", "Developer Sandbox API", "api_service", "low", "Platform Engineering",
     ["development"], "healthy", "Local sandbox API used for integration work."),
    ("dev_db", "Sandbox Database", "database", "low", "Platform Engineering",
     ["development", "database"], "healthy", "Disposable local database for the sandbox API."),
]

DEPENDENCIES = [
    # source, target, group, policy, threshold, description, importance, fallback
    ("portal", "network", "connectivity", "ALL_REQUIRED", 1,
     "The portal is only reachable through the edge gateway.", "critical", False),
    ("portal", "dns", "connectivity", "ALL_REQUIRED", 1,
     "Name resolution is required for the portal hostname.", "critical", False),
    ("portal", "cloud_primary", "hosting", "ALL_REQUIRED", 1,
     "Portal containers run in the primary region.", "critical", False),
    ("portal", "auth", "identity", "ALL_REQUIRED", 1,
     "Interactive sign-in is delegated to the auth service.", "critical", False),
    ("portal", "monitoring", "observability", "OPTIONAL", 1,
     "Telemetry is exported to the monitoring service; the portal keeps serving without it.",
     "low", True),
    ("lms", "network", "connectivity", "ALL_REQUIRED", 1,
     "Course delivery is served through the edge gateway.", "critical", False),
    ("lms", "dns", "connectivity", "ALL_REQUIRED", 1,
     "Course hostnames require DNS resolution.", "critical", False),
    ("lms", "cloud_primary", "hosting", "ALL_REQUIRED", 1,
     "The LMS runs in the primary region.", "critical", False),
    ("lms", "auth", "identity", "ALL_REQUIRED", 1,
     "Staff and students sign in through the auth service.", "critical", False),
    ("lms", "storage_docs", "content", "ALL_REQUIRED", 1,
     "Course files and submissions are stored in document storage.", "high", False),
    ("lms", "cdn", "assets", "OPTIONAL", 1,
     "Recorded lectures are streamed from the CDN when available.", "medium", True),
    ("records_api", "records_db_primary", "student-records-store", "ANY_REQUIRED", 1,
     "Reads and writes are served by the primary database or its replica during failover.",
     "critical", True),
    ("records_api", "records_db_replica", "student-records-store", "ANY_REQUIRED", 1,
     "The replica can serve the records API if the primary is unavailable.",
     "critical", True),
    ("records_api", "network", "connectivity", "ALL_REQUIRED", 1,
     "Internal consumers reach the API through the gateway.", "high", False),
    ("records_api", "cloud_primary", "hosting", "ALL_REQUIRED", 1,
     "The API runs in the primary region.", "high", False),
    ("records_db_primary", "cloud_primary", "hosting", "ALL_REQUIRED", 1,
     "Primary database is hosted in the primary region.", "critical", False),
    ("records_db_replica", "cloud_secondary", "hosting", "ALL_REQUIRED", 1,
     "Replica is hosted in the secondary region for regional resilience.", "critical", False),
    ("auth", "idp", "identity-provider", "ALL_REQUIRED", 1,
     "All credential verification is delegated to the campus identity provider.",
     "critical", False),
    ("auth", "network", "connectivity", "ALL_REQUIRED", 1,
     "The auth service is reached through the gateway.", "high", False),
    ("auth", "cloud_primary", "hosting", "ALL_REQUIRED", 1,
     "The auth service runs in the primary region.", "high", False),
    ("billing", "payment", "payments", "ALL_REQUIRED", 1,
     "Card authorisation requires the external payment gateway.", "critical", False),
    ("billing", "auth", "identity", "ALL_REQUIRED", 1,
     "Payments are only initiated by authenticated students.", "high", False),
    ("billing", "cloud_primary", "hosting", "ALL_REQUIRED", 1,
     "Billing runs in the primary region.", "high", False),
    ("notifications", "email", "delivery", "ALL_REQUIRED", 1,
     "Outbound email is delivered by the external provider.", "high", False),
    ("notifications", "mq", "queue", "ALL_REQUIRED", 1,
     "Notification jobs are consumed from the queue.", "high", False),
    ("storage_docs", "cloud_primary", "hosting", "ALL_REQUIRED", 1,
     "Document storage buckets live in the primary region.", "high", False),
    ("storage_docs", "network", "connectivity", "ALL_REQUIRED", 1,
     "Storage is accessed through the gateway.", "medium", False),
    ("storage_docs", "backup", "backup", "OPTIONAL", 1,
     "Backups are written to the secondary region; serving continues without them.",
     "medium", True),
    ("mq", "cloud_primary", "hosting", "ALL_REQUIRED", 1,
     "The queue is hosted in the primary region.", "medium", False),
    ("monitoring", "cloud_primary", "hosting", "ALL_REQUIRED", 1,
     "Monitoring runs in the primary region.", "medium", False),
    ("monitoring", "network", "connectivity", "ALL_REQUIRED", 1,
     "Agents report through the gateway.", "medium", False),
    ("backup", "cloud_secondary", "hosting", "ALL_REQUIRED", 1,
     "Backups are stored in the secondary region.", "medium", False),
    # Business operations -----------------------------------------------------------------
    ("op_login", "portal", "interface", "ALL_REQUIRED", 1,
     "Students sign in through the portal.", "critical", False),
    ("op_login", "auth", "identity", "ALL_REQUIRED", 1,
     "Credential verification needs the auth service.", "critical", False),
    ("op_course", "portal", "interface", "ALL_REQUIRED", 1,
     "Courses are opened from the portal.", "critical", False),
    ("op_course", "lms", "delivery", "ALL_REQUIRED", 1,
     "Course content is delivered by the LMS.", "critical", False),
    ("op_assign", "lms", "delivery", "ALL_REQUIRED", 1,
     "Assignments are submitted in the LMS.", "high", False),
    ("op_assign", "storage_docs", "files", "ALL_REQUIRED", 1,
     "Submitted files are written to document storage.", "high", False),
    ("op_tuition", "portal", "interface", "ALL_REQUIRED", 1,
     "Students start payment from the portal.", "critical", False),
    ("op_tuition", "billing", "billing", "ALL_REQUIRED", 1,
     "Payment is processed by the billing service.", "critical", False),
    ("op_notify", "notifications", "notifications", "ALL_REQUIRED", 1,
     "Notifications are generated and delivered by the notification service.",
     "medium", False),
    ("op_reporting", "records_api", "data", "ALL_REQUIRED", 1,
     "Reports are sourced from the student records API.", "medium", False),
]

STAGING_DEPENDENCIES = [
    ("stg_portal", "stg_auth", "identity", "ALL_REQUIRED", 1,
     "Staging sign-in uses the staging auth service.", "high", False),
    ("stg_portal", "stg_lms", "delivery", "ALL_REQUIRED", 1,
     "Staging portal launches the staging LMS.", "high", False),
    ("stg_lms", "stg_db", "data", "ALL_REQUIRED", 1,
     "Staging LMS reads course data from the staging database.", "high", False),
    ("stg_validation", "stg_portal", "interface", "ALL_REQUIRED", 1,
     "Release checks exercise the staging portal.", "high", False),
    ("stg_validation", "stg_auth", "identity", "ALL_REQUIRED", 1,
     "Release checks must verify sign-in.", "high", False),
]

DEV_DEPENDENCIES = [
    ("dev_api", "dev_db", "data", "ALL_REQUIRED", 1,
     "The sandbox API stores state in the sandbox database.", "low", False),
]

SCENARIOS = [
    {
        "name": "Campus Identity Provider outage",
        "description": (
            "The externally operated SAML identity provider stops responding. Authentication "
            "cannot verify any credential, so every interactive student journey is at risk."
        ),
        "steps": [("idp", "unavailable")],
    },
    {
        "name": "University Auth Service outage",
        "description": "The internal authentication broker becomes unavailable while the external identity provider stays healthy.",
        "steps": [("auth", "unavailable")],
    },
    {
        "name": "Primary student database failure",
        "description": "The primary student records database is lost. The replica is still available, so the records API should fail over.",
        "steps": [("records_db_primary", "unavailable")],
    },
    {
        "name": "Redundant database replica failure",
        "description": "Only the replica is lost. Writes and reads continue on the primary, so business operations should be unaffected.",
        "steps": [("records_db_replica", "unavailable")],
    },
    {
        "name": "Payment provider outage",
        "description": "The external card processor rejects all authorisations.",
        "steps": [("payment", "unavailable")],
    },
    {
        "name": "Network gateway outage",
        "description": "The edge gateway is unreachable, disconnecting campus clients from hosted services.",
        "steps": [("network", "unavailable")],
    },
    {
        "name": "Cascading identity and network failure",
        "description": "Two independent failures occur together: the identity provider and the network gateway.",
        "steps": [("idp", "unavailable"), ("network", "unavailable")],
    },
    {
        "name": "Primary database outage with replica recovery",
        "description": (
            "The primary database is lost while the replica has been confirmed available. "
            "Demonstrates a recovery override keeping the records API online."
        ),
        "steps": [("records_db_primary", "unavailable"), ("records_db_replica", "available")],
    },
]


def workspace_exists(db: Session) -> bool:
    return db.scalar(select(Workspace).where(Workspace.slug == DEFAULT_WORKSPACE_SLUG)) is not None


def reset_demo(db: Session) -> None:
    workspace = db.scalar(select(Workspace).where(Workspace.slug == DEFAULT_WORKSPACE_SLUG))
    if workspace is None:
        return
    wid = workspace.id
    db.execute(delete(Report).where(Report.workspace_id == wid))
    db.execute(delete(SimulationRun).where(SimulationRun.workspace_id == wid))
    db.execute(delete(Scenario).where(Scenario.workspace_id == wid))
    db.execute(delete(ResilienceFinding).where(ResilienceFinding.workspace_id == wid))
    db.execute(delete(AiProposal).where(AiProposal.workspace_id == wid))
    db.execute(delete(AuditRecord).where(AuditRecord.workspace_id == wid))
    db.execute(delete(Dependency).where(Dependency.workspace_id == wid))
    db.execute(delete(Component).where(Component.workspace_id == wid))
    db.execute(delete(Environment).where(Environment.workspace_id == wid))
    db.execute(delete(Workspace).where(Workspace.id == wid))
    db.commit()


def seed_demo(db: Session) -> Workspace:
    workspace = Workspace(
        name="Northfield University",
        slug=DEFAULT_WORKSPACE_SLUG,
        description=(
            "Demonstration workspace: a fictional university digital estate used to show how "
            "dependency failures propagate into teaching and finance operations."
        ),
        is_demo=True,
    )
    db.add(workspace)
    db.flush()

    production = Environment(
        workspace_id=workspace.id,
        name="Production",
        slug="production",
        kind="production",
        description="Live student-facing and finance systems.",
    )
    staging = Environment(
        workspace_id=workspace.id,
        name="Staging",
        slug="staging",
        kind="staging",
        description="Release verification environment with a reduced dependency model.",
    )
    development = Environment(
        workspace_id=workspace.id,
        name="Development",
        slug="development",
        kind="development",
        description="Sandbox services used by engineers. Not part of the resilience assessment.",
    )
    db.add_all([production, staging, development])
    db.flush()

    created: dict[str, Component] = {}

    def add_components(environment: Environment, specs) -> None:
        for key, name, ctype, criticality, owner, tags, status, description in specs:
            component = Component(
                workspace_id=workspace.id,
                environment_id=environment.id,
                name=name,
                description=description,
                type=ctype,
                status=status,
                criticality=criticality,
                owner=owner,
                tags=list(tags),
                metadata_json={"demo": True},
            )
            db.add(component)
            created[key] = component

    add_components(production, COMPONENTS)
    add_components(staging, STAGING_COMPONENTS)
    add_components(development, DEV_COMPONENTS)
    db.flush()

    def add_dependencies(specs) -> None:
        for source_key, target_key, group, policy, threshold, description, importance, fallback in specs:
            db.add(
                Dependency(
                    workspace_id=workspace.id,
                    source_id=created[source_key].id,
                    target_id=created[target_key].id,
                    group_key=group,
                    policy=policy,
                    threshold=threshold,
                    description=description,
                    importance=importance,
                    fallback_exists=fallback,
                    metadata_json={"demo": True},
                )
            )

    add_dependencies(DEPENDENCIES)
    add_dependencies(STAGING_DEPENDENCIES)
    add_dependencies(DEV_DEPENDENCIES)
    db.commit()

    for spec in SCENARIOS:
        scenario = Scenario(
            workspace_id=workspace.id,
            environment_id=production.id,
            name=spec["name"],
            description=spec["description"],
            initial_states=[
                {
                    "component_id": created[key].id,
                    "state": state,
                    "reason": "Seeded demonstration scenario condition",
                }
                for key, state in spec["steps"]
            ],
            is_demo=True,
        )
        db.add(scenario)
        db.commit()
        db.refresh(scenario)
        run = run_simulation(
            db,
            workspace.id,
            production.id,
            scenario.initial_states,
            name=scenario.name,
            description=scenario.description,
            scenario_id=scenario.id,
        )
        if spec["name"] == "Campus Identity Provider outage":
            report = Report(
                workspace_id=workspace.id,
                simulation_id=run.id,
                scenario_id=scenario.id,
                title="Identity provider outage — impact investigation",
                summary=(
                    "Hypothetical investigation into a campus identity provider outage and its "
                    "effect on student sign-in, course access and tuition payment."
                ),
                content=build_report_content(db, run, include_resilience=True),
            )
            db.add(report)
            db.commit()

    db.add(
        AuditRecord(
            workspace_id=workspace.id,
            action="demo.seeded",
            entity_type="workspace",
            entity_id=workspace.id,
            detail={"components": len(COMPONENTS), "scenarios": len(SCENARIOS)},
        )
    )
    db.commit()
    return workspace


def ensure_seed(db: Session) -> Workspace:
    workspace = db.scalar(select(Workspace).order_by(Workspace.created_at).limit(1))
    if workspace is not None:
        return workspace
    return seed_demo(db)
