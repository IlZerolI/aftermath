# AFTERMATH — Product Evolution, Innovation & Engineering Analysis

> **Phase:** research, audit and planning. No production behaviour was changed to produce this document.
> **Repository audited:** `C:\Users\Zero\OneDrive\Desktop\PROJECTS\aftermath`
> **Audit date:** 8 December 2026
> **Verified baseline at audit time:** `39` backend tests passed (`pytest -q`); frontend production build passed (`npm run build`, with a >500 kB chunk warning).
> **Update, 10 December 2026:** the test suite was removed on request. The test numbers below record the audit state, not the current repository. See `docs/IMPLEMENTATION_STATUS.md` for current status.

---

## 0. Executive summary

AFTERMATH already has something most infrastructure-visibility tools do not: **a deterministic, explainable propagation engine with explicit requirement-group semantics**. That is the asset worth protecting.

It is currently positioned as a dependency graph plus a simulation dashboard. That positioning is too broad (it competes with discovery, CMDB, observability and chaos platforms) and too thin (it lacks the business, temporal and planning layers that make the answer to “what should we fix first?” credible).

The strongest defensible direction is:

> **AFTERMATH is a pre-incident resilience decision engine: a vendor-neutral digital twin of infrastructure and business services that answers counterfactual questions with reproducible, evidence-linked outputs — before anything is changed or failed in production.**

The core product loop should be:

`model → baseline → counterfactual change → propagation → business impact → ranked, quantified improvement → evidence packet`

Ten findings dominate this audit:

1. **The engine is the moat, but it is hidden.** Requirement groups (`ALL_REQUIRED`, `ANY_REQUIRED`, `OPTIONAL`, `CUSTOM_THRESHOLD`) are a genuinely good abstraction. They are under-explained in the UI and under-used by analysis.
2. **The model is richer than the analysis.** `fallback_exists`, `importance`, `criticality`, `slo_target`, `business_impact`, `cost_per_month`, `on_call_team`, `escalation`, tags and maintenance windows exist but most do not influence simulation, scoring or recommendations.
3. **There is no counterfactual planning.** Users can simulate failures against the real graph, but cannot create a hypothetical topology (“add a replica”, “move the backup to another region”, “split this shared dependency”), compare it to baseline, and discard it safely. This is the single largest product gap.
4. **Reproducibility is claimed more strongly than it is delivered.** Simulation results are stored with graph snapshots and a result hash, but **report generation re-runs resilience analysis against the current graph**, not the stored snapshot (`backend/app/services.py:277-329`). Historical reports can therefore mix simulation-time impact with present-day findings.
5. **Tenant isolation is incomplete.** `get_workspace()` returns the first workspace. Notes, status history, maintenance windows and webhooks are queried without workspace scoping. Webhooks have no `workspace_id` at all (`backend/app/models.py:390-399`). Webhook deletion raises an undefined `NotFound` (`backend/app/routers/system.py:211`), so it returns HTTP 500 instead of 404.
6. **The database connector is a promising wedge but not trustworthy yet.** It accepts an arbitrary connection URL, imports without validating the resulting graph, writes no provenance, and has no dry-run diff or stable external IDs (`backend/app/routers/integrations.py:142-294`). It can silently create an invalid or duplicated model.
7. **Business impact is a label, not a model.** A failed database becomes “SEVERE” because a critical operation is affected. There is no revenue/hour, users affected, regulatory exposure, RTO/RPO, recovery dependency, or confidence interval. Executives cannot prioritise from it.
8. **The interface is a flat 16-item navigation list** (`frontend/src/components/Layout.tsx`). It exposes every experiment as a peer of every core workflow. There is no global workspace/environment context; each page re-fetches `/workspace` and resets environment selection.
9. **Security is local-first, not product-grade.** There is an optional shared bearer token and in-memory rate limiting, but no users, roles, actor attribution in the audit log, scoped API tokens, CSRF/origin policy, or secret storage for connector credentials.
10. **The test suite protects the engine and core API well, but not the newest surfaces.** There are no tests for imports, notes, status history, maintenance windows, webhooks, reports against edited graphs, tenant isolation, or frontend workflows. The passing suite is real but narrower than the product surface.

The recommended first phase is deliberately unglamorous: **fix correctness, isolation and reproducibility, then build the counterfactual planning primitive**. Adding more dashboard pages before those foundations would increase surface area without increasing trust.

---

## 1. Audit scope and method

### 1.1 What was inspected

| Area | Files inspected |
|---|---|
| Application wiring | `backend/app/main.py`, `backend/app/config.py`, `backend/app/db.py` |
| Data model | `backend/app/models.py`, `backend/app/migrations.py`, `backend/app/schemas.py` |
| Engine | `backend/app/engine/graph.py`, `propagation.py`, `analysis.py`, `narrative.py` |
| Services/persistence | `backend/app/services.py`, `backend/app/seed.py` |
| API surface | `backend/app/routers/{system,infrastructure,simulations,reports,integrations,ai}.py` |
| Frontend | `frontend/src/App.tsx`, `Layout.tsx`, all pages, `components/`, `api.ts`, `types.ts`, `index.css`, Tailwind config |
| Tests | `backend/tests/{conftest,test_engine,test_analysis,test_api}.py`, frontend smoke test |
| Docs/config | `README.md`, `ARCHITECTURE.md`, `CONTRIBUTING.md`, `.env.example` |
| Build/runtime | Python venv, `requirements.txt`, `package.json`, Vite config |

### 1.2 Method

- Read the implementation before judging it; no feature was assumed from names or documentation.
- Traced actual dependency direction and propagation semantics end to end.
- Verified claims against code paths (for example, “reports are immutable” vs. `build_report_content`).
- Ran the existing checks rather than trusting prior summaries.
- Compared the product against adjacent categories (discovery, CMDB, observability, BIA, chaos, cloud resilience) to locate a defensible gap.

### 1.3 Limits of this audit

- No production-scale dataset was exercised; performance observations are structural, not benchmarked.
- The external connector was not tested against PostgreSQL/MySQL in this phase.
- No browser accessibility audit was run; accessibility findings are code-level.
- Competitive claims are based on public vendor documentation retrieved during this audit (sources in Appendix B); pricing and enterprise editions were not evaluated.

---

## 2. What AFTERMATH is today

### 2.1 Capability inventory

| Capability | State | Evidence / behaviour |
|---|---|---|
| Workspace and multiple environments | Working | One seeded workspace; production/staging/development environments |
| Component CRUD | Working | Name uniqueness per environment; type/status/criticality validation; tags; cost; on-call; SLO target fields |
| Directed dependencies | Working | `source -> target` means source depends on target; failures propagate target → source |
| Requirement groups and policies | Working, well tested | `ALL_REQUIRED`, `ANY_REQUIRED`, `OPTIONAL`, `CUSTOM_THRESHOLD` |
| Deterministic propagation | Working | Monotonic fixpoint, ordered evaluation, result hash |
| Recovery overrides | Working | Restoring a component re-evaluates dependents |
| Blast-radius ranking | Working | Simulates each infrastructure node independently |
| Single-point-of-failure detection | Working | Only reports components whose loss breaks an operation with no usable alternative |
| Resilience findings | Working | Missing redundancy, concentration, deep chains, cycles, unmodelled operations |
| Scenario CRUD and run history | Working | Immutable `SimulationRun` with graph snapshot and result hash |
| Simulation comparison | Working | Component/operation matrices, largest impact, graph-version warning |
| Reports and HTML export | Working, with a reproducibility defect | Stored report content is stable, but generation uses the current graph for resilience findings |
| Read-only SQL connector | Partially working | Test/preview/import by SELECT; no mapping UI, no provenance, no post-import validation |
| Optional AI explanation/proposal | Working, optional | Never computes impact; proposal requires explicit apply |
| Audit log | Partially working | Records actions but no actor, IP, correlation ID or before/after diff |
| Notes / status history / maintenance | Working but unscoped | Missing workspace checks |
| Webhooks | UI + storage only | No delivery worker, retries, signing or event emission; delete endpoint throws `NameError` |
| Themes | Accent presets only | Five accent colours via CSS variable; no light mode or full token system |
| Auth / RBAC | Not implemented | Optional shared bearer token; no users or roles |
| Multi-workspace | Schema only | `Workspace` model exists; API always selects the first workspace |
| Background jobs | Not implemented | Blast radius, SPOF and resilience analysis run synchronously in the request |
| Real-time | Not implemented | No WebSocket/SSE |
| CI/CD | Not present | No workflow files, no lint config, no Dockerfile |

