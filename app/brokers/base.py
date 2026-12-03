from abc import ABC, abstractmethod
from dataclasses import dataclass
from decimal import Decimal
from typing import ClassVar


class BrokerError(Exception):
    """A broker refused or failed an operation."""


@dataclass(frozen=True)
class OrderRequest:
    symbol: str
    exchange: str  # NSE, BSE, NFO, MCX
    side: str  # BUY or SELL
    quantity: int
    order_type: str  # MARKET or LIMIT
    product_type: str  # INTRADAY or DELIVERY
    price: Decimal | None = None
    instrument_id: str | None = None  # the broker's own token / security id


@dataclass(frozen=True)
class OrderResult:
    broker_order_id: str


class BaseBroker(ABC):
    """Every broker adapter implements this one interface.

    Strategy and copy-trading code only ever talks to this class, so adding a new
    broker means adding one adapter and registering it in ``registry.py``.
    """

    name: ClassVar[str]
    required_credentials: ClassVar[tuple[str, ...]] = ()

    def __init__(self, credentials: dict[str, str]) -> None:
        self.credentials = credentials

    @abstractmethod
    def login(self) -> None:
        """Create a broker session using the client's stored credentials."""

    @abstractmethod
    def place_order(self, request: OrderRequest) -> OrderResult:
        """Place one order and return the broker's order id."""

    @abstractmethod
    def positions(self) -> list[dict]:
        """Return the client's current open positions."""
