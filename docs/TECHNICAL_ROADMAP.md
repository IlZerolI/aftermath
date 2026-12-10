# AFTERMATH — Technical Roadmap

> Companion to `docs/PRODUCT_EVOLUTION.md`.
> This is a dependency-aware implementation plan, not a feature wish list.
> No implementation was performed in this phase.

---

## 1. How to read this roadmap

Each work package has:

- **Goal** — the outcome, not the activity.
- **Depends on** — what must exist first.
- **Touches** — expected files/modules.
- **Acceptance** — how we know it is done.
- **Risk** — what can go wrong.

Phases are ordered by **trust dependency**, not by visual impact:

```
Phase 0  Correctness, isolation, reproducibility
   │
   ├── Phase 1  Model foundations (snapshots, provenance, confidence, domains)
   │        │
   │        ├── Phase 2  Counterfactual change plans
   │        │        │
   │        │        ├── Phase 3  Business impact + RTO/RPO
   │        │        │        │
   │        │        │        └── Phase 4  Recommendations + budgeted optimisation
   │        │        │
   │        │        └── Phase 5  Scenario suites + evidence packets
   │        │
   │        └── Phase 6  Background jobs + scale
   │
   ├── Phase 7  Auth, RBAC, multi-tenant
   └── Phase 8  Discovery + change-impact gate + temporal simulation
```

Rule: **do not start Phase 2 before Phase 0 exit criteria are met.** A counterfactual engine on top of untrustworthy snapshots would multiply the existing reproducibility defect.

---

## 2. Phase 0 — Trust baseline (1–2 weeks)

### 0.1 Fix webhook lifecycle and scoping

**Goal.** Webhooks are workspace-scoped, deletable, and honest about being configuration-only.

**Depends on.** Nothing.

**Touches.**
- `backend/app/models.py`
- `backend/app/migrations.py`
- `backend/app/routers/system.py`
- `backend/tests/test_api.py` (or a new `test_admin.py`)

**Tasks.**
1. Import `NotFound` in `system.py` (the current `NameError` at line 211).
2. Add `workspace_id` (FK, indexed) to `Webhook`; migration `009_webhook_workspace`.
3. Scope `list_webhooks`, `create_webhook`, `delete_webhook` by workspace.
4. Validate URL scheme (`https` required outside local mode); reject loopback/link-local unless explicitly allowed.
5. Either implement delivery (event bus + signed payload + retries) or label the feature “config only” in the UI. **Do not leave a screen that implies automation that never fires.**
6. Add tests: create/list/delete, cross-workspace denial, invalid URL, 404 on unknown.

**Acceptance.**
- `DELETE /api/webhooks/{unknown}` → 404, not 500.
- Workspace A cannot see/delete workspace B’s webhook.
- UI accurately describes delivery status.

**Risk.** Low. Migration must backfill existing rows to the demo workspace or delete them.

---

### 0.2 Scope secondary resources by workspace

**Goal.** No cross-workspace read/write path for notes, status history or maintenance windows.

**Depends on.** Nothing.

**Touches.** `backend/app/routers/infrastructure.py`, tests.

**Tasks.**
1. Resolve the component and assert `component.workspace_id == workspace.id` before note/history/maintenance operations.
2. Filter maintenance list by workspace (join component or add `workspace_id`).
3. Add a shared helper `require_component(db, workspace_id, component_id)` and `require_window(...)`.
4. Add cross-workspace tests for each resource.

**Acceptance.**
- Foreign component IDs return 404 (not 403, to avoid enumeration).
- Lists never include foreign rows.
- Tests prove it.

**Risk.** Low.

---

### 0.3 Make analytical outputs snapshot-derived

**Goal.** A historical run’s report, AI explanation and findings describe the graph at simulation time — or are explicitly labelled as current.

**Depends on.** 0.2 (clean scoping).

**Touches.**
- `backend/app/services.py`
- `backend/app/routers/ai.py`
- `backend/app/routers/reports.py`
- `backend/app/engine/analysis.py` (add a snapshot loader)
- tests

