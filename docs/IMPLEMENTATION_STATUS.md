# Implementation status

Date: 10 December 2026

This file records what the roadmap phases now implement, and what is still open.
It is a status note, not a commitment.

## Phase 0 — Trust baseline

Done.

- Workspace scoping for webhooks, notes, status history and maintenance windows.
- Snapshot-derived reports and AI explanations.
- Validated, transactional database import with preview, provenance batches and read-only SQL.
- Environment-scoped counts, `.env.example` alignment.

## Phase 1 — Model foundations

Done:

- `graph_snapshots` table, deduplicated by environment and version hash.
- Snapshots are recorded on seed, import, and every component/dependency mutation.
- `GET /api/environments/{id}/snapshots`, `GET /api/snapshots/{id}`,
  `GET /api/snapshots/{a}/diff/{b}`.
- Provenance columns on components and dependencies: source, confidence,
  external id, last verified.
- `GET /api/environments/{id}/risk` returns model debt, provenance coverage and
  shared-fate findings.
- Failure domains and members; `POST /api/failure-domains/{id}/simulate` fails
  every member at the same time.
- Compiled graph cache (`engine/extended.py`), used by the risk endpoint.

Open:

- Analysis endpoints other than `/risk` still build the graph directly.
- The compiled cache has no benchmark or measured speedup claim.

## Phase 2 — Counterfactual change plans

Done:

- Overlay version 1 with `add_component`, `add_dependency`, `update_dependency`,
  `remove_dependency`, `set_status`, `add_domain_member`.
- `POST/GET/PATCH /api/change-plans`, validate, evaluate, comparison, accept,
  archive and verdict endpoints.
- Evaluation runs baseline and candidate against the stored scenarios with the
  same engine version. Comparison hash is deterministic.
- Candidate graphs exist only in memory. Accepted plans are decision records.
- Planning page in the UI.

Open:

- No dedicated overlay editor UI. The page accepts overlay JSON.
- Scenario suites are not yet selectable as a plan baseline in the API.

## Phase 3 — Business impact and recovery objectives

Done:

- `business_services` table with revenue and user ranges, impact ratings, RTO/RPO.
- Component-to-service assignment.
- `GET /api/impact/{simulation_id}` returns affected services, ranges,
  not-quantified reasons, temporal recovery rows and confidence.
- Recovery attributes are declared through `POST /api/components/{id}/recovery`
  and stored in component metadata.

Open:

- Report sections for impact are not added to report content.
- No duration model beyond declared MTTR sums.

## Phase 4 — Recommendations and portfolio

Done:

- Recommendations derive from SPOF findings, each with an overlay and an
  evaluation against the stored simulation.
- Non-improving candidates are discarded.
- `GET /api/recommendations/{simulation_id}` returns items plus a greedy
  effort-budget portfolio with rejected items.

Open:

- Only SPOF findings generate candidates; shared-fate, concentration and
  deep-chain findings do not.
- Portfolio is greedy only, with no knapsack and no efficient-frontier chart.

## Phase 5 — Scenario suites and evidence packets

Done:

- Scenario suites and items, including a generated suite from current SPOFs.
- `GET /api/reports/{id}/evidence` returns scope, snapshot hash, engine version,
  coverage, assumptions and reproduction inputs.

Open:

- Generated suites are not deduplicated across calls.
- HTML evidence export and PDF are not implemented.
- Suite execution only reports existing run results; it does not re-run.

## Phase 6 — Background jobs

Done:

- `analysis_jobs` table and an in-process thread pool.
- `POST /api/jobs` returns `202` with a job id. `GET /api/jobs/{id}` polls status.
- Completed jobs are cached by a deterministic job key.
- Failed jobs keep their error message.

Open:

- No SSE stream and no distributed queue.
- The process pool is not durable across restarts.

## Phase 7 — Auth, RBAC and multi-tenant

Done:

- `users` and `memberships` tables with owner, editor, viewer and auditor roles.
- Local bearer tokens with expiry and revocation (`DELETE /api/auth/session`).
- Workspace selection through `X-Workspace-Id`; membership is required.
- Role enforcement at the middleware: viewer and auditor are read-only; editor
  cannot manage members or users.
- Audit records store actor id, actor type, IP, user agent and request id.
- Workspace create/list; member add/list; user create returns a token once.

Open:

- OIDC authorization code with PKCE is not implemented.
- No login screen or workspace selector in the UI.
- The bootstrap path is local owner mode; it is not a production identity model.

## Phase 8 — Advanced

Done:

- Model-implied temporal exposure from declared MTTR sums and RTO.
- Change-impact verdict endpoint for CI: pass, warn or fail with reasons.
- Seeded Monte Carlo stress test over explicit priors; refuses to run without
  priors and reports model-implied percentiles.

Open:

- No Kubernetes or Terraform discovery connector.
- No GitHub Action example or scoped CI token.
- No probabilistic priors UI.

## Verification

- Backend starts, runs migrations `012` and `013`, and seeds snapshot history.
- Live smoke checks covered: snapshot creation and diff, domain simulation
  determinism, provenance coverage, business impact ranges and RTO breach,
  change-plan evaluation (improve and regress), deterministic comparison hash,
  pass/fail verdicts, evidence packet, background job completion, seeded stress
  test, tenant isolation and role denial.
- Frontend production build passes.
- Backend automated tests: 14 passed (`pytest -q`).
- The frontend has no automated tests; checks are manual.

## Known gaps by acceptance criterion

- Phase 1: compiled cache is not yet used by blast radius or SPOF analysis.
- Phase 3: impact is not a report section.
- Phase 4: recommendation coverage is limited to SPOF findings.
- Phase 5: no HTML/PDF evidence export.
- Phase 7: no OIDC and no UI for sign-in or workspace selection.
- Phase 8: no discovery connector and no CI workflow example.
