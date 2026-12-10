# AFTERMATH

> **Status: work in progress.** The deterministic engine and the Phase 1–8 backend are usable.
> Some roadmap items are not built yet: OIDC sign-in, configuration discovery and a CI
> workflow example. See [docs/IMPLEMENTATION_STATUS.md](docs/IMPLEMENTATION_STATUS.md).
> The GitHub Pages deployment hosts the frontend only; data-backed screens need a
> running FastAPI backend.

AFTERMATH is an infrastructure dependency intelligence and deterministic failure-propagation
simulation platform. It models components and directed dependencies, runs hypothetical
failures through a deterministic engine, and reports blast radius, single points of failure,
resilience weaknesses and scenario comparisons.

AI is optional and never the source of truth: simulation results are reproducible from the
persisted graph snapshot and result hash.

## 1. Project overview

AFTERMATH helps engineers understand what breaks before it happens. You model an estate as
components and directed dependencies with explicit requirement policies, introduce a
hypothetical failure, and run the deterministic propagation engine. The result shows affected
components and business operations, propagation paths, preserved redundancies, and resilience
findings. Historical runs are stored with their graph snapshot and result hash, so a report
generated later still describes the model that existed at simulation time.

## 2. Problem statement

Infrastructure failures rarely stay where they start. A single unavailable database, identity
provider or network link can cascade through services that depend on it. Most tools show a
graph; few explain the consequence of a change or a failure in a reproducible way. AFTERMATH
focuses on that question: given this dependency model, what happens if this component fails?

## 3. What AFTERMATH actually does

- Models components, dependencies, requirement groups and business operations.
- Runs deterministic failure propagation with monotonic state worsening.
- Stores simulations with graph snapshots and result hashes.
- Analyses blast radius, single points of failure, resilience weaknesses and graph validity.
- Compares two simulations.
- Evaluates counterfactual infrastructure changes without editing the live model.
- Links components to business services with revenue and user ranges, RTO and RPO.
- Generates resilience recommendations and an effort-budget portfolio.
- Runs background analysis jobs.
- Supports workspaces, users and four roles.
- Runs a seeded Monte Carlo stress test over declared failure probabilities.

## 4. Core capabilities

- Dependency graph analysis.
- Deterministic failure simulation.
- Graph snapshots and comparisons.
- Failure domains and shared-fate analysis.
- Counterfactual infrastructure change plans.
- Business services and RTO/RPO checks.
- Resilience recommendations.
- Scenario suites and evidence packets.
- Background analysis jobs.
- Workspaces and role-based access.
- Monte Carlo stress testing.

## 5. Technical architecture

See [ARCHITECTURE.md](ARCHITECTURE.md). Summary:

- Backend: FastAPI application in `backend/app/`. Owns the engine, persistence, migrations,
  analysis and REST API.
- Frontend: React + Vite + TypeScript client in `frontend/`.
- Database: SQLite by default; PostgreSQL/MySQL possible through `AFTERMATH_DATABASE_URL`.
- Engine: deterministic propagation in `backend/app/engine/`. AI is optional and never
  mutates results.

## 6. Technology stack

- Backend: FastAPI 0.115, Pydantic 2.10, SQLAlchemy 2.0, SQLite/PostgreSQL/MySQL.
- Frontend: React 18, TypeScript 5.6, Vite 5, Tailwind CSS 3, React Flow 12.
- Tests: pytest 8 (backend). No frontend test runner is configured.

## 7. System requirements

- Python 3.11 or newer.
- Node.js 20 or newer and npm.
- 2 GB free disk space for dependencies.
- A modern browser for the frontend.

## 8. Installation

```bash
git clone https://github.com/IlZerolI/aftermath.git
cd aftermath
```

## 9. Backend setup

```bash
cd backend
python -m venv .venv
./.venv/Scripts/pip install -r requirements.txt   # Windows
# or: ./.venv/bin/pip install -r requirements.txt  # macOS/Linux
./.venv/Scripts/python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

The backend applies pending migrations and seeds the Northfield University demonstration
estate on first start. The dev database is `backend/aftermath.db` and is not committed.

Interactive API documentation is available at `http://127.0.0.1:8000/docs`.

