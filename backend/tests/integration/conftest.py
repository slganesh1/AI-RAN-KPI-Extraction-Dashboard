"""
Integration test fixtures.

Creates a minimal FastAPI app (no lifespan, no DB connections) with real
routers registered and external dependencies mocked at the module level.
"""
import asyncio
import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from httpx import AsyncClient, ASGITransport
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from api.auth import get_current_user, User, create_access_token
from api.middleware import ResponseWrapperMiddleware


# ── Shared mock admin user ─────────────────────────────────────────────────────

ADMIN_USER = User(
    username="admin",
    full_name="RAN Admin",
    email="admin@ran-dashboard.local",
    role="admin",
    disabled=False,
)

ENGINEER_USER = User(
    username="engineer",
    full_name="Network Engineer",
    email="engineer@ran-dashboard.local",
    role="engineer",
    disabled=False,
)


def _make_token(username: str = "admin", role: str = "admin") -> str:
    return create_access_token({"sub": username, "role": role})


# ── Minimal test app factory ───────────────────────────────────────────────────

def _build_test_app() -> FastAPI:
    """
    Minimal app with no lifespan: includes only the routers under test and
    ResponseWrapperMiddleware so integration tests validate the full envelope.
    """
    from api import auth, kpi, alerts

    app = FastAPI(title="Test App")

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_middleware(ResponseWrapperMiddleware)

    # Auth router uses legacy path so tests can hit /api/auth/token
    app.include_router(auth.router,   prefix="/api/auth",       tags=["auth"])
    app.include_router(auth.router,   prefix="/api/v1/auth",    tags=["v1-auth"])
    app.include_router(kpi.router,    prefix="/api/v1/kpi",     tags=["kpi"])
    app.include_router(alerts.router, prefix="/api/v1/alerts",  tags=["alerts"])

    return app


# ── Fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture(scope="session")
def test_app():
    return _build_test_app()


@pytest.fixture(scope="session")
def admin_token() -> str:
    return _make_token("admin", "admin")


@pytest.fixture(scope="session")
def engineer_token() -> str:
    return _make_token("engineer", "engineer")


@pytest.fixture
def client(test_app):
    """Async HTTPX client pointed at the in-process test app."""
    ac = AsyncClient(
        transport=ASGITransport(app=test_app),
        base_url="http://test",
    )
    try:
        yield ac
    finally:
        asyncio.run(ac.aclose())


@pytest.fixture
def auth_client(test_app, admin_token):
    """Pre-authenticated async client (admin role)."""
    ac = AsyncClient(
        transport=ASGITransport(app=test_app),
        base_url="http://test",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    try:
        yield ac
    finally:
        asyncio.run(ac.aclose())


@pytest.fixture(autouse=True)
def mock_admin_user(test_app):
    """Override get_current_user for all integration tests."""
    test_app.dependency_overrides[get_current_user] = lambda: ADMIN_USER
    yield
    test_app.dependency_overrides.pop(get_current_user, None)