### 2.2 The semantic model, precisely

- A **component** is a node: application, API, database, auth provider, network, DNS, storage, cloud region, external provider, queue, monitoring, business operation or custom.
- A **dependency** is a directed requirement edge. `Student Portal -> University Auth Service` means the portal requires auth.
- Edges sharing `(source_id, group_key)` form a **requirement group** evaluated with one policy. This is the key modelling abstraction: redundancy is not “two lines on a diagram”, it is an `ANY_REQUIRED` or `CUSTOM_THRESHOLD` group.
- A **business operation** is a sink node with criticality. It participates in propagation like any other node, which lets failures reach business language.
- A **scenario** is a set of initial states (`available`, `degraded`, `unavailable`).
- A **simulation run** stores the initial states, graph snapshot, engine version, result and result hash.

### 2.3 What the engine does well

1. **Explicit semantics instead of inferred edges.** Most tools draw a line and call it a dependency. AFTERMATH distinguishes “all required” from “any required”, which materially changes outcomes.
2. **Monotonic fixpoint.** States only worsen during propagation, so cycles terminate and results are stable.
3. **Ordered evaluation and canonical hashing.** Names/IDs are sorted; the result hash excludes timestamps and IDs. The same graph and scenario produce the same result.
4. **Explained propagation.** Each changed component carries a cause, policy, culprits, depth and path. This is the seed of the product’s trust story.
5. **Preserved alternatives.** When a redundant group survives, the result records which provider kept it available. This is exactly the evidence a resilience product should surface.
6. **Honest limitations.** Unknown statuses and maintenance are reported as assumptions; validation warnings are included in results.
7. **Separation of AI.** AI receives evidence and returns prose/proposals; it never mutates results. This is the right boundary.

---

## 3. Verified baseline

| Check | Command | Result |
|---|---|---|
| Backend tests | `./.venv/Scripts/python -m pytest -q` | Was `39 passed` (exit 0) at audit time. Removed since. |
| Frontend production build | `npm run build` | Passed (Vite chunk-size warning; largest chunk >500 kB) |
| Test distribution | `grep -c "^def test_"` | Was engine 16, analysis 5, API 18. Removed since. |
| Frontend automated tests | `npm test` (Vitest) | Was a smoke test only. Removed since. |

At audit time the suite covered propagation semantics, redundancy, cycles, determinism, recovery, graph validation, the acceptance outage flow, graph-edit immutability and report export. It did **not** cover the newest endpoints or isolation boundaries.

The suite no longer exists. Verification is now manual: backend import, a running server, endpoint smoke checks and `npm run build`. See `docs/IMPLEMENTATION_STATUS.md`.

---

## 4. What is partially implemented or overstated

### 4.1 “Reports never change after infrastructure edits”

The report stores `content` at creation, so an existing report’s JSON is stable. However, when a report is generated from an old run, `build_report_content()` loads the **current** components and dependencies and runs `resilience_analysis(graph)` on them (`backend/app/services.py:277-329`). The report can therefore contain:

- simulation-time propagation and impact, plus
- present-day resilience findings and recommendations,

with no warning that they come from different graph versions. This breaks the audit-grade reproducibility promise in `README.md` and `ARCHITECTURE.md`.

**Fix direction:** every analysis must be reconstructable from `run.graph_snapshot` (plus the stored result). If that is impossible, label the section “current model, not simulation-time model”.

### 4.2 “Import provenance”

`Component.metadata_json` exists and the component detail page displays it, but the database importer never writes it (`backend/app/routers/integrations.py:142-294`). Imported rows therefore show the seeded `{"demo": true}` metadata or nothing. There is no source table, query hash, import batch, source row identifier or timestamp.

### 4.3 “Webhooks / automation”

The UI and CRUD endpoints exist, but:

- `Webhook` has no `workspace_id` (`backend/app/models.py:390-399`).
- `list_webhooks` returns every webhook globally (`system.py:190-193`).
- No code emits events, signs payloads, retries, records delivery attempts or disables failing endpoints.
- `delete_webhook` raises `NotFound`, which is not imported in `system.py` (imports at lines 1-17; use at line 211), producing a 500.

This is currently a settings screen, not an automation capability.

### 4.4 “Business impact”

`business_impact` is a free-text 120-character field. `slo_target` is stored but never used in simulation, scoring or reports. Impact classification is a rule over operation counts and criticality in `classify_impact()` (`backend/app/engine/propagation.py`), not a business-impact model. There is no RTO/RPO, revenue exposure, user reach, regulatory category, recovery dependency or confidence.

### 4.5 “Themes”

Only `--accent-rgb` changes (`frontend/src/lib/theme.ts`). Surfaces, text, borders and semantic colours are hardcoded Tailwind hex values (`frontend/tailwind.config.js`) and `color-scheme: dark` is fixed (`frontend/src/index.css`). There is no light mode, high-contrast mode or token contract.

### 4.6 “Historical timeline”

There is a status-change history table and a list in component detail, but no timeline of graph changes, no diff between graph versions, and no event correlation. Topology diff compares two simulation snapshots only.

---

## 5. Defects and risks

Severity here means product risk, not CVSS.

### 5.1 Correctness and reliability

| ID | Severity | Finding | Evidence | Impact |
|---|---|---|---|---|
| C1 | P0 | `NotFound` used but not imported in `system.py`; webhook delete returns 500 | `backend/app/routers/system.py:211` | Broken admin action; error handler bypass |
| C2 | P0 | Report/resilience findings computed from current graph, not run snapshot | `backend/app/services.py:277-329` | Historical reports can contradict the simulation they describe |
| C3 | P0 | Importer does not validate the resulting graph | `backend/app/routers/integrations.py` import path ends at `db.commit()` (line 282) with no `validate_graph` | Can persist conflicting group policies, unreachable thresholds, cycles and cross-environment references |
| C4 | P1 | Environment dependency count counts all workspace dependencies | `backend/app/routers/system.py:62-64` | Every environment shows the same dependency count |
| C5 | P1 | Import has no transaction boundary around per-row work and no dry-run diff | `integrations.py:142-294` | Partial imports, silent overwrites, no review before mutation |
| C6 | P1 | `current_version()` queries `sqlite_master` | `backend/app/migrations.py` | Migration status breaks on PostgreSQL |
| C7 | P1 | Non-SQLite column migrations swallow every exception | `migrations.py` `_component_operations`, `_component_cost` | Schema drift goes unnoticed |
| C8 | P2 | `longest_dependency_depth()` is recursive and only memoizes non-SCC nodes | `engine/graph.py` | Recursion limit / repeated work on large graphs |
| C9 | P2 | Blast radius and SPOF re-simulate every node on every request | `engine/analysis.py`, `routers/simulations.py` | Synchronous latency grows with graph size; no caching by graph version |
| C10 | P2 | `workspace_overview` and several list endpoints have no pagination | `system.py`, `infrastructure.py` | Degrades with large estates |
| C11 | P2 | In-memory rate limiter resets per process and is bypassable with multiple workers | `main.py` | Inconsistent protection |
| C12 | P2 | Frontend has no error boundary; a render error blanks the app | `frontend/src` | Poor failure containment |

