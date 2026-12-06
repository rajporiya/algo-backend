from typing import Any

from app.brokers.base import BaseBroker, BrokerError, OrderRequest, OrderResult


class AngelOneBroker(BaseBroker):
    """Angel One SmartAPI adapter, built on the official ``smartapi-python`` SDK.

    Needs ``pip install -r requirements-brokers.txt``. Test it against a small real
    account (or Angel One's support) before enabling live trading: it has only been
    unit-tested with a fake SDK client.
    """

    name = "angel_one"
    required_credentials = ("api_key", "client_code", "pin", "totp_secret")

    def __init__(self, credentials: dict[str, str]) -> None:
        super().__init__(credentials)
        self._client: Any = None

    def _create_client(self) -> Any:
        try:
            from SmartApi import SmartConnect
        except ImportError as exc:
            raise BrokerError(
                "Angel One support is not installed (pip install -r requirements-brokers.txt)"
            ) from exc
        return SmartConnect(self.credentials["api_key"])

    def login(self) -> None:
        try:
            import pyotp
        except ImportError as exc:
            raise BrokerError(
                "pyotp is not installed (pip install -r requirements-brokers.txt)"
            ) from exc

        client = self._create_client()
        totp = pyotp.TOTP(self.credentials["totp_secret"]).now()
        data = client.generateSession(
            self.credentials["client_code"], self.credentials["pin"], totp
        )
        if not data or not data.get("status"):
            raise BrokerError(
                f"Angel One login failed: {(data or {}).get('message', 'no response')}"
            )
        self._client = client

    def place_order(self, request: OrderRequest) -> OrderResult:
        if self._client is None:
            raise BrokerError("Not logged in")
        if not request.instrument_id:
            raise BrokerError("Angel One needs a symbol token (instrument_ids.angel_one)")

        params = {
            "variety": "NORMAL",
            "tradingsymbol": request.symbol,
            "symboltoken": request.instrument_id,
            "transactiontype": request.side,
            "exchange": request.exchange,
            "ordertype": request.order_type,
            "producttype": request.product_type,
            "duration": "DAY",
            "price": str(request.price) if request.price is not None else "0",
            "squareoff": "0",
            "stoploss": "0",
            "quantity": str(request.quantity),
        }
        order_id = self._client.placeOrder(params)
        if not order_id:
            raise BrokerError("Angel One did not return an order id")
        return OrderResult(broker_order_id=str(order_id))

    def positions(self) -> list[dict]:
        if self._client is None:
            raise BrokerError("Not logged in")
        response = self._client.position() or {}
        return response.get("data") or []
