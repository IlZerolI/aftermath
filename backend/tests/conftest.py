"""Shared pytest fixtures for the AFTERMATH backend.

The test database is a temporary SQLite file. It is created fresh for each
test session by the application lifespan (migrations + seed).
"""

from __future__ import annotations

import os
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent.parent / "test_aftermath.db"

# Configure the app before it is imported.
for suffix in ("", "-wal", "-shm", "-journal"):
    candidate = Path(str(DB_PATH) + suffix)
    if candidate.exists():
        candidate.unlink()

os.environ["AFTERMATH_DATABASE_URL"] = f"sqlite:///{DB_PATH.as_posix()}"
os.environ["AFTERMATH_CORS_ORIGINS"] = "http://localhost:5173,http://127.0.0.1:5173"
os.environ["AFTERMATH_RATE_LIMIT"] = "10000"

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402


def pytest_sessionfinish(session, exitstatus):
    for suffix in ("", "-wal", "-shm", "-journal"):
        candidate = Path(str(DB_PATH) + suffix)
        if candidate.exists():
            try:
                candidate.unlink()
            except OSError:
                pass


def client_factory():
    return TestClient(app)


import pytest  # noqa: E402


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as test_client:
        yield test_client