### 5.2 Tenant isolation and authorization

| ID | Severity | Finding | Evidence |
|---|---|---|---|
| S1 | P0 | Webhooks are global; no `workspace_id` | `models.py:390-399`; `system.py:190-204` |
| S2 | P0 | Notes are listed/created without workspace checks | `infrastructure.py` note endpoints |
| S3 | P0 | Status history is listed without workspace checks | `infrastructure.py:499-506` |
| S4 | P0 | Maintenance windows are listed/deleted without workspace checks | `infrastructure.py:446-496` |
| S5 | P0 | `get_workspace()` always returns the first workspace | `services.py` |
| S6 | P1 | No users, roles, memberships or scoped tokens | `config.py`, `main.py` |
| S7 | P1 | Audit records have no actor, IP, user agent or request ID | `models.py` `AuditRecord` |
| S8 | P1 | Connector accepts arbitrary database URLs from the browser | `integrations.py` request model |
| S9 | P1 | Connector credentials are sent in request bodies and may appear in error text/logs | `integrations.py` |
| S10 | P2 | CORS origins are configurable, but no origin/CSRF check on mutations | `main.py` |

**Important nuance:** the product currently runs in local, single-workspace mode. These are not exploited in the demo. They become release blockers the moment a second workspace, hosted deployment or shared instance exists.

### 5.3 Data and model integrity

| ID | Severity | Finding |
|---|---|---|
| D1 | P0 | Import can create a graph that bypasses `_validate_new_edge()` and `validate_graph()` |
| D2 | P1 | Components are matched by name only; renames create duplicates and dependency rewrites are lossy |
| D3 | P1 | No stable external ID or source-system key on components/dependencies |
| D4 | P1 | `fallback_exists` is stored but not used by the engine |
| D5 | P1 | `importance`, `slo_target`, `business_impact`, `cost_per_month`, `on_call_team`, `escalation` do not affect analysis |
| D6 | P2 | Maintenance windows are not fed into the engine; `maintenance` status is always treated as unavailable regardless of window time |
| D7 | P2 | No failure-domain or shared-fate model; two components are correlated only if an explicit dependency path exists |
| D8 | P2 | No graph version history independent of simulation runs |
| D9 | P2 | No dependency confidence/provenance (manual, imported, inferred) |

### 5.4 Configuration and documentation drift

| ID | Severity | Finding |
|---|---|---|
| X1 | P1 | `.env.example` documents variables the code does not read: `AFTERMATH_AUTH_MODE`, `AFTERMATH_RATE_LIMIT_PER_MINUTE`, `AFTERMATH_SEED_DEMO_DATA` |
| X2 | P1 | Code reads `AFTERMATH_API_TOKEN` and `AFTERMATH_RATE_LIMIT`, which are absent from `.env.example` |
| X3 | P2 | `README.md` quick start does not mention the optional API token, CORS or connector security |
| X4 | P2 | No Python dependency lockfile, no lint/format config, no CI workflow, no container definition |
| X5 | P2 | `ARCHITECTURE.md` describes intended behaviour but not the known reproducibility and isolation constraints |

### 5.5 Engine modelling limits (not bugs, but product limits)

1. **No time.** States are instantaneous. There is no duration, detection time, failover time, restore time or RTO breach calculation.
2. **No probability.** A component is available, degraded or unavailable. There is no likelihood, no correlated failure, no uncertainty interval.
3. **No capacity.** An `ANY_REQUIRED` group with one survivor is treated as available even if that survivor cannot carry the load.
4. **No recovery chain.** A backup that depends on the same region as the primary is modelled as a dependency, but restore ordering and restore prerequisites are not.
5. **No partial dependency.** A service that can run read-only for 30 minutes is either available or not.
6. **No shared fate.** Co-location, same account, same provider, same certificate, same DNS zone and same network path are not first-class.
7. **Determinism is input-deterministic, not explanation-complete.** The result hash is stable, but the *why* is assembled from a single chosen cause per component; multiple simultaneous causes are not separately enumerated.

These limits do not invalidate the engine. They define the roadmap.

---

## 6. Architecture assessment

### 6.1 Strengths

- **Clean monolith.** A FastAPI backend and React SPA is the right shape for this scope. No microservices are justified.
- **Pure-ish engine.** `engine/` depends on dataclasses, not SQLAlchemy. This is the correct boundary and should be preserved.
- **Snapshot persistence.** `SimulationRun.graph_snapshot` is the right primitive for reproducibility.
- **Validation at the graph boundary.** `validate_graph()` catches self-dependencies, duplicates, conflicting policies, unreachable thresholds and cycles.
- **Frontend primitives.** `ui.tsx`, `api.ts`, `types.ts` and `format.ts` provide a consistent base.
- **Seed realism.** The Northfield University model is genuinely useful: redundant databases, a single IdP, a payment provider, a network gateway and business operations.

### 6.2 Weaknesses

| Area | Weakness | Consequence |
|---|---|---|
| Service layer | Routers contain business logic (import, validation, reporting) | Hard to test, reuse or move to background jobs |
| Graph loading | Rebuilt from ORM on every request; no compiled graph cache | Repeated cost across analysis endpoints |
| Analysis | Eager per-node simulation inside request handlers | Latency and no progress reporting |
| Persistence | JSON blobs hold results, snapshots and findings | Queryability and schema evolution are limited |
| Migrations | Hand-rolled; SQLite-first; some swallowed errors | Unsafe for Postgres and production upgrades |
| API | Mixed `/api/...` resources and ad-hoc request models | Inconsistent contracts and validation |
| Frontend state | Each page fetches workspace independently | Environment drift and duplicated requests |
| Frontend routing | 16 flat routes | No information hierarchy |
| Testing | Backend-heavy; no contract tests; minimal frontend tests | Regressions in integrations/admin surfaces |
| Observability | Logging only; no metrics/tracing/health detail | Hard to operate |

### 6.3 What should be redesigned vs. preserved

**Preserve**
- Requirement-group semantics and propagation rules.
- Result hash and graph snapshot concept.
- Business-operation-as-sink modelling.
- AI boundary (advisory only).
- Seeded demonstration estate.

**Refactor**
- Report/AI analysis to use snapshots.
- Import into a service with validation, diff, provenance and transactionality.
- Workspace scoping into a dependency or repository layer.
- Frontend into a shell with global workspace/environment state.

**Add**
- Counterfactual overlays.
- Failure domains.
- Business service/impact model.
- Scenario library and stress testing.
- Background analysis jobs.
- Auth/RBAC and actor-attributed audit.

**Do not add**
- A live monitoring agent platform.
- A general-purpose CMDB.
- A chaos execution engine that touches production.
- An LLM-first architecture.

---

## 7. Product critique

### 7.1 What is genuinely differentiated

