from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.database import Base, SessionLocal, engine
from app.main import app
from app.models.user import Role

client = TestClient(app)


def setup_function() -> None:
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        db.add(Role(name="normal_user"))
        db.commit()


def teardown_function() -> None:
    Base.metadata.drop_all(bind=engine)


def test_register_login_refresh_me() -> None:
    register_response = client.post(
        "/auth/register",
        json={
            "email": "trader@example.com",
            "full_name": "Test Trader",
            "password": "A-secure-password-123",
        },
    )
    assert register_response.status_code == 201
    assert register_response.json()["roles"] == ["normal_user"]

    login_response = client.post(
        "/auth/login",
        json={
            "email": "trader@example.com",
            "password": "A-secure-password-123",
        },
    )
    assert login_response.status_code == 200
    tokens = login_response.json()

    refresh_response = client.post(
        "/auth/refresh",
        json={"refresh_token": tokens["refresh_token"]},
    )
    assert refresh_response.status_code == 200
    refreshed = refresh_response.json()

    replay_response = client.post(
        "/auth/refresh",
        json={"refresh_token": tokens["refresh_token"]},
    )
    assert replay_response.status_code == 401
    assert replay_response.json()["error"]["code"] == "AUTHENTICATION_REQUIRED"

    me_response = client.get(
        "/auth/me",
        headers={"Authorization": f"Bearer {refreshed['access_token']}"},
    )
    assert me_response.status_code == 200
    assert me_response.json()["email"] == "trader@example.com"


def test_invalid_login_is_rejected() -> None:
    response = client.post(
        "/auth/login",
        json={"email": "missing@example.com", "password": "wrong-password"},
    )
    assert response.status_code == 401
    assert response.json() == {
        "success": False,
        "message": "Invalid credentials",
        "error": {"code": "AUTHENTICATION_REQUIRED", "details": {}},
    }


def test_registration_requires_normal_user_role() -> None:
    with SessionLocal() as db:
        role = db.scalar(select(Role).where(Role.name == "normal_user"))
        assert role is not None
        db.delete(role)
        db.commit()

    response = client.post(
        "/auth/register",
        json={
            "email": "trader@example.com",
            "full_name": "Test Trader",
            "password": "A-secure-password-123",
        },
    )
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "SERVICE_UNAVAILABLE"


def test_duplicate_registration_and_invalid_input_use_error_envelope() -> None:
    payload = {
        "email": "trader@example.com",
        "full_name": "Test Trader",
        "password": "A-secure-password-123",
    }
    assert client.post("/auth/register", json=payload).status_code == 201

    duplicate = client.post("/auth/register", json=payload)
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "RESOURCE_CONFLICT"

    invalid = client.post(
        "/auth/register",
        json={"email": "bad-email", "full_name": "X", "password": "short"},
    )
    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == "VALIDATION_ERROR"


def test_logout_revokes_refresh_token() -> None:
    client.post(
        "/auth/register",
        json={
            "email": "trader@example.com",
            "full_name": "Test Trader",
            "password": "A-secure-password-123",
        },
    )
    login_response = client.post(
        "/auth/login",
        json={"email": "trader@example.com", "password": "A-secure-password-123"},
    )
    refresh_token = login_response.json()["refresh_token"]

    logout_response = client.post("/auth/logout", json={"refresh_token": refresh_token})
    assert logout_response.status_code == 204
    assert logout_response.content == b""

    refresh_response = client.post("/auth/refresh", json={"refresh_token": refresh_token})
    assert refresh_response.status_code == 401


@pytest.mark.skipif(
    engine.dialect.name != "postgresql",
    reason="Concurrent refresh-token rotation requires PostgreSQL",
)
def test_concurrent_refresh_requests_only_rotate_token_once() -> None:
    client.post(
        "/auth/register",
        json={
            "email": "trader@example.com",
            "full_name": "Test Trader",
            "password": "A-secure-password-123",
        },
    )
    login_response = client.post(
        "/auth/login",
        json={"email": "trader@example.com", "password": "A-secure-password-123"},
    )
    refresh_token = login_response.json()["refresh_token"]

    def refresh_once() -> int:
        with TestClient(app) as concurrent_client:
            response = concurrent_client.post(
                "/auth/refresh",
                json={"refresh_token": refresh_token},
            )
            return response.status_code

    with ThreadPoolExecutor(max_workers=2) as executor:
        statuses = list(executor.map(lambda _: refresh_once(), range(2)))

    assert sorted(statuses) == [200, 401]


def test_routes_do_not_use_an_api_prefix() -> None:
    assert all(not path.startswith("/api") for path in app.openapi()["paths"])
    openapi = app.openapi()
    assert openapi["paths"]["/auth/me"]["get"]["security"] == [{"HTTPBearer": []}]
    assert "ErrorResponse" in openapi["components"]["schemas"]


def test_current_user_requires_bearer_authentication() -> None:
    response = client.get("/auth/me")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "AUTHENTICATION_REQUIRED"