**Tasks.**
1. Add `graph_from_snapshot(snapshot) -> Graph` in `engine/graph.py` (inverse of `snapshot()`).
2. In `build_report_content`, rebuild the graph from `run.graph_snapshot` when present.
3. If the snapshot lacks data needed for a section, label that section `source: "current_model"` and include both `simulation_graph_version` and `current_graph_version`.
4. Do the same in `ai.explain`: findings must come from the snapshot.
5. Add a test: run a simulation, delete a dependency, generate a report from the old run; the report’s propagation and findings must still describe the old graph.
6. Add `analysis_sources` metadata to report content.

**Acceptance.**
- Same run + same graph edits → identical report sections (except timestamps).
- Any section that uses current data is visibly labelled.
- Test covers the failure mode.

**Risk.** Medium: snapshot may omit fields needed by analysis (domains, metadata). Extend `Graph.snapshot()` before relying on it.

---

### 0.4 Harden the database importer

**Goal.** Imports are transactional, validated, provenance-tracked and reviewable.

**Depends on.** 0.2, 0.3 (snapshot model).

**Touches.**
- `backend/app/routers/integrations.py`
- `backend/app/models.py` (`ImportBatch`, provenance fields)
- `backend/app/services.py` (import service)
- `backend/app/migrations.py`
- tests

**Tasks.**
1. Move import logic into `services/imports.py` (new module) — routers stay thin.
2. Add `ImportBatch` (id, workspace_id, environment_id, source_label, queries_hash, started_at, finished_at, status, counts, warnings).
3. Add provenance to `Component`/`Dependency` metadata or columns: `source`, `external_id`, `import_batch_id`, `last_verified_at`.
4. Wrap the whole import in one transaction; on any exception, roll back and record a failed batch.
5. After building the candidate graph, call `validate_graph`; reject with structured errors if invalid.
6. Add a **dry-run diff** endpoint: `POST /api/integrations/database/preview` returns `created`, `updated`, `unchanged`, `removed`, `conflicts`, `warnings` without writing.
7. Require an explicit `confirm: true` on import after preview.
8. Enforce read-only: `SET TRANSACTION READ ONLY` where supported; disable autocommit; statement timeout; row cap; reject non-SELECT (already done).
9. Redact credentials from all errors and logs.
10. Add stable matching: `external_id` first, then normalized name; never silently rename.

**Acceptance.**
- Invalid graph never persists.
- Preview shows exact changes.
- Every imported row carries batch/source provenance.
- Re-import is idempotent.
- Failed import leaves no partial rows.

**Risk.** Medium–high: connector differences (SQLite/Postgres/MySQL), permissions, timeouts.

---

### 0.5 Fix per-environment counts and overview queries

**Goal.** Environment cards report their own component/dependency counts.

**Depends on.** Nothing.

**Touches.** `backend/app/routers/system.py`.

**Tasks.**
1. Count dependencies whose source and target belong to the environment (join or filter by component IDs).
2. Add a test asserting production and staging counts differ correctly.
3. Remove the unused `dependents` dict in `list_components`.

**Acceptance.** Counts match `/api/graph?environment_id=...`.

**Risk.** Low.

---

### 0.6 Configuration and documentation truth

**Goal.** `.env.example`, README and code agree.

**Depends on.** Nothing.

**Touches.** `.env.example`, `README.md`, `ARCHITECTURE.md`, `backend/app/config.py`, `backend/app/main.py`.

**Tasks.**
1. Replace unsupported variables with `AFTERMATH_DATABASE_URL`, `AFTERMATH_CORS_ORIGINS`, `AFTERMATH_API_TOKEN`, `AFTERMATH_RATE_LIMIT`, `AFTERMATH_AI_*`.
2. Validate numeric settings at startup with clear errors.
3. Document local mode vs. token mode; document that the token is not user auth.
4. Document connector risk and read-only requirements.
5. Add a startup log line with engine version, DB backend, auth mode (never secrets).