## 10. Frontend setup

```bash
cd frontend
npm install
npm run dev
```

Open `http://127.0.0.1:5173`. The Vite dev server proxies `/api` to the backend on port 8000.

## 11. Configuration and environment variables

Copy `.env.example` to `.env` in the project root or `backend/.env`. Variables:

| Variable | Default | Meaning |
|---|---|---|
| `AFTERMATH_DATABASE_URL` | `sqlite:///./aftermath.db` | Database connection string. |
| `AFTERMATH_CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | Comma-separated allowed origins. |
| `AFTERMATH_API_TOKEN` | empty | Optional shared secret. Empty means local open mode. |
| `AFTERMATH_RATE_LIMIT` | `600` | Requests per minute per client. |
| `AFTERMATH_ALLOW_INSECURE_WEBHOOKS` | `false` | Allow http and internal webhook targets. |
| `AFTERMATH_AI_API_KEY` | empty | Enables optional AI assistance. |
| `AFTERMATH_AI_BASE_URL` | `https://api.openai.com/v1` | OpenAI-compatible chat endpoint. |
| `AFTERMATH_AI_MODEL` | `gpt-4o-mini` | Model name for AI assistance. |
| `AFTERMATH_AI_TIMEOUT` | `45` | AI request timeout in seconds. |

AI is disabled unless `AFTERMATH_AI_API_KEY` is set. The product is fully functional without it.

## 12. Database initialization

No manual step is required. On startup the backend:

1. Creates tables if they do not exist.
2. Runs versioned migrations in `backend/app/migrations.py`.
3. Seeds the demonstration workspace and records graph snapshots.

To reset the demo data, delete `backend/aftermath.db` and restart the backend.

## 13. API documentation references

- FastAPI interactive docs: `http://127.0.0.1:8000/docs`
- OpenAPI JSON: `http://127.0.0.1:8000/openapi.json`
- Health: `GET /api/health`
- Metadata: `GET /api/meta`

## 14. Testing instructions

Backend (automated):

```bash
cd backend
./.venv/Scripts/python -m pytest -q
```

Expected result: 14 passed (as of this revision).

Frontend and integration checks (manual):

1. `cd frontend && npm run build` must pass.
2. Start the backend and frontend, then open the UI.
3. Run a simulation and confirm the result hash is stable on a second run.
4. Verify tenant isolation and role denial with two users.

## 15. GitHub Pages demo limitations

The GitHub Pages deployment at https://ilzeroli.github.io/aftermath/ hosts the static
frontend only. The FastAPI backend is not hosted by Pages, so data-backed screens cannot
load there. The UI shows an explicit "Backend unavailable" banner and the Demo page lists
the limitations. Full functionality requires cloning the repository and running the backend.

## 16. Known limitations

- No OIDC or SSO; authentication is local bearer tokens.
- No configuration discovery connector (Kubernetes, Terraform).
- No CI workflow example or scoped CI token.
- Recommendations are generated from single-point-of-failure findings only.
- Portfolio selection is greedy, not a full optimisation.
- No HTML or PDF evidence export.
- Background jobs are in-process and do not survive a restart.
- No automated frontend tests.

## 17. Future development plans

- OIDC authorization code with PKCE.
- Configuration discovery connectors.
- A GitHub Action example for the CI verdict endpoint.
- More recommendation sources (shared fate, concentration, deep chains).
- HTML/PDF evidence export.
- A durable job queue.
- Probabilistic priors UI.

## 18. Third-party dependencies and acknowledgements

- FastAPI, Pydantic, SQLAlchemy, uvicorn, httpx.
- React, React Router, React Flow, dagre, Tailwind CSS, Lucide icons.
- Fonts: Space Grotesk and JetBrains Mono via Google Fonts.

## 19. License

No license file is included yet. Add one before publishing the repository publicly.

---

Repository: https://github.com/IlZerolI/aftermath  
Demo: https://ilzeroli.github.io/aftermath/
