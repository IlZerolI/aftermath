# DEVPOST_SUBMISSION.md

## Project title

AFTERMATH — Infrastructure dependency intelligence and deterministic failure simulation

## Elevator pitch

AFTERMATH is a pre-incident resilience decision engine. It models infrastructure and
business services as a dependency graph, runs hypothetical failures through a deterministic
engine, and reports what breaks, why, and what to fix first — before anything fails in
production.

## Project inspiration

Infrastructure failures cascade through hidden dependencies. Most tools draw the graph;
few explain the consequence of a failure or a change in a reproducible way. AFTERMATH
focuses on that consequence.

## What we built

- A deterministic failure-propagation engine with explicit requirement-group semantics.
- Graph snapshots with version hashes for reproducible simulations.
- Failure domains for shared-fate analysis.
- Counterfactual change plans evaluated against baseline scenarios.
- Business service impact with revenue ranges, user ranges, RTO and RPO.
- Resilience recommendations with an effort-budget portfolio.
- Scenario suites and evidence packets.
- Background analysis jobs.
- Workspaces and role-based access.
- A seeded Monte Carlo stress test.

## How we built it

- Backend: FastAPI, SQLAlchemy, SQLite, versioned migrations.
- Frontend: React, TypeScript, Vite, Tailwind CSS, React Flow.
- Deterministic engine in `backend/app/engine/`. AI is optional and never mutates results.
- All analysis endpoints are scoped to the current workspace.

## Challenges faced

- Keeping historical reports reproducible required reconstructing the graph from the
  stored snapshot instead of the live database.
- Workspace isolation had to be enforced in every endpoint, not only in the UI.
- Counterfactual plans needed candidate graphs in memory only, so the live model is never
  changed by an evaluation.

## What we learned

- Explicit dependency policies (ALL_REQUIRED, ANY_REQUIRED, OPTIONAL, CUSTOM_THRESHOLD)
  change outcomes materially and are worth exposing.
- Honest labelling of modelled versus observed data matters for trust.
- Small, deterministic, explainable outputs are more useful than broad dashboards.

## Future improvements

- OIDC sign-in.
- Configuration discovery connectors.
- HTML and PDF evidence export.
- A durable background job queue.
- More recommendation sources.

## Built with

Python, FastAPI, SQLAlchemy, SQLite, TypeScript, React, Vite, Tailwind CSS, React Flow.

## Third-party tools and AI assistance disclosure

AI assistance was used as an optional, non-authoritative helper. Simulation results are
produced by the deterministic engine and are never generated or altered by AI. Google
Fonts are loaded for typography.

## Demo and repository links

- Repository: https://github.com/IlZerolI/aftermath
- Demo: https://ilzeroli.github.io/aftermath/
- Local API docs: http://127.0.0.1:8000/docs