**Acceptance.** A fresh copy of `.env.example` changes behaviour only as documented.

**Risk.** Low.

---

### 0.7 Test the repaired surfaces

> **Note (10 December 2026):** the automated suite was removed at the project owner's request after Phase 0. This section records the original plan. The repository has no tests now. Verification is manual: import the backend, start the server, run endpoint smoke checks and `npm run build`. See `docs/IMPLEMENTATION_STATUS.md`.

**Goal.** The suite covers what the product now claims.

**Depends on.** 0.1–0.6.

**Touches.** `backend/tests/`.

**Minimum new tests.**
- Webhook CRUD + isolation + 404.
- Notes/history/maintenance isolation.
- Report snapshot consistency after graph edits.
- Import preview/validation/provenance/rollback.
- Environment counts.
- Config parsing.
- Negative tests for malformed connector URLs and queries.

**Acceptance.** `pytest -q` green; no new endpoint without at least one success and one failure test.

---

### Phase 0 exit criteria

- [ ] No cross-workspace access path in any endpoint.
- [ ] Reports/AI never mix graph versions without a label.
- [ ] Imports cannot persist an invalid graph and are idempotent.
- [ ] Webhooks either work or are honestly labelled.
- [ ] `.env.example` matches the code.
- [ ] All repaired endpoints have tests.
- [ ] `pytest -q` and `npm run build` pass.

---

## 3. Phase 1 — Model foundations (2–3 weeks)

### 1.1 Graph snapshots as first-class records

**Goal.** Persist and diff model versions independently of simulation runs.

**Depends on.** Phase 0.

**Data model.**

```
graph_snapshots
  id, workspace_id, environment_id
  version_hash, canonical_json
  created_by, created_at, reason
  component_count, dependency_count
  validation_errors, validation_warnings
```

**Tasks.**
- Create a snapshot on: seed, import, component/dependency mutation, explicit “save version”.
- Add `GET /api/environments/{id}/snapshots`, `GET /api/snapshots/{id}`, `GET /api/snapshots/{a}/diff/{b}`.
- Reuse `Graph.snapshot()` and a canonical serializer.
- Deduplicate identical snapshots by hash.

**Acceptance.** Any historical simulation can be reproduced from its snapshot; snapshot diff lists nodes/edges/policy changes.

**Risk.** Storage growth; mitigate with dedupe and retention.

---

### 1.2 Provenance, confidence and model debt

**Goal.** Every model element says where it came from and how much to trust it.

**Depends on.** 1.1, 0.4.

**Data model.**

```
Component: source, confidence, external_id, last_verified_at
Dependency: source, confidence, external_id, last_verified_at
model_debt_findings (computed, not stored initially)
```

Enums:
- `source`: `manual`, `import`, `ai_proposal`, `discovery`
- `confidence`: `confirmed`, `reported`, `inferred`, `unknown`

**Tasks.**
- Backfill existing rows as `manual` / `reported`.
- Add validation: imported dependencies default to `reported`, AI proposals to `inferred`.
- Compute coverage metrics in `resilience_analysis`:
  - components with at least one verified dependency,
  - operations with a modelled path,
  - dependencies with provenance,
  - unknown statuses,
  - stale imports.
- Add a `model_debt` section to results and reports.
- UI: provenance badge and confidence filter.

**Acceptance.** Results state coverage and confidence; low-confidence claims are visibly qualified.

**Risk.** Low–medium; avoid blocking simulation on missing provenance.

---

### 1.3 Failure domains and shared fate

**Goal.** Model correlated failure independent of explicit dependency paths.

**Depends on.** 1.1.

**Data model.**

```
failure_domains
  id, workspace_id, environment_id, name, kind, provider, scope, description

failure_domain_members
  id, domain_id, component_id, role, created_at
  unique(domain_id, component_id)

dependency_independence
  dependency_id, independence enum('independent','same_domain','unknown')
```

