import uuid

from app.brokers.base import BaseBroker, OrderRequest, OrderResult


class PaperBroker(BaseBroker):
    """Simulated broker. Nothing here ever reaches a real exchange."""

    name = "paper"

    def login(self) -> None:
        return None

    def place_order(self, request: OrderRequest) -> OrderResult:
        return OrderResult(broker_order_id=f"PAPER-{uuid.uuid4().hex[:12]}")

    def positions(self) -> list[dict]:
        return []
