# AFTERMATH demonstration guide

## Suggested 90-second sequence

1. (0–10s) Problem: show the Overview page and the "How AFTERMATH works" panel.
2. (10–25s) Open Topology. Explain that edges are directed `source -> target` and
   failures propagate target -> source.
3. (25–45s) Open Simulations. Run the seeded scenario and show the result: affected
   components, operations, propagation paths and preserved alternatives.
4. (45–60s) Open the stored simulation. Point out the result hash and graph version.
5. (60–75s) Open Resilience. Show single points of failure and recommendations.
6. (75–90s) Open Planning. Show a change plan comparison and the pass/warn/fail verdict.

## Start the backend

```bash
cd backend
python -m venv .venv
./.venv/Scripts/pip install -r requirements.txt
./.venv/Scripts/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

## Start the frontend

```bash
cd frontend
npm install
npm run dev
```

Open `http://127.0.0.1:5173`.

## Required environment configuration

Copy `.env.example` to `.env`. The defaults work for a local demo. AI is optional and
disabled unless `AFTERMATH_AI_API_KEY` is set.

## Features to demonstrate

- Deterministic simulation with a stable result hash.
- Blast radius and propagation paths.
- Preserved redundant alternatives.
- Single points of failure.
- Counterfactual change plan evaluation.
- Business impact and RTO/RPO checks.
- Monte Carlo stress test.

## Expected results

- The same scenario produces the same result hash on repeated runs.
- A failed identity provider propagates to dependent services.
- An alternative provider keeps a redundant group available.
- A change plan that removes a replica fails the verdict.

## Known limitations

- No OIDC sign-in.
- No configuration discovery.
- No frontend automated tests.
- GitHub Pages hosts the frontend only.