**Engine tasks.**
- Extend `Node` with `domain_ids`.
- Add scenario source type: `{"kind":"domain","domain_id":...,"state":"unavailable"}`.
- On domain failure, set all members to the requested state before propagation.
- Add `shared_fate` analysis:
  - `ANY_REQUIRED`/`CUSTOM_THRESHOLD` groups whose usable providers share a domain,
  - SPOFs whose “alternatives” are in the same domain,
  - business operations reachable only through one domain.
- Add findings with evidence: domain, members, affected groups.

**Acceptance.**
- Failing a domain reproduces the union of member failures deterministically.
- A “redundant” pair in one domain is reported as correlated.
- Existing tests still pass.

**Risk.** Medium: domain membership affects many analyses; add incremental rollout and a feature flag.

---

### 1.4 Compiled graph and deterministic cache

**Goal.** Stop rebuilding and re-validating the graph for every analysis.

**Depends on.** 1.1.

**Touches.** `engine/graph.py`, `engine/analysis.py`, `services.py`.

**Tasks.**
- Add `compile_graph(graph) -> CompiledGraph` with:
  - validated adjacency,
  - sorted node list,
  - requirement groups,
  - SCCs and condensation order,
  - stable evaluation order.
- Cache by `graph.version` + environment id (LRU, bounded).
- Make `simulate`, `blast_radius`, `spof_analysis` accept a compiled graph.
- Add a benchmark fixture (e.g., 500 nodes/1,500 edges) and record baseline timings before/after.

**Acceptance.** Blast radius on the benchmark graph is measurably faster; result hashes unchanged.

**Risk.** Low; keep the old path until parity tests pass.

---

### Phase 1 exit criteria

- [ ] Snapshot history exists and is diffable.
- [ ] Provenance/confidence present on all new and existing rows.
- [ ] Domain failures work and shared-fate findings appear.
- [ ] Compiled graph cache is used by analysis endpoints.
- [ ] Result hashes remain stable for unchanged inputs.

---

## 4. Phase 2 — Counterfactual change plans (3–4 weeks)

This is the product’s central new capability.

### 2.1 Data model

```
change_plans
  id, workspace_id, environment_id
  name, description, status enum('draft','evaluated','accepted','rejected','archived')
  baseline_snapshot_id
  overlay_json
  candidate_snapshot_id (nullable, generated)
  created_by, created_at, updated_at

change_plan_evaluations
  id, change_plan_id, scenario_suite_id
  baseline_run_hash, candidate_run_hash
  comparison_json
  created_at
```

Overlay schema (versioned):

```json
{
  "version": 1,
  "operations": [
    {"op": "add_component", "temp_id": "new-replica", "component": {...}},
    {"op": "add_dependency", "source_id": "...", "target_id": "new-replica", "group_key": "store", "policy": "ANY_REQUIRED"},
    {"op": "remove_dependency", "dependency_id": "..."},
    {"op": "update_dependency", "dependency_id": "...", "policy": "CUSTOM_THRESHOLD", "threshold": 2},
    {"op": "add_domain_member", "domain_id": "...", "component_id": "..."},
    {"op": "set_status", "component_id": "...", "status": "healthy"}
  ]
}
```

Rules:
- Overlay is validated against the baseline; unknown IDs fail.
- `temp_id` resolves within the overlay.
- Candidate graph is never written to `components`/`dependencies`.
- Candidate snapshot is stored only for reproducibility, not as the live model.

### 2.2 Engine and service

**Tasks.**
- `apply_overlay(baseline_graph, overlay) -> Graph` with deterministic ordering.
- `evaluate_change_plan(plan, scenarios) -> comparison`:
  - run baseline suite,
  - run candidate suite,
  - compute deltas: affected components, affected operations, critical operations, failed components, max depth, SPOF count, preserved alternatives, validation warnings, model coverage.
- Add `comparison` schema with explicit `not_comparable` reasons (different environments, missing scenarios).
- Ensure both sides use the same engine version and scenario definitions.