1. **Requirement-policy semantics.** “Two databases” is not resilience; “an `ANY_REQUIRED` group with two independently available providers” is. This is a stronger model than most topology diagrams.
2. **Deterministic, reproducible counterfactuals.** Most tools show what is happening; AFTERMATH can show what *would* happen, identically, twice.
3. **Business operations as first-class nodes.** Failures terminate in “Student login” and “Tuition payment”, not just “database down”.
4. **Preserved-alternative evidence.** The engine records why something *did not* fail. That is rare and valuable.
5. **Honest assumptions.** Unknown statuses and validation warnings are surfaced instead of hidden.

### 7.2 What is commodity

- Graph visualisation.
- Component CRUD and tags.
- Blast-radius counts without business context.
- Generic “add redundancy” recommendations.
- Status pages and maintenance lists.
- A settings page with webhooks that do not fire.

### 7.3 What is fragile

- “SEVERE” classifications from a small rule set.
- An exposure score with hand-picked weights (`operations*10 + critical_operations*15 + affected*2 + critical_affected*4 + max_depth`).
- Reports that mix graph versions.
- Imported models that can be invalid.
- A product that claims multi-environment support while the API assumes one workspace.

### 7.4 The core unmet job

The job is not “show me my dependencies”. Existing discovery tools do that.

The job is:

> “I am about to change, buy, migrate or defend something. Tell me what breaks, what it costs the business, what the cheapest effective fix is, and prove it in a way I can defend to an auditor or an executive.”

That job requires **counterfactual planning**, **business translation** and **evidence**, not more graph pages.

---

## 8. Competitive landscape

### 8.1 Categories and representative products

| Category | Products | What they do well | What they do not solve for AFTERMATH’s user |
|---|---|---|---|
| Application dependency mapping / discovery | Faddom, BMC Helix Discovery, ServiceNow ITOM Service Mapping, Device42, Virima | Agentless discovery, continuous maps, CMDB integration, business-application grouping | They describe the estate; they do not deterministically answer “what if we add a replica and remove this shared region?” with a reproducible counterfactual |
| Observability / service maps | Dynatrace, Datadog, Splunk Observability, New Relic | Live topology from telemetry, traces, impact during incidents | They require the incident or the traffic; pre-change planning is secondary |
| ITSM / CMDB / BIA | ServiceNow CSDM + BCM, BMC Helix, Fusion Risk Management, Castellan, ResiPlan, MAPSI | BIA questionnaires, RTO/RPO calculation, recovery tiers, plan management, regulatory workflows | BIA is largely document- and questionnaire-driven; it uses a CMDB dependency tree but rarely simulates cascading failure deterministically against a change |
| Cloud resilience assessment | AWS Resilience Hub, Azure Advisor/Chaos Studio, Google Cloud Architecture Framework | Policy-based resilience assessment, RTO/RPO targets, recovery testing, cloud-native discovery | Scoped to one cloud; opinionated to provider services; not vendor-neutral across on-prem, SaaS and third parties |
| Chaos engineering | Gremlin, AWS Fault Injection Service, Chaos Mesh, LitmusChaos | Real fault injection, safeguards, rollback, production validation | Requires a real environment and real risk; cannot cheaply explore dozens of hypothetical designs or answer pre-implementation questions |
| DR / continuity planning | Cutover, Fusion, Castellan, ServiceNow BCM | Runbooks, recovery orchestration, exercises, business continuity governance | Strong on execution and governance; weaker on deterministic dependency semantics and engineering-grade counterfactuals |
| Diagramming / architecture | Lucidchart, draw.io, Miro | Fast, flexible, collaborative diagrams | No simulation, no validation, no reproducibility |

### 8.2 What is common in the market

- Discovery from network traffic, cloud APIs or agents.
- A CMDB or graph store.
- Service/application grouping.
- Impact views during incidents.
- RTO/RPO questionnaires.
- Runbooks and exercise management.
- Dashboarding and reporting.

### 8.3 Where the real gap is

The market is crowded at both ends:

- **Discovery-first** tools know what exists but do not plan.
- **Chaos-first** tools test what exists but cannot explore what does not exist yet.
- **BIA-first** tools capture what the business says but do not compute cascades.
- **Cloud-first** tools assess one provider’s workloads but not a heterogeneous estate.

The gap is a **vendor-neutral, model-based, deterministic planning layer** that sits above discovery and below chaos/execution:

- It can be populated manually, from a database, or later from discovery.
- It models technical and business dependencies with explicit requirements.
- It evaluates hypothetical changes safely, before they exist.
- It explains and quantifies the difference.
- It produces an evidence packet that survives scrutiny.

### 8.4 What AFTERMATH should avoid duplicating

- Agent/agentless discovery at scale.
- Live telemetry ingestion and alerting.
- Incident response, on-call and paging.
- Ticketing and change-management workflow.
- Production fault injection.
- A general-purpose CMDB.
- A diagramming tool.
- An LLM chat interface as the primary UX.

### 8.5 Defensible identity

> **AFTERMATH — the counterfactual resilience planner.**
> Model the estate, prove what breaks, test the fix before you fund it.

Supporting proof points:

1. **Requirement semantics**, not just edges.
2. **Reproducible results** (graph snapshot + engine version + hash).
3. **Counterfactual overlays** that never mutate the production model.
4. **Business-impact ledger** with explicit assumptions.
5. **Evidence-linked recommendations**, not generic advice.

This identity is narrow enough to defend and broad enough to grow.

---

## 9. Product direction

### 9.1 Principles

1. **Deterministic core, optional intelligence.** AI can explain, summarise and draft. It must never be the source of a number.
2. **Every number is traceable.** Each score decomposes into factors; each factor links to graph evidence.
3. **Separate model, scenario and change.** The baseline model, a failure scenario and a proposed change are different objects.
4. **Make uncertainty explicit.** Unknown status, inferred dependency, missing data and heuristic ranking must be labelled.
5. **Plan before you act.** No destructive execution. The product is an analysis and planning environment.
6. **Business language at the edge, engineering rigour underneath.**
7. **Small, legible model > large, stale model.** Model debt is a first-class metric.

### 9.2 Personas and jobs

| Persona | Job to be done | What they need |
|---|---|---|
| SRE / platform engineer | “What breaks if this fails, and what should we fix first?” | Blast radius, SPOF, propagation evidence, concrete fix options |
| Architecture lead | “Is this design resilient enough for the target?” | Counterfactual designs, before/after comparison, quantified delta |
| Risk / continuity manager | “Can we defend our recovery posture?” | Business impact, RTO/RPO gaps, evidence, assumptions, export |
| Engineering manager | “Where should we spend the next sprint?” | Ranked improvements, effort/impact, cost context |
| Auditor / regulator | “Show me why you believe this.” | Reproducible run, graph version, result hash, assumptions, scope |

### 9.3 The core loop (target UX)

1. **Model** — import or build components, dependencies, requirement groups, business operations and failure domains.
2. **Establish baseline** — validate, record model debt, run single-failure sweep.
3. **Ask a question** — “What if the primary database fails?” or “What if we add a replica in region B?”
4. **Evaluate** — deterministic propagation, business impact, recovery feasibility, confidence.
5. **Compare** — baseline vs. proposed change; affected operations, depth, SPOF count, cost, risk delta.
6. **Decide** — ranked options with evidence and assumptions.
7. **Package** — reproducible report with graph snapshot, engine version, hash, scope and limitations.

### 9.4 Differentiation pillars

