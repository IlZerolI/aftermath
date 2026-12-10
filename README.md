# AFTERMATH

> **Status: work in progress.** The engine and the Phase 1–8 backend are usable. Some roadmap
> items are not built yet: OIDC sign-in, configuration discovery and a CI workflow example.
> See [docs/IMPLEMENTATION_STATUS.md](docs/IMPLEMENTATION_STATUS.md) for the exact state.
> There is no automated test suite yet. All checks are manual.

AFTERMATH is an infrastructure dependency intelligence and deterministic failure-propagation simulation platform. It models components and directed dependencies, runs hypothetical failures through a deterministic engine, and reports blast radius, single points of failure, resilience weaknesses and scenario comparisons.

AI is optional and never the source of truth: simulation results are reproducible from the persisted graph snapshot and result hash.

## Stack

- Backend: FastAPI, Pydantic, SQLAlchemy, SQLite
- Frontend: React, TypeScript, Vite, Tailwind CSS, React Flow

## Quick start

Backend:

```bash
cd backend
python -m venv .venv
./.venv/Scripts/pip install -r requirements.txt   # Windows
# or: ./.venv/bin/pip install -r requirements.txt
./.venv/Scripts/python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Frontend:

```bash
cd frontend
npm install
npm run dev
```

Open http://127.0.0.1:5173. The backend seeds the Northfield University demonstration estate on first start.

## Main features

- Failure simulation with deterministic result hashes.
- Graph snapshots and snapshot diffs.
- Failure domains (shared fate).
- Counterfactual change plans: evaluate a topology change without editing the live graph.
- Business services, impact ranges, RTO and RPO checks.
- Recommendations with an effort-budget portfolio.
- Scenario suites and evidence packets.
- Background analysis jobs.
- Local users, workspaces and four roles (owner, editor, viewer, auditor).
- Seeded Monte Carlo stress test.
- Planning page at `/planning`.

## Build

```bash
cd frontend && npm run build
```

GitHub Pages deploys the static frontend from `main`. The FastAPI backend is not
hosted by Pages, so API-backed features require a separately deployed backend.

## Configuration

Copy `.env.example` to `.env`. AI is disabled unless `AFTERMATH_AI_API_KEY` is set.

## Documentation

- [Implementation status](docs/IMPLEMENTATION_STATUS.md) — what is built and what is open.
- [Technical roadmap](docs/TECHNICAL_ROADMAP.md) — the phase plan.
- [Architecture](ARCHITECTURE.md) — components and data flow.

## Notes

- Simulation results persist with graph snapshots and result hashes for reproducibility.
- Dependency edges are directed `source -> target` meaning source depends on target; failures propagate target -> source.
- Requirement groups support `ALL_REQUIRED`, `ANY_REQUIRED`, `OPTIONAL` and `CUSTOM_THRESHOLD`.
- Auth mode is local bearer tokens. There is no OIDC provider yet.