### 2.3 API

```
POST   /api/change-plans
GET    /api/change-plans
GET    /api/change-plans/{id}
PATCH  /api/change-plans/{id}
POST   /api/change-plans/{id}/validate
POST   /api/change-plans/{id}/evaluate
GET    /api/change-plans/{id}/comparison
POST   /api/change-plans/{id}/accept
POST   /api/change-plans/{id}/archive
```

### 2.4 UI

- “Plan a change” entry point from a finding, a component or the topology.
- Overlay editor: add/remove/update nodes and edges, set policies, assign domains.
- Validation panel before evaluation.
- Side-by-side baseline vs. candidate.
- Delta cards with “what improved / what regressed / what is unchanged”.
- “Accept plan” produces a decision record (not an automatic model mutation).

### 2.5 Acceptance criteria

- [ ] A plan can add a redundant provider and show reduced critical-operation exposure.
- [ ] A plan can remove a provider and show the new SPOF.
- [ ] Baseline model is byte-identical before/after evaluation (test).
- [ ] Same plan + same baseline + same suite → same comparison hash.
- [ ] Invalid overlay is rejected with actionable errors.
- [ ] UI never implies the change was applied to production.

**Risk.** High: overlay semantics can explode in complexity. Keep v1 to the six operations above; no arbitrary graph scripting.

---

## 5. Phase 3 — Business impact and recovery objectives (2–3 weeks)

### 3.1 Data model

```
business_services
  id, workspace_id, name, owner, tier, description

Business operation/service impact attributes:
  revenue_per_hour (nullable)
  users_affected (nullable)
  regulatory_impact enum('none','low','moderate','high')
  contractual_impact enum('none','low','moderate','high')
  reputation_impact enum('none','low','moderate','high')
  rto_minutes (nullable)
  rpo_minutes (nullable)
  recovery_tier
```

### 3.2 Analysis

- Map affected operations → services.
- Compute exposure ranges, not point estimates:
  - `revenue_range = [low, high]` if a range is supplied,
  - `users_range`,
  - `rto_breach_candidates`.
- Decompose impact drivers and show assumptions.
- Add `impact_confidence` based on model coverage.

### 3.3 Report

Add sections:
- Affected business services
- Estimated exposure (range, assumptions)
- RTO/RPO breach candidates
- Impact drivers
- Confidence and coverage

### 3.4 Acceptance

- [ ] No impact number appears without a source/assumption label.
- [ ] A service with no impact data is reported as “not quantified”, not zero.
- [ ] RTO breach is computed only when both RTO and a duration model exist.
- [ ] Report section is reproducible from the snapshot.

**Risk.** Medium: users may over-trust estimates. Use ranges and explicit “model-implied” language.

---

## 6. Phase 4 — Recommendations and budgeted optimisation (3–4 weeks)

### 4.1 Recommendation objects

Every recommendation must contain:

```
id, finding_id, change_plan_template
problem, proposed_change, expected_effect
evidence (components, groups, scenarios)
estimated_effort enum('S','M','L')
estimated_cost (nullable)
confidence
assumptions
```

No generic advice. A recommendation without a linked finding and a testable change plan is rejected by the schema.

### 4.2 Candidate generation

For each finding:
- `single_point_of_failure` → add independent provider to the broken group.
- `missing_redundancy` → add provider / change policy to `ANY_REQUIRED` or threshold.
- `shared_fate` → move a provider to another domain.
- `dependency_concentration` → split or add failover.
- `deep_chain` → consider bypass/aggregation.
- `unmodelled_operation` → model missing dependencies (not a technical fix).

Generate overlays, evaluate against the suite, discard candidates that do not improve.

### 4.3 Portfolio selection

- Input: candidate list, budget (cost or effort), constraints.
- Greedy by benefit/effort with a knapsack fallback for small sets.
- Output: selected portfolio, total benefit, residual risk, rejected candidates and why.
- Always show the efficient frontier, not just one answer.