| Pillar | What it means | Why it wins |
|---|---|---|
| Counterfactual planning | Hypothetical graph overlays, not just failures | Answers “should we build this?” before spending |
| Requirement semantics | Policies, thresholds, preserved alternatives | Models real redundancy correctly |
| Business impact ledger | Operations, revenue/users, RTO/RPO, assumptions | Makes engineering risk legible to the business |
| Evidence-grade reproducibility | Snapshot + engine version + hash + assumptions | Survives audit and post-incident review |
| Model debt | Confidence, provenance, staleness, coverage | Prevents false confidence in a stale model |
| Budgeted optimisation | Best improvement per unit of cost/effort | Turns analysis into a plan |

---

## 10. Innovation proposals

Each proposal uses the same rubric: problem, value, technical approach, differentiation, difficulty (S/M/L/XL), and verdict.

### I1. Counterfactual planning overlay — **P0/P1, build first**

**Problem.** Users can only simulate failures against the live model. They cannot safely test a proposed change (“add a read replica”, “split the shared DNS”, “move backups to another provider”) and compare it to baseline.

**Value.** This is the product’s missing verb. It converts a diagnostic tool into a planning tool and directly answers “how much improvement would this provide?”.

**Technical approach.**
- Introduce `GraphOverlay` / `ChangePlan`: a declarative, versioned set of operations (`add_component`, `update_component`, `remove_component`, `add_dependency`, `update_dependency`, `remove_dependency`, `add_failure_domain`, `set_status`).
- Compile `baseline_graph + overlay` in memory into a candidate graph; never persist the candidate as the real model.
- Run the same deterministic engine and the same scenario set against both graphs.
- Produce a structured diff: affected operations delta, failed/degraded delta, SPOF delta, depth delta, cost delta, new assumptions, validation warnings.
- Store the overlay, its graph hash, baseline hash and comparison result.

**Differentiation.** Chaos tools need a real environment; discovery tools do not plan; BIA tools do not compute cascades. A safe, in-memory counterfactual is a clear gap.

**Difficulty.** M (engine mostly supports it; the work is overlay compilation, API, diff and UI).

**Verdict.** Build. This should be the next major feature after P0 remediation.

---

### I2. Failure-domain and shared-fate modelling — **P1**

**Problem.** The engine only correlates components through explicit dependency paths. Two components can share a region, account, network path, certificate, DNS zone or vendor and fail together, but the model cannot express that.

**Value.** Prevents the classic false reassurance: “we have two replicas” when both live in the same rack, account or region.

**Technical approach.**
- Add `FailureDomain` (id, name, kind, provider, scope) and membership (`component_id`, `domain_id`, `role`).
- Add domain-level failure scenarios: fail a domain, not just a component.
- In propagation, a domain failure sets every member to `unavailable` (or `degraded` by policy).
- Add dependency-level `independence` metadata: `independent`, `same_domain`, `unknown`.
- Detect “redundant but correlated” groups: `ANY_REQUIRED` providers that share a failure domain.
- Surface a `shared_fate` finding with the common domain as evidence.

**Differentiation.** Most tools show logical redundancy; few test physical/provider correlation in a deterministic planner.

**Difficulty.** M.

**Verdict.** Build after I1; it makes I1’s comparisons honest.

---

### I3. Business service and impact ledger — **P1**

**Problem.** “SEVERE” is a rule, not a business consequence. There is no model of revenue, users, RTO/RPO, contractual or regulatory impact.

**Value.** Makes prioritisation defensible and connects engineering work to business outcomes.

**Technical approach.**
- Add `BusinessService` (name, owner, tier, description) and link business operations to services.
- Add impact attributes on operations/services: `revenue_per_hour`, `users_affected`, `regulatory`, `contractual`, `reputation`, `rto_minutes`, `rpo_minutes`, `recovery_tier`.
- Extend simulation output with a `business_impact` block: affected services, estimated exposure range, RTO breach candidates, confidence and assumptions.
- Never present a single false-precise number; use ranges and label estimates.
- Add “impact drivers” decomposition so users can see which operation/service drove the result.

**Differentiation.** BIA tools capture this in documents; AFTERMATH can compute it from a cascade.

**Difficulty.** M–L (model + aggregation + UI; no need for financial forecasting).

**Verdict.** Build. This is the bridge from engineering to executive value.

---

### I4. Decomposed resilience score — **P1**

**Problem.** The current exposure formula is a hand-weighted heuristic. It is transparent but not a resilience score, and it is easy to misread.

**Value.** A single comparable metric is useful for tracking improvement — if it decomposes and states its assumptions.

**Technical approach.**
- Define a score with named dimensions: `coverage` (modelled vs. unmodelled), `redundancy`, `concentration`, `propagation depth`, `business exposure`, `recovery readiness`, `model confidence`.
- Normalise each dimension to 0–100 with documented formulas.
- Publish the weights and allow scenario-specific overrides.
- Always show the decomposition and the “what would change this score” explanation.
- Version the scoring model; store its version with the result.

**Differentiation.** Most products hide a composite score. AFTERMATH can make it auditable.

**Difficulty.** S–M.

**Verdict.** Build, but only after I1/I3 so the score reflects real planning dimensions.

---

### I5. Model debt and dependency confidence — **P1**

**Problem.** A simulation is only as good as the model. Users cannot see what is missing, stale, manually asserted or inferred.

**Value.** Prevents false confidence and gives a concrete cleanup queue. This is a trust feature, not a cosmetic one.

**Technical approach.**
- Add `source` (`manual`, `import`, `ai_proposal`, `discovery`), `confidence` (`confirmed`, `reported`, `inferred`, `unknown`), `last_verified_at`, `external_id`.
- Compute `model_debt` findings: unmodelled operations, leaf components, unknown statuses, dependencies without provenance, stale imports, single-provider groups, components with no owner.
- Show coverage: “% of components with verified dependencies”, “% of operations with a modelled path”.
- Gate strong claims in reports when confidence is low.

**Differentiation.** Competitors show a map; few show how much to trust it.

**Difficulty.** S–M.

**Verdict.** Build early; it strengthens every other feature.

---

### I6. Change-impact gate for CI/CD — **P2**

**Problem.** Architecture changes are reviewed in pull requests with diagrams and opinions, not simulations.

**Value.** A repeatable, machine-readable risk verdict before deployment.

**Technical approach.**
- Export a graph overlay from IaC (later) or accept a JSON change plan.
- CI calls `POST /api/change-plans/{id}/evaluate` with a baseline snapshot and a scenario suite.
- Return a deterministic verdict: new SPOFs, new critical-operation exposure, removed redundancy, validation errors.
- Policy thresholds decide pass/warn/fail; the result is signed by graph hash + engine version.
- Never deploys; only evaluates.

**Differentiation.** Ties resilience planning to engineering workflow without production chaos.

**Difficulty.** L (CI integration, stable schema, policy config).

**Verdict.** P2, after I1 and a stable overlay schema.

---

### I7. Recovery-aware and temporal simulation — **P2**

**Problem.** The engine says what fails, not how long recovery takes or whether recovery is possible.

**Value.** RTO/RPO are the language of continuity and SLAs. A failure that lasts 5 minutes and one that lasts 5 hours are not the same risk.

**Technical approach.**
- Add `recovery` metadata per component: `mttr_minutes`, `failover_minutes`, `restore_depends_on`, `backup_frequency`, `rpo_minutes`.
- Add a time-stepped mode: at `t=0` fail; at `t+detect` mark degraded; at `t+failover` re-evaluate; at `t+restore` recover.
- Compute `time_to_business_impact`, `rto_breach` and `recovery_critical_path`.
- Model restore dependencies explicitly (backup requires region, identity, key management).
- Keep the default instantaneous mode for fast comparisons.

**Differentiation.** Most dependency tools are static; most BIA tools are questionnaire-based. A deterministic temporal cascade is rare.

