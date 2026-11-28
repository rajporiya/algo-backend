from fastapi.testclient import TestClient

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


def test_routes_do_not_use_an_api_prefix() -> None:
    assert all(not path.startswith("/api") for path in app.openapi()["paths"])
