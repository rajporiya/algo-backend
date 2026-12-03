from typing import Any

from app.brokers.base import BaseBroker, BrokerError, OrderRequest, OrderResult

_EXCHANGE_SEGMENTS = {
    "NSE": "NSE_EQ",
    "BSE": "BSE_EQ",
    "NFO": "NSE_FNO",
    "MCX": "MCX_COMM",
}
_PRODUCT_TYPES = {"INTRADAY": "INTRADAY", "DELIVERY": "CNC"}


class DhanBroker(BaseBroker):
    """Dhan adapter, built on the official ``dhanhq`` SDK.

    The client creates an access token in their Dhan account and gives it to us, so
    there is no password login. Needs ``pip install -r requirements-brokers.txt``.
    Test it with Dhan's sandbox or a small real account before enabling live trading:
    it has only been unit-tested with a fake SDK client.
    """

    name = "dhan"
    required_credentials = ("client_id", "access_token")

    def __init__(self, credentials: dict[str, str]) -> None:
        super().__init__(credentials)
        self._client: Any = None

    def _create_client(self) -> Any:
        try:
            import dhanhq as dhan_module
        except ImportError as exc:
            raise BrokerError(
                "Dhan support is not installed (pip install -r requirements-brokers.txt)"
            ) from exc

        client_id = self.credentials["client_id"]
        token = self.credentials["access_token"]
        # Newer SDK versions wrap the credentials in a DhanContext.
        if hasattr(dhan_module, "DhanContext"):
            return dhan_module.dhanhq(dhan_module.DhanContext(client_id, token))
        return dhan_module.dhanhq(client_id, token)

    def login(self) -> None:
        client = self._create_client()
        response = client.get_fund_limits()
        if not isinstance(response, dict) or response.get("status") != "success":
            raise BrokerError("Dhan rejected the client id or access token")
        self._client = client

    def place_order(self, request: OrderRequest) -> OrderResult:
        if self._client is None:
            raise BrokerError("Not logged in")
        if not request.instrument_id:
            raise BrokerError("Dhan needs a security id (instrument_ids.dhan)")

        response = self._client.place_order(
            security_id=request.instrument_id,
            exchange_segment=_EXCHANGE_SEGMENTS[request.exchange],
            transaction_type=request.side,
            quantity=request.quantity,
            order_type=request.order_type,
            product_type=_PRODUCT_TYPES[request.product_type],
            price=float(request.price) if request.price is not None else 0,
        )
        if not isinstance(response, dict) or response.get("status") != "success":
            raise BrokerError(f"Dhan rejected the order: {response}")
        order_id = (response.get("data") or {}).get("orderId")
        if not order_id:
            raise BrokerError("Dhan did not return an order id")
        return OrderResult(broker_order_id=str(order_id))

    def positions(self) -> list[dict]:
        if self._client is None:
            raise BrokerError("Not logged in")
        response = self._client.get_positions() or {}
        return response.get("data") or []