### 4.4 Acceptance

- [ ] Every recommendation links to evidence and at least one evaluated plan.
- [ ] Recommendations that do not improve the suite are not shown.
- [ ] Portfolio respects the declared budget.
- [ ] Results are deterministic for the same inputs.

**Risk.** High: optimisation can look authoritative. Keep the model simple, expose weights, and label it decision support.

---

## 7. Phase 5 — Scenario suites and evidence packets (1–2 weeks)

### 5.1 Scenario suite

```
scenario_suites
  id, workspace_id, environment_id, name, description
scenario_suite_items
  suite_id, scenario_id, weight, required
```

Curated templates:
- single component failure,
- domain failure,
- provider outage,
- identity outage,
- DNS failure,
- network partition,
- database loss,
- queue backlog,
- certificate expiry,
- multi-failure combination.

Generated scenarios:
- every SPOF,
- every single-provider required group,
- every high-concentration node,
- every operation with no modelled path.

### 5.2 Evidence packet

Report payload additions:

```json
{
  "scope": {...},
  "graph_snapshot_hash": "...",
  "engine_version": "...",
  "scoring_version": "...",
  "scenario_suite": {...},
  "assumptions": [...],
  "coverage": {...},
  "alternatives_considered": [...],
  "decision": {...},
  "reproduction": {"inputs": "...", "result_hash": "..."}
}
```

Export:
- HTML (human),
- JSON (machine),
- optional PDF later.

**Acceptance.** A third party can reproduce the result hash from the packet’s inputs.

---

## 8. Phase 6 — Background jobs and scale (2 weeks)

### 8.1 Job model

```
analysis_jobs
  id, workspace_id, environment_id, kind, status, progress, input_json, result_json, error, created_at, started_at, finished_at
```

Kinds: `blast_radius`, `spof`, `resilience`, `scenario_suite`, `change_plan_evaluation`, `portfolio`.

### 8.2 Execution

- Start with an in-process worker (thread/process pool) for single-node deployments.
- Add a durable queue (Redis/RQ, Dramatiq or similar) only when multi-worker deployment is real.
- API returns `202` + job id; client polls `GET /api/jobs/{id}` or subscribes via SSE.
- Idempotency: job key = hash(kind + inputs + graph version).

### 8.3 Acceptance

- [ ] Large analyses do not block API workers.
- [ ] Job progress is visible.
- [ ] Failed jobs preserve error context.
- [ ] Completed jobs are cached by input hash.

**Risk.** Medium: avoid premature distributed infrastructure. Keep the in-process path functional.

---

## 9. Phase 7 — Auth, RBAC and multi-tenant (3–4 weeks)

### 9.1 Identity

- OIDC authorization code + PKCE.
- Session cookie with `HttpOnly`, `Secure`, `SameSite=Lax` (or bearer tokens for API clients).
- No shared token as the only production control.

### 9.2 Tenancy

```
users, workspaces, memberships(user_id, workspace_id, role)
roles: owner, editor, viewer, auditor
```

- Every repository call takes `workspace_id`.
- Deny-by-default; tests attempt cross-workspace access for every resource.
- Workspace selector in the UI; environment selection persisted per workspace.

### 9.3 Audit

Add `actor_id`, `actor_type`, `ip`, `user_agent`, `request_id`, `before`, `after` to `AuditRecord`.

### 9.4 Acceptance

- [ ] Two users in two workspaces cannot see each other’s data.
- [ ] Viewer cannot mutate; editor cannot manage members; owner can.
- [ ] Every mutation has an attributed audit event.
- [ ] Session expiry/logout works.

---

## 10. Phase 8 — Advanced (post-foundation)

### 10.1 Temporal/recovery simulation

- Add recovery metadata (`mttr`, `failover`, `restore_depends_on`, `rpo`).
- Extend the engine with discrete phases: `t0` failure → detection → failover → restore.
- Compute `time_to_business_impact`, `rto_breach`, `recovery_critical_path`.
- Keep instantaneous mode as the default for fast comparisons.

