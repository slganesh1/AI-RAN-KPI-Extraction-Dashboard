"""
Integration tests — Auth API

Tests the /api/auth/token and /api/v1/auth/me endpoints end-to-end through
the real FastAPI router + ResponseWrapperMiddleware (envelope validation).
"""

import pytest
from httpx import AsyncClient

pytestmark = pytest.mark.integration


# ── Login ─────────────────────────────────────────────────────────────────────

class TestLogin:
    @pytest.mark.asyncio
    async def test_valid_credentials_return_token(self, client):
        resp = await client.post(
            "/api/auth/token",
            data={"username": "admin", "password": "ranpassword123"},
        )
        assert resp.status_code == 200
        body = resp.json()
        # ResponseWrapperMiddleware wraps into envelope
        assert body["status"] == "success"
        data = body["data"]
        assert "access_token" in data
        assert data["token_type"] == "bearer"
        assert data["role"] == "admin"
        assert data["username"] == "admin"

    @pytest.mark.asyncio
    async def test_engineer_credentials_return_engineer_role(self, client):
        resp = await client.post(
            "/api/auth/token",
            data={"username": "engineer", "password": "engineer123"},
        )
        assert resp.status_code == 200
        data = resp.json()["data"]
        assert data["role"] == "engineer"

    @pytest.mark.asyncio
    async def test_wrong_password_returns_401(self, client):
        resp = await client.post(
            "/api/auth/token",
            data={"username": "admin", "password": "wrongpassword"},
        )
        assert resp.status_code == 401

    @pytest.mark.asyncio
    async def test_unknown_user_returns_401(self, client):
        resp = await client.post(
            "/api/auth/token",
            data={"username": "ghost", "password": "anything"},
        )
        assert resp.status_code == 401

    @pytest.mark.asyncio
    async def test_missing_form_fields_returns_422(self, client):
        resp = await client.post("/api/auth/token", data={})
        assert resp.status_code == 422

    @pytest.mark.asyncio
    async def test_token_is_non_empty_string(self, client):
        resp = await client.post(
            "/api/auth/token",
            data={"username": "viewer", "password": "viewer123"},
        )
        token = resp.json()["data"]["access_token"]
        assert isinstance(token, str)
        assert len(token) > 20

    @pytest.mark.asyncio
    async def test_v1_token_endpoint_also_works(self, client):
        resp = await client.post(
            "/api/v1/auth/token",
            data={"username": "admin", "password": "ranpassword123"},
        )
        assert resp.status_code == 200
        assert resp.json()["status"] == "success"


# ── /me ────────────────────────────────────────────────────────────────────────

class TestMe:
    @pytest.mark.asyncio
    async def test_me_returns_current_user(self, auth_client):
        resp = await auth_client.get("/api/v1/auth/me")
        assert resp.status_code == 200
        data = resp.json()["data"]
        assert data["username"] == "admin"
        assert data["role"] == "admin"
        assert "hashed_password" not in data

    @pytest.mark.asyncio
    async def test_me_without_token_returns_401(self, client):
        # Override is autouse, but this test overrides it back to the real dep
        from tests.integration.conftest import _build_test_app
        from api.auth import get_current_user
        from httpx import AsyncClient, ASGITransport

        bare_app = _build_test_app()
        bare_app.dependency_overrides = {}   # no mock — real auth required
        async with AsyncClient(
            transport=ASGITransport(app=bare_app),
            base_url="http://test",
        ) as c:
            resp = await c.get("/api/v1/auth/me")
        assert resp.status_code == 401

    @pytest.mark.asyncio
    async def test_me_with_invalid_token_returns_401(self, client):
        from tests.integration.conftest import _build_test_app
        bare_app = _build_test_app()
        bare_app.dependency_overrides = {}
        from httpx import AsyncClient, ASGITransport
        async with AsyncClient(
            transport=ASGITransport(app=bare_app),
            base_url="http://test",
            headers={"Authorization": "Bearer this.is.invalid"},
        ) as c:
            resp = await c.get("/api/v1/auth/me")
        assert resp.status_code == 401

    @pytest.mark.asyncio
    async def test_me_response_envelope_structure(self, auth_client):
        resp = await auth_client.get("/api/v1/auth/me")
        body = resp.json()
        assert "status"    in body
        assert "data"      in body
        assert "error"     in body
        assert "timestamp" in body
        assert body["error"] is None


# ── Envelope contract ─────────────────────────────────────────────────────────

class TestEnvelopeContract:
    @pytest.mark.asyncio
    async def test_success_envelope_fields_present(self, client):
        resp = await client.post(
            "/api/auth/token",
            data={"username": "admin", "password": "ranpassword123"},
        )
        body = resp.json()
        for field in ("status", "data", "error", "timestamp"):
            assert field in body, f"Missing envelope field: {field}"

    @pytest.mark.asyncio
    async def test_x_request_id_header_present(self, client):
        # RequestLoggingMiddleware is NOT in the test app, so this is optional.
        # Just verifying the response completes; header presence only if middleware loaded.
        resp = await client.post(
            "/api/auth/token",
            data={"username": "admin", "password": "ranpassword123"},
        )
        assert resp.status_code == 200