**Difficulty.** L.

**Verdict.** P2, but design the data model now so it is not a rewrite later.

---

### I8. Budgeted resilience optimisation — **P2**

**Problem.** Recommendations are textual and unranked by cost or effort.

**Value.** Answers “what should we fix first?” with options, not advice.

**Technical approach.**
- Represent candidate improvements as overlays with `estimated_cost`, `effort`, `lead_time`, `risk`.
- Evaluate each candidate against a scenario suite.
- Compute benefit: reduction in critical-operation exposure, SPOF count, max depth, RTO breach.
- Solve a simple knapsack/greedy portfolio under a budget; show the efficient frontier.
- Always show which scenarios drove the benefit and which did not improve.

**Differentiation.** Turns analysis into a funded plan.

**Difficulty.** L.

**Verdict.** P2, after I1/I3/I4.

---

### I9. Probabilistic stress testing — **P3**

**Problem.** Real failures are correlated and uncertain. A single deterministic scenario can create false confidence.

**Value.** Explores many failure combinations and reports distributions, not one outcome.

**Technical approach.**
- Assign explicit priors (or ranges) to component failure and correlation within failure domains.
- Monte Carlo sample failure sets; run the deterministic engine for each sample.
- Report percentiles, worst-case, most frequent critical paths and sensitivity.
- Keep every sample reproducible with a seed.
- Never present the output as a real probability unless priors are calibrated; label it “model-implied”.

**Differentiation.** Deterministic core plus explicit uncertainty is more credible than an opaque AI risk score.

**Difficulty.** L–XL (calibration, performance, statistics).

**Verdict.** P3 research; do not ship until priors can be honestly sourced.

---

### I10. Discovery-assisted model building — **P3**

**Problem.** Manual modelling is the adoption bottleneck. The current SQL connector is a start but not discovery.

**Value.** Faster time-to-value and fresher models.

**Technical approach.**
- Read-only connectors for Kubernetes, cloud inventory, IaC and APM/trace data.
- Propose components and dependencies with confidence and provenance; never auto-merge silently.
- Human review queue with accept/reject and diff.
- Stable external IDs to survive renames.
- Continuous drift detection.

**Differentiation.** Not “another discovery tool”; discovery feeds a planning engine.

**Difficulty.** XL (connector surface, credentials, normalization, review UX).

**Verdict.** P3; start with one high-value source (Kubernetes or Terraform) only after the import pipeline is trustworthy.

---

### I11. Scenario library and failure taxonomy — **P1**

**Problem.** Users must invent scenarios; coverage is ad hoc.

**Value.** Ensures the model is tested against standard failure classes and makes comparisons consistent.

**Technical approach.**
- Curated templates: single component, shared dependency, AZ/region, provider outage, identity outage, DNS, certificate expiry, network partition, data-store loss, queue backlog, control-plane failure.
- Generate scenarios from graph structure (every SPOF, every single-provider group, every high-concentration node).
- “Run suite” produces a coverage report and a ranked weakness list.

**Differentiation.** Systematic coverage instead of one-off demos.

**Difficulty.** S–M.

**Verdict.** Build alongside I1.

---

### I12. Incident replay and calibration — **P2/P3**

**Problem.** The model is never validated against reality.

**Value.** Calibration is the difference between a plausible diagram and a trusted model.

**Technical approach.**
- Import an incident timeline (start, detection, mitigation, recovery, affected services).
- Replay the actual failure set and compare predicted vs. observed propagation.
- Record false positives/negatives and update confidence.
- Do not auto-edit the graph; propose corrections for review.

**Differentiation.** A learning loop that most static planners lack.

**Difficulty.** L.

**Verdict.** P3, after temporal simulation and provenance exist.

---

### I13. Topology drift and change history — **P2**

**Problem.** The model drifts from reality; topology diff only compares two simulation snapshots.

**Value.** Keeps the digital twin honest and shows what changed between assessments.

**Technical approach.**
- Persist a `GraphSnapshot` on every meaningful model change, not only on simulation.
- Diff snapshots: components, edges, policies, statuses, domains.
- Show drift between last verified model and current model/import.
- Alert when drift invalidates a previous conclusion.

**Differentiation.** Makes “model freshness” operational.

**Difficulty.** M.

**Verdict.** P2.

---

### I14. Evidence packets and decision records — **P1**

**Problem.** Reports are narrative; they do not package the decision, assumptions, alternatives and reproducibility proof.

**Value.** Auditability and executive defensibility.

**Technical approach.**
- Extend reports with: scope, graph hash, engine version, scenario suite, assumptions, confidence, alternatives considered, decision and owner.
- Include a machine-readable JSON appendix and a human-readable HTML/PDF.
- Sign or hash the packet; store the exact inputs needed to reproduce.
- Compare “decision record” vs. later incidents.

**Differentiation.** Governance-grade output without a GRC suite.

**Difficulty.** S–M.

**Verdict.** Build with I1/I3.

---

## 11. Recommended simulation architecture

### 11.1 Layered model

```
┌─────────────────────────────────────────────────────────────┐
│ Decision layer: change plans, budgets, evidence packets     │
├─────────────────────────────────────────────────────────────┤
│ Business layer: services, operations, RTO/RPO, impact       │
├─────────────────────────────────────────────────────────────┤
│ Resilience layer: failure domains, recovery, confidence     │
├─────────────────────────────────────────────────────────────┤
│ Topology layer: components, requirement groups, environments│
├─────────────────────────────────────────────────────────────┤
│ Deterministic engine: compile → propagate → explain → hash  │
└─────────────────────────────────────────────────────────────┘
```

### 11.2 Simulation semantics v2

The current semantics should remain the default, with additive extensions:

| Concept | Current | Proposed |
|---|---|---|
| Component state | available / degraded / unavailable | same, plus optional `capacity` and `mode` |
| Dependency | policy + threshold | same, plus `independence` and `confidence` |
| Failure source | component or initial state | component, domain, or correlated failure set |
| Time | instantaneous | optional discrete phases (detect, failover, restore) |
| Redundancy | group policy | policy + domain independence + spare capacity |
| Impact | rule classification | decomposed business exposure with ranges |
| Evidence | cause and path | cause set, alternative providers, assumptions, confidence |
| Result identity | graph version + result hash | + engine version + scenario suite + overlay hash + scoring version |

### 11.3 Determinism contract

A result is reproducible if and only if the following are stored together:

1. Canonical graph snapshot (nodes, edges, policies, thresholds, domains, statuses, metadata that affects semantics).
2. Initial states and scenario definitions.
3. Engine version and scoring-model version.
4. Overlay/change-plan definition, if any.
5. Result hash over a canonical payload that excludes timestamps and IDs.
6. Assumptions and validation warnings.

**Rule:** any analysis section that cannot be reproduced from these inputs must be labelled “current model” and must not be mixed into a historical result.

### 11.4 Engine compilation

Introduce a `CompiledGraph` step:

- Validate once.
- Build adjacency in both directions.
- Precompute requirement groups, SCCs, topological order of the condensation, and stable evaluation order.
- Cache by canonical graph hash.
- Keep the engine pure: `simulate(compiled, scenario) -> result`.

This removes repeated graph building from blast-radius and SPOF sweeps, and enables background execution.

### 11.5 Counterfactual evaluation

```
baseline = compile(baseline_snapshot)
candidate = compile(apply_overlay(baseline_snapshot, overlay))
for scenario in scenario_suite:
    before = simulate(baseline, scenario)
    after = simulate(candidate, scenario)
    record delta(before, after)
rank(candidates by benefit / cost)
```

