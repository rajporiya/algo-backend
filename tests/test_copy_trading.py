from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.database import Base, SessionLocal, engine
from app.main import app
from app.models.user import Role, User
from app.services.copy_trading import scaled_quantity

client = TestClient(app)
PASSWORD = "A-secure-password-123"


def setup_function() -> None:
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        db.add_all([Role(name="normal_user"), Role(name="super_admin")])
        db.commit()


def teardown_function() -> None:
    Base.metadata.drop_all(bind=engine)


def make_user(email: str, admin: bool = False) -> dict[str, str]:
    client.post(
        "/auth/register", json={"email": email, "full_name": "Test User", "password": PASSWORD}
    )
    if admin:
        with SessionLocal() as db:
            user = db.scalar(select(User).where(User.email == email))
            user.roles = [db.scalar(select(Role).where(Role.name == "super_admin"))]
            db.commit()
    token = client.post("/auth/login", json={"email": email, "password": PASSWORD}).json()[
        "access_token"
    ]
    return {"Authorization": f"Bearer {token}"}


def connect_paper_account(headers: dict[str, str], code: str) -> str:
    response = client.post(
        "/brokers/accounts",
        json={"broker": "dhan", "client_code": code, "mode": "paper"},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def make_strategy(admin: dict[str, str]) -> str:
    response = client.post("/strategies", json={"name": "Nifty Momentum"}, headers=admin)
    assert response.status_code == 201, response.text
    return response.json()["id"]


SIGNAL = {"symbol": "SBIN-EQ", "side": "BUY", "quantity": 10, "idempotency_key": "sig-1"}


def test_scaled_quantity_rounds_down_and_caps() -> None:
    assert scaled_quantity(10, Decimal("2.5"), None) == 25
    assert scaled_quantity(10, Decimal("0.15"), None) == 1
    assert scaled_quantity(10, Decimal("0.05"), None) == 0
    assert scaled_quantity(10, Decimal("5"), 20) == 20


def test_signal_is_copied_to_every_subscribed_client() -> None:
    admin = make_user("admin@example.com", admin=True)
    strategy_id = make_strategy(admin)

    clients = {}
    for index, multiplier in enumerate(["1", "2.5"]):
        headers = make_user(f"client{index}@example.com")
        account_id = connect_paper_account(headers, f"C{index}")
        subscribed = client.post(
            f"/strategies/{strategy_id}/subscriptions",
            json={"broker_account_id": account_id, "quantity_multiplier": multiplier},
            headers=headers,
        )
        assert subscribed.status_code == 201, subscribed.text
        clients[account_id] = multiplier

    response = client.post(f"/strategies/{strategy_id}/signals", json=SIGNAL, headers=admin)
    assert response.status_code == 201, response.text
    orders = response.json()["orders"]

    assert len(orders) == 2
    assert {order["status"] for order in orders} == {"placed"}
    assert all(order["broker_order_id"].startswith("PAPER-") for order in orders)
    quantities = {order["broker_account_id"]: order["quantity"] for order in orders}
    assert sorted(quantities.values()) == [10, 25]


def test_same_idempotency_key_never_places_twice() -> None:
    admin = make_user("admin@example.com", admin=True)
    strategy_id = make_strategy(admin)
    headers = make_user("client@example.com")
    account_id = connect_paper_account(headers, "C1")
    client.post(
        f"/strategies/{strategy_id}/subscriptions",
        json={"broker_account_id": account_id},
        headers=headers,
    )

    first = client.post(f"/strategies/{strategy_id}/signals", json=SIGNAL, headers=admin).json()
    second = client.post(f"/strategies/{strategy_id}/signals", json=SIGNAL, headers=admin).json()

    assert first["id"] == second["id"]
    assert len(second["orders"]) == 1


def test_one_failing_client_does_not_stop_the_others(monkeypatch) -> None:
    from app.brokers.paper import PaperBroker

    original = PaperBroker.place_order

    def flaky(self, request):
        if self.credentials.get("fail") == "yes":
            raise RuntimeError("broker is down")
        return original(self, request)

    monkeypatch.setattr(PaperBroker, "place_order", flaky)

    admin = make_user("admin@example.com", admin=True)
    strategy_id = make_strategy(admin)
    for index, fail in enumerate(["yes", "no"]):
        headers = make_user(f"client{index}@example.com")
        account = client.post(
            "/brokers/accounts",
            json={
                "broker": "dhan",
                "client_code": f"C{index}",
                "mode": "paper",
                "credentials": {"fail": fail},
            },
            headers=headers,
        ).json()
        client.post(
            f"/strategies/{strategy_id}/subscriptions",
            json={"broker_account_id": account["id"]},
            headers=headers,
        )

    orders = client.post(f"/strategies/{strategy_id}/signals", json=SIGNAL, headers=admin).json()[
        "orders"
    ]
    assert sorted(order["status"] for order in orders) == ["failed", "placed"]


def test_live_account_is_blocked_while_live_trading_is_disabled() -> None:
    admin = make_user("admin@example.com", admin=True)
    strategy_id = make_strategy(admin)
    headers = make_user("client@example.com")
    account = client.post(
        "/brokers/accounts",
        json={
            "broker": "dhan",
            "client_code": "LIVE1",
            "mode": "live",
            "credentials": {"client_id": "1", "access_token": "x"},
        },
        headers=headers,
    ).json()
    client.post(
        f"/strategies/{strategy_id}/subscriptions",
        json={"broker_account_id": account["id"]},
        headers=headers,
    )

    orders = client.post(f"/strategies/{strategy_id}/signals", json=SIGNAL, headers=admin).json()[
        "orders"
    ]
    assert orders[0]["status"] == "failed"
    assert orders[0]["error"] == "Live trading is disabled"


def test_kill_switch_and_permissions() -> None:
    admin = make_user("admin@example.com", admin=True)
    strategy_id = make_strategy(admin)
    normal = make_user("client@example.com")

    forbidden = client.post(f"/strategies/{strategy_id}/signals", json=SIGNAL, headers=normal)
    assert forbidden.status_code == 403

    client.patch(f"/strategies/{strategy_id}", json={"is_active": False}, headers=admin)
    blocked = client.post(f"/strategies/{strategy_id}/signals", json=SIGNAL, headers=admin)
    assert blocked.status_code == 409


def test_credentials_are_encrypted_and_never_returned() -> None:
    headers = make_user("client@example.com")
    response = client.post(
        "/brokers/accounts",
        json={
            "broker": "angel_one",
            "client_code": "A123",
            "mode": "live",
            "credentials": {
                "api_key": "k",
                "client_code": "A123",
                "pin": "1234",
                "totp_secret": "SECRETSECRET",
            },
        },
        headers=headers,
    )
    assert response.status_code == 201
    assert "credentials" not in response.json()
    assert "1234" not in response.text

    from app.models.broker import BrokerAccount

    with SessionLocal() as db:
        stored = db.scalar(select(BrokerAccount)).encrypted_credentials
    assert "SECRETSECRET" not in stored and "1234" not in stored


def test_a_user_cannot_use_someone_elses_broker_account() -> None:
    admin = make_user("admin@example.com", admin=True)
    strategy_id = make_strategy(admin)
    owner = make_user("owner@example.com")
    thief = make_user("thief@example.com")
    account_id = connect_paper_account(owner, "C1")

    response = client.post(
        f"/strategies/{strategy_id}/subscriptions",
        json={"broker_account_id": account_id},
        headers=thief,
    )
    assert response.status_code == 404


def test_only_admins_can_list_switched_off_strategies() -> None:
    admin = make_user("admin@example.com", admin=True)
    normal = make_user("client@example.com")
    strategy_id = make_strategy(admin)
    client.patch(f"/strategies/{strategy_id}", json={"is_active": False}, headers=admin)

    assert client.get("/strategies?include_inactive=true", headers=normal).json() == []
    assert client.get("/strategies", headers=admin).json() == []
    assert len(client.get("/strategies?include_inactive=true", headers=admin).json()) == 1


def test_my_subscriptions_lists_only_my_own() -> None:
    admin = make_user("admin@example.com", admin=True)
    strategy_id = make_strategy(admin)
    mine = make_user("mine@example.com")
    other = make_user("other@example.com")
    for headers, code in ((mine, "M1"), (other, "O1")):
        client.post(
            f"/strategies/{strategy_id}/subscriptions",
            json={"broker_account_id": connect_paper_account(headers, code)},
            headers=headers,
        )

    response = client.get("/strategies/subscriptions/mine", headers=mine)
    assert response.status_code == 200
    assert len(response.json()) == 1


def test_missing_live_credentials_are_rejected() -> None:
    headers = make_user("client@example.com")
    response = client.post(
        "/brokers/accounts",
        json={"broker": "dhan", "client_code": "D1", "mode": "live", "credentials": {}},
        headers=headers,
    )
    assert response.status_code == 422


# --- Zerodha daily login -------------------------------------------------------------


class FakeKite:
    """Stands in for the real Zerodha SDK so no network call is made."""

    placed: list[dict] = []

    def generate_session(self, request_token, api_secret):
        assert request_token == "tok123" and api_secret == "secret"
        return {"access_token": "access-today"}

    def set_access_token(self, token):
        assert token == "access-today"

    def profile(self):
        return {"user_id": "AB1234"}

    def place_order(self, **params):
        FakeKite.placed.append(params)
        return "Z-ORDER-1"


def make_zerodha_account(headers: dict[str, str]) -> str:
    response = client.post(
        "/brokers/accounts",
        json={
            "broker": "zerodha",
            "client_code": "AB1234",
            "mode": "live",
            "credentials": {"api_key": "key", "api_secret": "secret"},
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    assert response.json()["login_required"] is True
    return response.json()["id"]


def test_next_token_expiry_is_the_coming_6am_ist() -> None:
    from datetime import datetime, timezone

    from app.brokers.zerodha import next_token_expiry

    # 10:00 IST on 2 Dec -> expires 06:00 IST on 3 Dec (= 00:30 UTC)
    assert next_token_expiry(datetime(2026, 12, 2, 4, 30, tzinfo=timezone.utc)) == datetime(
        2026, 12, 3, 0, 30, tzinfo=timezone.utc
    )
    # 03:00 IST on 3 Dec -> still expires at 06:00 IST the same day
    assert next_token_expiry(datetime(2026, 12, 2, 21, 30, tzinfo=timezone.utc)) == datetime(
        2026, 12, 3, 0, 30, tzinfo=timezone.utc
    )


def test_zerodha_login_url_and_daily_session(monkeypatch) -> None:
    from app.brokers.zerodha import ZerodhaBroker

    monkeypatch.setattr(ZerodhaBroker, "_create_client", lambda self: FakeKite())
    headers = make_user("client@example.com")
    account_id = make_zerodha_account(headers)

    url = client.get(f"/brokers/accounts/{account_id}/zerodha/login-url", headers=headers)
    assert url.status_code == 200
    assert url.json()["url"].startswith("https://kite.zerodha.com/connect/login?")
    assert "api_key=key" in url.json()["url"]

    session = client.post(
        f"/brokers/accounts/{account_id}/zerodha/session",
        json={"request_token": "tok123"},
        headers=headers,
    )
    assert session.status_code == 200, session.text
    assert session.json()["login_required"] is False
    assert session.json()["token_expires_at"] is not None
    assert "access-today" not in session.text


def test_zerodha_order_fails_before_login_and_works_after(monkeypatch) -> None:
    from app.brokers.zerodha import ZerodhaBroker

    monkeypatch.setattr(ZerodhaBroker, "_create_client", lambda self: FakeKite())
    monkeypatch.setenv("LIVE_TRADING_ENABLED", "true")
    from app.core.config import get_settings

    get_settings.cache_clear()
    try:
        admin = make_user("admin@example.com", admin=True)
        strategy_id = make_strategy(admin)
        headers = make_user("client@example.com")
        account_id = make_zerodha_account(headers)
        client.post(
            f"/strategies/{strategy_id}/subscriptions",
            json={"broker_account_id": account_id},
            headers=headers,
        )
        FakeKite.placed.clear()

        before = client.post(f"/strategies/{strategy_id}/signals", json=SIGNAL, headers=admin)
        assert before.json()["orders"][0]["status"] == "failed"
        assert "login required" in before.json()["orders"][0]["error"]
        assert FakeKite.placed == []

        client.post(
            f"/brokers/accounts/{account_id}/zerodha/session",
            json={"request_token": "tok123"},
            headers=headers,
        )
        after = client.post(
            f"/strategies/{strategy_id}/signals",
            json={**SIGNAL, "idempotency_key": "sig-2"},
            headers=admin,
        )
        order = after.json()["orders"][0]
        assert order["status"] == "placed" and order["broker_order_id"] == "Z-ORDER-1"
        assert FakeKite.placed[0]["product"] == "MIS"
        assert FakeKite.placed[0]["transaction_type"] == "BUY"
    finally:
        monkeypatch.delenv("LIVE_TRADING_ENABLED")
        get_settings.cache_clear()


def test_zerodha_login_is_only_for_the_owner_and_live_zerodha_accounts() -> None:
    owner = make_user("owner@example.com")
    thief = make_user("thief@example.com")
    account_id = make_zerodha_account(owner)

    url = f"/brokers/accounts/{account_id}/zerodha/login-url"
    assert client.get(url, headers=thief).status_code == 404

    paper_id = connect_paper_account(owner, "P1")
    paper_url = f"/brokers/accounts/{paper_id}/zerodha/login-url"
    assert client.get(paper_url, headers=owner).status_code == 400
