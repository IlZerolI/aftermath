"""AFTERMATH API application."""
from __future__ import annotations

import logging
import time
import uuid
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError

from .ai import AiResponseError, AiUnavailable
from .config import get_settings
from .db import SessionLocal, engine
from .engine.graph import GraphValidationError
from .migrations import run_migrations
from .routers import ai as ai_router
from .routers import counterfactual, infrastructure, integrations, planning, reports, simulations, system
from .security import enforce_role, resolve_actor, set_actor
from .seed import ensure_seed
from .services import Conflict, NotFound

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logger = logging.getLogger("aftermath")
settings = get_settings()
STARTED_AT = time.time()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    applied = run_migrations(engine)
    if applied:
        logger.info("Applied migrations: %s", ", ".join(applied))
    with SessionLocal() as db:
        workspace = ensure_seed(db)
        logger.info("Workspace ready: %s", workspace.slug)
        from .planning import record_snapshot

        for environment in workspace.environments:
            record_snapshot(db, workspace.id, environment.id, reason="seed")
    yield


app = FastAPI(
    title="AFTERMATH",
    version=settings.engine_version,
    description=(
        "Infrastructure dependency intelligence and deterministic failure propagation. "
        "Understand what breaks before it happens."
    ),
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization", "X-Request-Id", "X-Workspace-Id"],
    max_age=600,
)

_RATE_BUCKETS: dict[str, deque[float]] = defaultdict(deque)


@app.middleware("http")
async def hardening(request: Request, call_next):
    request_id = request.headers.get("X-Request-Id") or uuid.uuid4().hex[:16]
    if request.method == "OPTIONS" or not request.url.path.startswith("/api"):
        response = await call_next(request)
        response.headers["X-Request-Id"] = request_id
        return response

    # Optional shared-secret protection (disabled by default for local use).
    if settings.api_token:
        header = request.headers.get("Authorization", "")
        if not header.startswith("Bearer "):
            return JSONResponse({"detail": "Unauthorized", "code": "unauthorized"}, status_code=401)

    # Resolve the actor and enforce workspace roles before any endpoint runs.
    try:
        with SessionLocal() as identity_db:
            actor = resolve_actor(identity_db, request)
        actor["request_id"] = request_id
        set_actor(actor)
        enforce_role(actor, request)
    except HTTPException as exc:
        return JSONResponse(exc.detail, status_code=exc.status_code)

    client = request.client.host if request.client else "unknown"
    now = time.monotonic()
    bucket = _RATE_BUCKETS[client]
    while bucket and now - bucket[0] > 60:
        bucket.popleft()
    if len(bucket) >= settings.rate_limit_per_minute:
        return JSONResponse(
            {"detail": "Too many requests. Try again shortly.", "code": "rate_limited"},
            status_code=429,
            headers={"Retry-After": "30"},
        )
    bucket.append(now)

    try:
        response = await call_next(request)
    except Exception:  # handled by exception middleware below; header still applied here
        raise
    response.headers["X-Request-Id"] = request_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "geolocation=(), camera=(), microphone=()"
    if request.method != "GET":
        response.headers["Cache-Control"] = "no-store"
    return response


@app.exception_handler(NotFound)
async def _not_found(_request: Request, exc: NotFound):
    return JSONResponse({"detail": str(exc), "code": "not_found"}, status_code=404)


@app.exception_handler(Conflict)
async def _conflict(_request: Request, exc: Conflict):
    return JSONResponse({"detail": str(exc), "code": "conflict"}, status_code=409)


@app.exception_handler(GraphValidationError)
async def _graph_error(_request: Request, exc: GraphValidationError):
    return JSONResponse(
        {
            "detail": "The dependency graph would be invalid. Nothing was saved.",
            "code": "invalid_graph",
            "errors": exc.errors,
        },
        status_code=422,
    )


@app.exception_handler(AiUnavailable)
async def _ai_unavailable(_request: Request, exc: AiUnavailable):
    return JSONResponse(
        {"detail": str(exc), "code": "ai_unavailable"}, status_code=503
    )


@app.exception_handler(AiResponseError)
async def _ai_error(_request: Request, exc: AiResponseError):
    return JSONResponse({"detail": str(exc), "code": "ai_error"}, status_code=502)


@app.exception_handler(IntegrityError)
async def _integrity(_request: Request, _exc: IntegrityError):
    logger.warning("Database constraint rejected a write")
    return JSONResponse(
        {"detail": "That change conflicts with existing data.", "code": "constraint"}, status_code=409
    )


@app.exception_handler(Exception)
async def _unhandled(_request: Request, exc: Exception):
    logger.exception("Unhandled API error: %s", exc)
    return JSONResponse(
        {"detail": "An unexpected error occurred. The request was not completed.", "code": "server_error"},
        status_code=500,
    )


app.include_router(system.router)
app.include_router(infrastructure.router)
app.include_router(integrations.router)
app.include_router(simulations.router)
app.include_router(counterfactual.router)
app.include_router(reports.router)
app.include_router(planning.router)
app.include_router(ai_router.router)


@app.get("/api/meta")
def meta() -> dict:
    return {
        "app": settings.app_name,
        "version": settings.engine_version,
        "tagline": "Understand what breaks before it happens.",
        "uptime_seconds": round(time.time() - STARTED_AT, 1),
        "engine": "deterministic dependency propagation",
        "ai": "optional",
    }


# Serve the built frontend when it exists (single-origin production run).
_dist = Path(__file__).resolve().parent.parent.parent / "frontend" / "dist"
if _dist.exists():
    from fastapi.responses import FileResponse
    from fastapi.staticfiles import StaticFiles

    app.mount("/assets", StaticFiles(directory=_dist / "assets"), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa(full_path: str):
        candidate = (_dist / full_path).resolve()
        if full_path and candidate.is_file() and str(candidate).startswith(str(_dist.resolve())):
            return FileResponse(candidate)
        return FileResponse(_dist / "index.html")