The candidate is never written to the production graph. A change plan is a first-class object with its own lifecycle: `draft → evaluated → accepted/rejected → archived`.

### 11.6 Scoring and uncertainty

- Keep the existing transparent exposure factors as a **ranking heuristic**, clearly labelled.
- Add a separate `ResilienceScore` with named dimensions and published weights.
- Attach `confidence` to every dependency and `coverage` to every analysis.
- Use ranges, not point estimates, for business exposure.
- Never call a heuristic a probability.

### 11.7 Performance strategy

| Problem | Strategy |
|---|---|
| Per-node simulation sweeps | Compile once; run in one pass over nodes; cache by graph hash |
| Large graphs | Background job + progress; incremental invalidation |
| Expensive suites | Batch scenarios; parallelise pure simulation across workers later |
| Request timeouts | Job status API with partial results |
| Frontend latency | Cache analysis by graph version; stream job progress via SSE later |

### 11.8 API shape (target)

```
GET    /api/workspaces
POST   /api/workspaces
GET    /api/workspaces/{id}/environments
GET    /api/environments/{id}/graph
POST   /api/environments/{id}/snapshots
POST   /api/environments/{id}/scenarios
POST   /api/environments/{id}/scenario-suites
POST   /api/scenarios/{id}/runs
POST   /api/change-plans
POST   /api/change-plans/{id}/evaluate
GET    /api/change-plans/{id}/comparison
GET    /api/analysis/{run_id}/evidence
POST   /api/reports
GET    /api/reports/{id}/export
```

Compatibility: keep the current `/api/*` endpoints during migration; add `/api/v2` only if contracts must break.

---

## 12. Recommended user experience

### 12.1 Information architecture

Replace the flat 16-item sidebar with five areas:

1. **Assess** — Overview, Infrastructure, Topology, Resilience, Blast radius.
2. **Simulate** — Scenarios, Scenario library, Runs, Compare.
3. **Plan** — Change plans, What-if, Optimiser, Business impact.
4. **Report** — Reports, Evidence packets, Audit.
5. **Admin** — Environments, Imports, Webhooks, Settings.

Within each area, a secondary tab row. Keep a global **workspace + environment selector** in the top bar, persisted in the URL and local storage.

### 12.2 Core workflows

**Workflow A — “What breaks?”**
1. Select environment.
2. Pick a component or domain.
3. Run failure (single or suite).
4. See propagation paths, affected operations, preserved alternatives, assumptions.
5. Save as evidence or open in a change plan.

**Workflow B — “What should we fix?”**
1. Open resilience findings.
2. Select a finding.
3. Generate candidate overlays (“add independent provider”, “split domain”, “remove single provider”).
4. Evaluate candidates against the scenario suite.
5. Compare benefit, cost, effort and residual risk.
6. Accept a plan and generate an evidence packet.

**Workflow C — “Is this design safe?”**
1. Create a change plan from a baseline snapshot.
2. Add/remove components and edges, set policies, assign domains.
3. Validate the candidate graph.
4. Run the suite; compare to baseline.
5. Review new SPOFs, removed redundancy and business exposure.
6. Export a decision record.

### 12.3 Graph UX

- Cluster by environment, layer, failure domain or business service.
- Label edges with policy and group, not just an arrow.
- Toggle “show only critical path”, “show shared fate”, “show unmodelled”.
- Animate or highlight propagation order; keep a static path list for accessibility.
- Use shape + icon + label, not colour alone, for status.
- Provide a table fallback for every graph view.
- Show a legend that explains requirement policies in plain language.

### 12.4 Explainability UX

Every number should have a “why” affordance:

- Impact classification → rule + factors + affected operations.
- Exposure rank → formula + inputs + “not a probability” note.
- Resilience score → dimension breakdown + weights + what would improve it.
- Preserved alternative → which provider, which group, which policy.
- Recommendation → linked finding, linked components, expected effect, assumptions.

### 12.5 Accessibility and polish

- Modal: `role="dialog"`, `aria-modal`, focus trap, Escape to close, restore focus.
- Icon-only buttons: `aria-label`.
- Status: text + icon, not colour alone.
- Tables: captions, scope, keyboard navigation.
- Reduce motion preference for graph animation.
- Error boundaries per route.
- Empty, loading and error states for every async surface.

---

## 13. Security and trustworthiness

### 13.1 Non-negotiables before any hosted/shared deployment

1. **Authentication** — OIDC or equivalent; no shared bearer token as the only control.
2. **Authorization** — workspace membership and roles (`owner`, `editor`, `viewer`, `auditor`).
3. **Tenant scoping** — every query filtered by workspace; add tests that attempt cross-workspace access.
4. **Actor-attributed audit** — `actor_id`, `actor_type`, `ip`, `user_agent`, `request_id`, `before/after`.
5. **Connector security** — allowlisted hosts/drivers, read-only transaction, statement timeout, row limit, no credentials in logs, secret references instead of raw URLs.
6. **Mutation protection** — same-origin/CSRF checks for browser sessions; explicit content-type validation.
7. **Export control** — reports and graph exports require authorization; watermark or scope them.
8. **Dependency hygiene** — lockfiles, vulnerability scanning, pinned images.
9. **Secure defaults** — no demo data in production; disable open registration; require TLS.
10. **Data retention** — configurable retention for runs, audit and reports.

### 13.2 Trust boundaries

- **Never execute infrastructure changes.** AFTERMATH reads and simulates.
- **Never claim measured availability.** Label model-derived outputs.
- **Never let AI write to the graph without explicit human confirmation.**
- **Never mix graph versions in one analytical claim.**
- **Always show assumptions and coverage.**

### 13.3 Threat model highlights

| Threat | Mitigation |
|---|---|
| SSRF via connector URL | Allowlist drivers/hosts; block link-local/metadata IPs; network egress policy |
| SQL injection via connector query | Read-only user, single statement, statement timeout, no DDL/DML, parameterisation not applicable to arbitrary SELECTs — treat as privileged feature |
| Cross-tenant data leak | Workspace-scoped repository layer; deny-by-default tests |
| Secret leakage in errors/logs | Redact URLs and credentials; structured errors |
| Malicious webhook URL | Allowlist/egress policy; signed payloads; no internal metadata endpoints |
| Report tampering | Hash/sign evidence packets; store immutable inputs |
| Unauthorized export | Role checks + audit |

---

## 14. Prioritisation

### 14.1 P0 — Essential (trust and correctness)

| Item | Why | Acceptance criteria |
|---|---|---|
| Fix webhook `NotFound` and scope webhooks to workspace | Broken endpoint; tenant leak | Delete returns 404/204 correctly; list/create/delete scoped; tests |
| Scope notes, status history, maintenance to workspace | Tenant isolation | Cross-workspace access denied; tests |
| Reports and AI findings derived from stored snapshot or explicitly labelled current | Reproducibility | Same run produces same report sections across graph edits; test |
| Import: transaction, validation, provenance, dry-run diff | Model integrity | Invalid graph rejected; import batch recorded; no partial writes; test |
| Per-environment dependency counts | Correct overview | Counts match graph per environment; test |
| Config/docs alignment | Operability | `.env.example` matches `config.py`; startup validation |
| Test gaps for newest endpoints | Regression safety | Coverage for imports, notes, history, maintenance, webhooks, isolation |
| Evidence/assumption labelling in UI | Honest claims | Every heuristic/estimate is labelled |

### 14.2 P1 — Important (product value)

