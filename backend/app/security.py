"""Request identity, workspace selection and role enforcement.

Local mode (no token) behaves as a single-workspace owner. When a user token is
presented, the actor is resolved from the database and requests are limited to
that user's workspaces. OIDC is not implemented in this build.
"""
from __future__ import annotations

import hashlib
import secrets
from contextvars import ContextVar
from datetime import datetime, timezone

from fastapi import HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import get_settings
from .models import Membership, User

settings = get_settings()

_ACTOR: ContextVar[dict] = ContextVar("aftermath_actor", default={})

READ_METHODS = {"GET", "HEAD", "OPTIONS"}
MEMBER_ADMIN_PATHS = ("/api/workspaces", "/api/users")


def new_token() -> str:
    return "aft_" + secrets.token_urlsafe(24)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def set_actor(actor: dict) -> None:
    _ACTOR.set(actor)


def current_actor() -> dict:
    return _ACTOR.get() or {"role": "local", "actor_type": "local", "workspace_id": None}


def current_workspace_id() -> str | None:
    return current_actor().get("workspace_id")


def resolve_actor(db: Session, request: Request) -> dict:
    """Resolve the actor. Raises 401/403 for an invalid or unauthorised token."""
    header = request.headers.get("Authorization", "").strip()
    workspace_header = request.headers.get("X-Workspace-Id", "").strip() or None
    base = {
        "actor_type": "local",
        "user_id": None,
        "email": None,
        "role": "owner",
        "workspace_id": None,
        "ip": request.client.host if request.client else "",
        "user_agent": request.headers.get("User-Agent", "")[:240],
    }
    if not header:
        return base

    token = header[7:] if header.startswith("Bearer ") else ""
    if not token:
        return base
    if settings.api_token and token == settings.api_token:
        return {**base, "actor_type": "token", "role": "owner"}

    user = db.scalar(select(User).where(User.token_hash == hash_token(token)))
    if user is None or not user.token_hash:
        raise HTTPException(
            status_code=401, detail={"code": "unauthorized", "message": "Invalid or revoked token."}
        )
    if user.token_expires_at is not None:
        expires = user.token_expires_at
        if expires.tzinfo is None:
            expires = expires.replace(tzinfo=timezone.utc)
        if expires < datetime.now(timezone.utc):
            raise HTTPException(
                status_code=401, detail={"code": "session_expired", "message": "Session expired."}
            )

    memberships = db.scalars(
        select(Membership).where(Membership.user_id == user.id).order_by(Membership.created_at)
    ).all()
    if not memberships:
        raise HTTPException(
            status_code=403, detail={"code": "forbidden", "message": "No workspace membership."}
        )
    if workspace_header:
        membership = next(
            (row for row in memberships if row.workspace_id == workspace_header), None
        )
        if membership is None:
            raise HTTPException(
                status_code=403, detail={"code": "forbidden", "message": "Not a member of that workspace."}
            )
    else:
        membership = memberships[0]
    return {
        **base,
        "actor_type": "user",
        "user_id": user.id,
        "email": user.email,
        "role": membership.role,
        "workspace_id": membership.workspace_id,
    }


def enforce_role(actor: dict, request: Request) -> None:
    if actor.get("role") in (None, "owner", "local"):
        return
    role = actor.get("role")
    # Self-service session revocation is allowed for every authenticated role.
    if request.url.path == "/api/auth/session" and request.method == "DELETE":
        return
    if role in {"viewer", "auditor"} and request.method not in READ_METHODS:
        raise HTTPException(
            status_code=403,
            detail={"code": "forbidden", "message": f"The {role} role cannot change data."},
        )
    if role == "editor" and request.method not in READ_METHODS and request.url.path.startswith(MEMBER_ADMIN_PATHS):
        raise HTTPException(
            status_code=403,
            detail={"code": "forbidden", "message": "Only an owner can manage members and users."},
        )