### 10.2 Change-impact gate for CI

- `POST /api/change-plans/{id}/evaluate` is already the primitive.
- Add a CI token scoped to one workspace, read-only + evaluate.
- Return a policy verdict: pass/warn/fail with reasons.
- Provide a GitHub Action example; never deploy.

### 10.3 Discovery-assisted modelling

Start with one source:
- Kubernetes: workloads, services, ingress, configmaps/secrets references, PVCs.
- Terraform: resource graph and explicit `depends_on`.
- Cloud inventory later.

All discovery is **proposal-only**: review queue, confidence, diff, accept/reject.

### 10.4 Probabilistic stress testing

- Priors per component/domain (explicit, editable).
- Monte Carlo with a stored seed.
- Output percentiles and worst-case paths.
- Refuse to run without priors; label results “model-implied”.

---

## 11. Data model summary (target)

```
Workspace 1─* Environment 1─* Component
Environment 1─* GraphSnapshot
Component *─* FailureDomain (membership)
Component 1─* Dependency (source)
BusinessService 1─* BusinessOperation (component link)
Environment 1─* Scenario 1─* SimulationRun
GraphSnapshot 1─* SimulationRun
ChangePlan *─1 GraphSnapshot (baseline)
ChangePlan 1─* ChangePlanEvaluation
ScenarioSuite 1─* Scenario
AnalysisJob
ImportBatch
Webhook (workspace_id)
AuditRecord (actor fields)
```

Key invariants:

1. A dependency’s source and target are in the same environment.
2. A change plan never mutates `Component`/`Dependency`.
3. A simulation run stores everything needed to reproduce its result.
4. A report section declares which graph version it used.
5. A failure domain membership is unique per component/domain.
6. A recommendation links to evidence and an evaluated plan.

---

## 12. API and contract changes

### 12.1 Compatibility strategy

- Keep existing `/api/*` endpoints during Phase 0–1.
- Additive fields are safe; do not rename existing response fields.
- Introduce `/api/v2` only if a breaking change is unavoidable.
- Version the overlay schema and scoring model explicitly.

### 12.2 Validation rules

- All IDs are UUID strings; reject unknown IDs with 404/422.
- All mutations are workspace-scoped.
- All graph mutations return validation warnings.
- All analysis responses include `graph_version`, `engine_version`, `assumptions`, `coverage`.

### 12.3 Error model

Standardise:

```json
{
  "detail": "Human-readable message",
  "code": "machine_code",
  "errors": [{"code": "...", "component_id": "...", "message": "..."}],
  "request_id": "..."
}
```

---

## 13. Testing strategy

### 13.1 Backend

| Layer | Tests |
|---|---|
| Engine semantics | Existing 16 tests + domain failures + capacity + temporal phases |
| Determinism | Same inputs → same hash; snapshot replay; overlay evaluation |
| Analysis | Blast radius, SPOF, shared fate, model debt, scoring decomposition |
| API | Success/failure for every endpoint; workspace isolation; import preview/rollback |
| Persistence | Migrations on SQLite and Postgres; snapshot round-trip |
| Security | Cross-workspace denial; authz matrix; SSRF guard; rate limit |

### 13.2 Frontend

- Component tests for critical views (result, change plan diff, evidence packet).
- One end-to-end flow: model → scenario → run → compare → change plan → report.
- Accessibility checks: dialog semantics, keyboard navigation, table fallbacks.

### 13.3 Contract tests

- Golden snapshots for result JSON and comparison JSON.
- Golden report content for a fixed run + fixed snapshot.
- Fail CI on hash drift for unchanged inputs.

### 13.4 Performance

- Benchmark graph 500 nodes / 1,500 edges.
- Budgets:
  - single simulation < 50 ms,
  - blast radius < 2 s (or background job),
  - change-plan evaluation of 20 scenarios < 5 s.
- Record baselines before optimisation; do not claim speedups without measurement.

---

