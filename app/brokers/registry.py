from app.brokers.angel_one import AngelOneBroker
from app.brokers.base import BaseBroker, BrokerError
from app.brokers.dhan import DhanBroker
from app.brokers.paper import PaperBroker
from app.brokers.zerodha import ZerodhaBroker

# To add a broker: write an adapter that subclasses BaseBroker and list it here.
BROKERS: dict[str, type[BaseBroker]] = {
    AngelOneBroker.name: AngelOneBroker,
    DhanBroker.name: DhanBroker,
    ZerodhaBroker.name: ZerodhaBroker,
}


def get_broker_class(name: str) -> type[BaseBroker]:
    try:
        return BROKERS[name]
    except KeyError as exc:
        raise BrokerError(f"Unsupported broker: {name}") from exc


def create_broker(name: str, credentials: dict[str, str], mode: str) -> BaseBroker:
    """Build the adapter for an account. Paper accounts always get the simulator."""
    if mode == "paper":
        return PaperBroker(credentials)
    return get_broker_class(name)(credentials)
