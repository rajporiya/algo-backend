from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlencode

from app.brokers.base import BaseBroker, BrokerError, OrderRequest, OrderResult

LOGIN_URL = "https://kite.zerodha.com/connect/login"
_IST = timezone(timedelta(hours=5, minutes=30))
_PRODUCT_TYPES = {"INTRADAY": "MIS", "DELIVERY": "CNC"}


def login_url(api_key: str) -> str:
    """Where the client is sent to log in to Zerodha."""
    return f"{LOGIN_URL}?{urlencode({'v': '3', 'api_key': api_key})}"


def next_token_expiry(now: datetime | None = None) -> datetime:
    """Zerodha access tokens expire early every morning (around 6 AM IST).

    This is our best estimate, used only to warn the client that a new login is
    needed. If Zerodha rejects an order earlier, that failure is shown instead.
    """
    local = (now or datetime.now(timezone.utc)).astimezone(_IST)
    expiry = local.replace(hour=6, minute=0, second=0, microsecond=0)
    if local >= expiry:
        expiry += timedelta(days=1)
    return expiry.astimezone(timezone.utc)


class ZerodhaBroker(BaseBroker):
    """Zerodha Kite Connect adapter, built on the official ``kiteconnect`` SDK.

    Zerodha cannot be logged in to by a server alone. The client logs in on Zerodha's
    website once a day and is redirected back with a one-time ``request_token``, which
    ``exchange_request_token`` turns into the day's ``access_token``.
    Needs ``pip install -r requirements-brokers.txt``. Test with a small real account
    before enabling live trading: it has only been unit-tested with a fake SDK client.
    """

    name = "zerodha"
    # The access token is added after the client's daily login, so it is not required here.
    required_credentials = ("api_key", "api_secret")

    def __init__(self, credentials: dict[str, str]) -> None:
        super().__init__(credentials)
        self._client: Any = None

    def _create_client(self) -> Any:
        try:
            from kiteconnect import KiteConnect
        except ImportError as exc:
            raise BrokerError(
                "Zerodha support is not installed (pip install -r requirements-brokers.txt)"
            ) from exc
        return KiteConnect(api_key=self.credentials["api_key"])

    def exchange_request_token(self, request_token: str) -> str:
        """Swap the one-time redirect token for today's access token."""
        client = self._create_client()
        try:
            session = client.generate_session(
                request_token, api_secret=self.credentials["api_secret"]
            )
        except Exception as exc:
            raise BrokerError(f"Zerodha login failed: {exc}") from exc
        token = (session or {}).get("access_token")
        if not token:
            raise BrokerError("Zerodha did not return an access token")
        return str(token)

    def login(self) -> None:
        token = self.credentials.get("access_token")
        if not token:
            raise BrokerError("Zerodha login required: the client must log in today")
        client = self._create_client()
        client.set_access_token(token)
        try:
            client.profile()
        except Exception as exc:
            raise BrokerError(
                f"Zerodha login expired: the client must log in again ({exc})"
            ) from exc
        self._client = client

    def place_order(self, request: OrderRequest) -> OrderResult:
        if self._client is None:
            raise BrokerError("Not logged in")
        params: dict[str, Any] = {
            "variety": "regular",
            "exchange": request.exchange,
            "tradingsymbol": request.symbol,
            "transaction_type": request.side,
            "quantity": request.quantity,
            "product": _PRODUCT_TYPES[request.product_type],
            "order_type": request.order_type,
        }
        if request.price is not None:
            params["price"] = float(request.price)
        order_id = self._client.place_order(**params)
        if not order_id:
            raise BrokerError("Zerodha did not return an order id")
        return OrderResult(broker_order_id=str(order_id))

    def positions(self) -> list[dict]:
        if self._client is None:
            raise BrokerError("Not logged in")
        return (self._client.positions() or {}).get("net") or []