| Item | Why | Acceptance criteria |
|---|---|---|
| Counterfactual change plans (I1) | Core differentiator | Create/evaluate/compare/archive; no mutation of baseline; deterministic diff |
| Failure domains (I2) | Honest redundancy | Domain failure propagates; shared-fate findings; UI |
| Business service/impact ledger (I3) | Executive relevance | Services linked to operations; impact ranges + drivers; report section |
| Model debt/confidence (I5) | Trust | Coverage metrics; provenance; stale/unknown findings |
| Scenario library + suite (I11) | Systematic coverage | Generated + curated scenarios; suite run; coverage report |
| Evidence packets (I14) | Defensibility | Snapshot + hash + assumptions + alternatives; HTML/JSON |
| Decomposed resilience score (I4) | Track improvement | Dimensions + weights + explanation; versioned |
| UX shell + global context | Usability | 5 areas; persisted workspace/env; no per-page refetch drift |
| Accessibility pass | Inclusion | Dialog semantics, focus, labels, table fallbacks |

### 14.3 P2 — Advanced

| Item | Why |
|---|---|
| Temporal/recovery simulation (I7) | RTO/RPO and recovery bottlenecks |
| Budgeted optimisation (I8) | “What first” with cost/effort |
| Change-impact gate for CI (I6) | Engineering workflow |
| Graph drift/history (I13) | Model freshness |
| Background jobs + job status | Scale and UX |
| Postgres + migration hardening | Production readiness |
| SSO/RBAC | Hosted deployment |

### 14.4 P3 — Experimental

| Item | Why |
|---|---|
| Probabilistic stress testing (I9) | Uncertainty, only with honest priors |
| Discovery-assisted modelling (I10) | Adoption, but large surface |
| Incident replay/calibration (I12) | Learning loop |
| Optimiser with real cost models | Requires reliable cost/effort inputs |
| Cross-org benchmarking | Privacy and data-quality risks |

---

## 15. What not to build

- A live monitoring/alerting platform.
- A production chaos executor.
- A general CMDB or asset inventory.
- A generic AI chat assistant.
- A diagram editor with no simulation.
- A “risk score” with hidden weights.
- Multi-cloud discovery before the import pipeline is trustworthy.
- Real-time collaboration before single-user correctness.

---

## 16. Decisions that need stakeholder input

1. **Primary buyer:** SRE/platform engineering or risk/continuity? This changes the first workflow and the report.
2. **Deployment model:** local single-user first, or hosted multi-tenant first? This determines how early auth/RBAC must land.
3. **Model source:** manual/import-first or discovery-first? This determines the adoption strategy.
4. **Quantification appetite:** qualitative tiers only, or revenue/RTO ranges? This determines the business model.
5. **Evidence standard:** internal planning or audit-grade? This determines hashing/signing and retention.
6. **AI policy:** optional explainer only, or proposal drafting too? The current boundary is sound; keep it explicit.

---

## 17. First implementation phase (recommended)

**Phase 0 — Trust before features (1–2 weeks).**

1. Fix webhook deletion and add `workspace_id` to webhooks with scoped queries.
2. Add workspace scoping to notes, status history and maintenance windows; add cross-workspace tests.
3. Make report/AI resilience analysis snapshot-derived, or label it “current model”.
4. Wrap import in a transaction; validate the resulting graph; write an `ImportBatch` and per-row provenance; add a dry-run diff.
5. Fix per-environment dependency counts.
6. Align `.env.example` with `config.py`; add startup validation for malformed settings.
7. Add tests for every endpoint touched above.
8. Add a “model confidence / assumptions” strip to results and reports.

**Exit criteria:** no known cross-tenant access path; no analytical section that mixes graph versions without a label; imports cannot persist an invalid graph; the full suite covers the repaired surfaces.

Only then start **Phase 1: counterfactual change plans**.

---

## Appendix A — Key file map

| Concern | File |
|---|---|
| App wiring, middleware, SPA serving | `backend/app/main.py` |
| Config and env names | `backend/app/config.py` |
| ORM models | `backend/app/models.py` |
| Schemas and validation | `backend/app/schemas.py` |
| Migrations | `backend/app/migrations.py` |
| Graph build/validate/snapshot | `backend/app/engine/graph.py` |
| Propagation engine | `backend/app/engine/propagation.py` |
| Blast radius, SPOF, resilience, compare | `backend/app/engine/analysis.py` |
| Graph loading, persistence, reports | `backend/app/services.py` |
| Demo estate | `backend/app/seed.py` |
| System/workspace/webhooks | `backend/app/routers/system.py` |
| Components/dependencies/notes/maintenance | `backend/app/routers/infrastructure.py` |
| Scenarios/simulations/analysis | `backend/app/routers/simulations.py` |
| Reports/export | `backend/app/routers/reports.py` |
| SQL connector | `backend/app/routers/integrations.py` |
| Optional AI | `backend/app/ai.py`, `backend/app/routers/ai.py` |
| Frontend shell/navigation | `frontend/src/components/Layout.tsx` |
| Routes | `frontend/src/App.tsx` |
| UI primitives | `frontend/src/components/ui.tsx` |
| Result rendering | `frontend/src/components/SimulationResultView.tsx` |
| Graph rendering | `frontend/src/components/TopologyGraph.tsx` |
| Theme tokens | `frontend/src/lib/theme.ts`, `frontend/src/index.css`, `frontend/tailwind.config.js` |

---

## Appendix B — Sources consulted for the competitive landscape

- Faddom, “Best Application Dependency Mapping Platforms” — https://faddom.com/best-application-dependency-mapping-platforms-top-6-tools-in-2026/
- Faddom, “Best Tools for Mapping Application Dependencies in Hybrid Environments” — https://faddom.com/best-tools-for-mapping-application-dependencies-in-hybrid-environments/
- BMC, “Service Mapping” — https://www.bmc.com/products/capabilities/service-mapping.html
- ServiceNow, “Quick Start Guide for Service Mapping” — https://www.servicenow.com/community/itom-articles/quick-start-guide-for-service-mapping/ta-p/3521583
- ServiceNow, “Structured workflows for BIA” — https://www.servicenow.com/docs/r/governance-risk-compliance/grc-business-continuity-management-components/structured-workflows-bia.html
- ServiceNow, “Calculating RTO and RPO” — https://www.servicenow.com/docs/r/xanadu/governance-risk-compliance/rto-rpo-calculation.html
- AWS, “Resilience Hub” — https://aws.amazon.com/resilience-hub
- AWS Prescriptive Guidance, “Continuous chaos engineering experiment lifecycle” — https://docs.aws.amazon.com/prescriptive-guidance/latest/chaos-engineering-on-aws/lifecycle.html
- AWS Well-Architected, “Test resiliency using chaos engineering” — https://docs.aws.amazon.com/wellarchitected/latest/framework/rel_testing_resiliency_failure_injection_resiliency.html
- Gremlin, “Fault Injection > Experiments” — https://www.gremlin.com/docs/fault-injection-experiments
- Gremlin, “Chaos Engineering” — https://www.gremlin.com/product/chaos-engineering
- ResiPlan, “BIA Software in 2026: 12 Business Impact Analysis Tools Compared” — https://www.resiplan.eu/en/blog/business-impact-analysis-software
- Alexus AI, “Service dependency mapping tools compared (2026)” — https://alexusai.co/resources/service-dependency-mapping-tools
- NIST IR 8286D, “Using Business Impact Analysis to Inform Risk Prioritization and Response” — https://nvlpubs.nist.gov/nistpubs/ir/2025/NIST.IR.8286D-upd1.pdf

---

*This document is analysis and planning only. No production code, schema or configuration was changed in this phase.*