## 14. Migration and compatibility

### 14.1 Migrations

- Replace hand-rolled SQLite-only checks with SQLAlchemy inspector-based migrations.
- Never swallow exceptions silently; log and fail the migration.
- Add downgrade notes for each migration (even if not implemented).
- Test migrations on a copy of the demo database and on an empty database.

### 14.2 Backfill

- Existing components/dependencies → `source='manual'`, `confidence='reported'`.
- Existing runs → keep; add `analysis_sources: ['stored_result']`.
- Existing webhooks → assign demo workspace or delete with a migration notice.

### 14.3 Deprecations

- Do not remove current endpoints in Phase 0–2.
- Deprecate only after the replacement has a migration path and a UI path.

---

## 15. Observability and operations

- Structured JSON logs with `request_id`, `workspace_id`, `route`, `duration_ms`, `status`.
- Metrics: request latency, simulation duration, analysis cache hit rate, job success/failure, import rows/errors.
- Health: `/api/health` (liveness) and `/api/ready` (DB + migrations).
- Error tracking: capture `request_id` and graph version, never credentials.
- Backup/restore: SQLite file snapshot or Postgres backup; document restore test.

---

## 16. Delivery plan

| Phase | Duration | Primary output | Exit gate |
|---|---|---|---|
| 0 | 1–2 weeks | Trust baseline | No isolation/reproducibility defects; tests green |
| 1 | 2–3 weeks | Snapshots, provenance, domains, compiled graph | Domain failures + coverage metrics work |
| 2 | 3–4 weeks | Counterfactual change plans | Deterministic baseline-vs-candidate evaluation |
| 3 | 2–3 weeks | Business impact + RTO/RPO | Impact ranges with assumptions |
| 4 | 3–4 weeks | Recommendations + portfolio | Every recommendation evidence-linked and evaluated |
| 5 | 1–2 weeks | Scenario suites + evidence packets | Reproducible third-party packet |
| 6 | 2 weeks | Background jobs + scale | No request-blocking heavy analysis |
| 7 | 3–4 weeks | Auth/RBAC/multi-tenant | Two-tenant isolation proven |
| 8 | ongoing | Temporal, CI gate, discovery, probabilistic | Each advanced item has its own go/no-go |

Estimates assume one experienced full-stack engineer with review support. They are planning ranges, not commitments.

---

## 17. Risks and mitigations

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| Overlay semantics become a scripting language | Medium | High | Cap v1 to six operations; validate; no arbitrary code |
| Business impact numbers are over-trusted | High | High | Ranges, assumptions, “model-implied” labels, no false precision |
| Snapshot schema drifts and breaks replay | Medium | High | Version snapshots; golden replay tests; migration path |
| Domain modelling is too complex for users | Medium | Medium | Start with 3 domain kinds (region, provider, network) and templates |
| Performance degrades with graph size | Medium | Medium | Compiled graph, cache, background jobs, benchmarks |
| Multi-tenant retrofit is expensive | High | High | Do Phase 0 scoping now; design repository boundary before Phase 7 |
| Connector security incident | Low–Medium | High | Allowlist, read-only, timeouts, redaction, no credential storage |
| Recommendations look like guarantees | Medium | High | Link to evidence; show residual risk; label decision support |
| Scope creep into monitoring/CMDB | High | High | Explicit “what not to build”; identity statement |

---

## 18. Definition of done for the product direction

AFTERMATH is on the intended path when a new user can:

1. Model or import an estate and see its coverage and confidence.
2. Run a deterministic scenario and explain every affected component and operation.
3. Identify a single point of failure and understand why it is one.
4. Create a counterfactual change plan and see a quantified before/after.
5. Compare two plans by benefit, cost and residual risk.
6. Generate an evidence packet that a third party can reproduce.
7. Trust that historical results did not change when the model did.

If a proposed feature does not strengthen one of those seven outcomes, it is probably scope creep.

---

*Planning document only. No production code, schema or configuration was changed.*
