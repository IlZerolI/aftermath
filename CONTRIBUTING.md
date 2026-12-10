# Contributing

## Development

- Backend: `cd backend && ./.venv/Scripts/python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000`
- Frontend: `cd frontend && npm run dev`

The backend applies pending migrations and seeds the demo workspace at startup.
The dev database is `backend/aftermath.db`. It is not committed.

## Build

- Frontend: `cd frontend && npm run build`

## Checks

The project has no automated test suite yet. Check your change by hand:

1. Backend imports cleanly:
   `cd backend && ./.venv/Scripts/python -c "import app.main"`
2. The server starts, and the endpoint you touched answers with a success and a failure case.
3. `npm run build` passes if you changed the frontend.

Say in the pull request what you checked and what you did not check.

## Guidelines

- Keep the deterministic engine as the source of truth; AI must remain optional and non-authoritative.
- Preserve existing component and dependency semantics.
- Do not commit `.env`, the dev database, build output or the virtual environment.
- Keep new endpoints scoped to the current workspace.
