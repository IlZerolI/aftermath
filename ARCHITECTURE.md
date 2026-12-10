# Architecture

## Overview

AFTERMATH is a monorepo with a FastAPI backend and a React frontend. The backend owns the deterministic simulation engine, persistence and analysis. The frontend is a read/write client over the REST API.

## Backend layout

- `backend/app/main.py` — FastAPI app, middleware, exception handlers, router registration, optional SPA serving.
- `backend/app/models.py` — SQLAlchemy models for workspaces, environments, components, dependencies, requirement groups, scenarios, simulations, findings, reports.
- `backend/app/db.py` and `backend/app/migrations.py` — engine, session and versioned migration runner.
- `backend/app/engine/propagation.py` — deterministic failure propagation and recovery.
- `backend/app/engine/analysis.py` — blast radius, SPOF, resilience and comparison logic.
- `backend/app/services.py` — graph loading, simulation persistence, reporting, audit.
- `backend/app/seed.py` — Northfield University demonstration estate.
- `backend/app/routers/` — system, infrastructure, simulation, report and AI endpoints.

## Frontend layout

- `frontend/src/api.ts` — typed fetch client.
- `frontend/src/components/` — UI primitives, layout, topology graph, simulation result view, toast.
- `frontend/src/pages/` — product pages.
- `frontend/src/types.ts` — shared frontend types.

## Data model

Dependencies are directed edges where `source -> target` means source depends on target. Failures propagate from target to source. Components may be grouped in requirement groups with policies `ALL_REQUIRED`, `ANY_REQUIRED`, `OPTIONAL` and `CUSTOM_THRESHOLD`.

## Determinism

Simulation input is a graph snapshot plus initial states. Output is a result hash. Re-running the same inputs yields identical results. AI is optional and only explains or proposes; it never alters results.

## Persistence

SQLite by default. Schema changes go through the versioned migration runner. Demo data seeds automatically on first start.
