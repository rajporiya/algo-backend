import logging
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from decimal import ROUND_DOWN, Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.brokers.base import BaseBroker, OrderRequest
from app.brokers.registry import create_broker
from app.core.config import get_settings
from app.core.crypto import CredentialCryptoError, decrypt_credentials
from app.models.broker import BrokerAccount, Order, Signal, Strategy, Subscription
from app.models.user import User
from app.schemas.broker import SignalCreate

logger = logging.getLogger(__name__)

MAX_PARALLEL_ORDERS = 8


class StrategyInactiveError(Exception):
    """The strategy is switched off (kill switch), so it accepts no new signals."""


@dataclass
class _Job:
    order: Order
    broker: BaseBroker
    request: OrderRequest


def scaled_quantity(base: int, multiplier: Decimal, max_quantity: int | None) -> int:
    """Client quantity = signal quantity x multiplier, rounded down, capped by max."""
    quantity = int((Decimal(base) * multiplier).to_integral_value(rounding=ROUND_DOWN))
    if max_quantity is not None:
        quantity = min(quantity, max_quantity)
    return quantity


def _execute(job: _Job) -> tuple[str, str | None, str | None]:
    """Runs in a worker thread. Touches only the broker, never the database session."""
    try:
        job.broker.login()
        result = job.broker.place_order(job.request)
    except Exception as exc:  # one client's failure must never stop the others
        logger.warning("order failed for account %s: %s", job.order.broker_account_id, exc)
        return "failed", None, str(exc)[:500]
    return "placed", result.broker_order_id, None


def dispatch_signal(
    db: Session, strategy: Strategy, payload: SignalCreate, created_by: uuid.UUID
) -> Signal:
    """Save a signal and copy it to every client subscribed to the strategy."""
    if not strategy.is_active:
        raise StrategyInactiveError(strategy.name)

    if payload.idempotency_key:
        existing = db.scalar(
            select(Signal).where(Signal.idempotency_key == payload.idempotency_key)
        )
        if existing is not None:
            return existing  # the same signal was already sent: do nothing

    signal = Signal(
        strategy_id=strategy.id,
        symbol=payload.symbol,
        exchange=payload.exchange,
        side=payload.side,
        quantity=payload.quantity,
        order_type=payload.order_type,
        product_type=payload.product_type,
        price=payload.price,
        instrument_ids=payload.instrument_ids,
        idempotency_key=payload.idempotency_key,
        created_by=created_by,
    )
    db.add(signal)
    db.flush()

    rows = db.execute(
        select(Subscription, BrokerAccount)
        .join(BrokerAccount, Subscription.broker_account_id == BrokerAccount.id)
        .join(User, BrokerAccount.user_id == User.id)
        .where(
            Subscription.strategy_id == strategy.id,
            Subscription.is_active.is_(True),
            BrokerAccount.status == "connected",
            User.is_active.is_(True),
            User.is_blocked.is_(False),
        )
    ).all()

    live_allowed = get_settings().live_trading_enabled
    jobs: list[_Job] = []
    orders: list[Order] = []
    for subscription, account in rows:
        quantity = scaled_quantity(
            signal.quantity, subscription.quantity_multiplier, subscription.max_quantity
        )
        order = Order(signal_id=signal.id, broker_account_id=account.id, quantity=quantity)
        orders.append(order)
        db.add(order)

        if quantity < 1:
            order.status, order.error = "skipped", "Quantity rounds down to zero"
            continue
        if account.mode == "live" and not live_allowed:
            order.status, order.error = "failed", "Live trading is disabled"
            continue
        if account.login_required:
            order.status = "failed"
            order.error = "Zerodha login required: the client must log in today"
            continue
        try:
            broker = create_broker(
                account.broker, decrypt_credentials(account.encrypted_credentials), account.mode
            )
        except CredentialCryptoError as exc:
            order.status, order.error = "failed", str(exc)
            continue

        jobs.append(
            _Job(
                order=order,
                broker=broker,
                request=OrderRequest(
                    symbol=signal.symbol,
                    exchange=signal.exchange,
                    side=signal.side,
                    quantity=quantity,
                    order_type=signal.order_type,
                    product_type=signal.product_type,
                    price=signal.price,
                    instrument_id=signal.instrument_ids.get(account.broker),
                ),
            )
        )

    # Save every order row before talking to any broker, so a crash cannot lose the record.
    db.commit()

    if jobs:
        with ThreadPoolExecutor(max_workers=min(MAX_PARALLEL_ORDERS, len(jobs))) as pool:
            outcomes = list(pool.map(_execute, jobs))
        for job, (status, broker_order_id, error) in zip(jobs, outcomes, strict=True):
            job.order.status = status
            job.order.broker_order_id = broker_order_id
            job.order.error = error
        db.commit()

    db.refresh(signal)
    return signal
