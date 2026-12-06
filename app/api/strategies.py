import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user, require_role
from app.core.database import get_db
from app.models.broker import BrokerAccount, Signal, Strategy, Subscription
from app.models.user import User
from app.schemas.broker import (
    SignalCreate,
    SignalResponse,
    StrategyCreate,
    StrategyResponse,
    StrategyUpdate,
    SubscribeRequest,
    SubscriptionResponse,
)
from app.schemas.common import ERROR_RESPONSES
from app.services.copy_trading import StrategyInactiveError, dispatch_signal

router = APIRouter(prefix="/strategies", tags=["Strategies"])

admin_only = require_role("sub_admin", "super_admin")


def _strategy_or_404(db: Session, strategy_id: uuid.UUID) -> Strategy:
    strategy = db.get(Strategy, strategy_id)
    if strategy is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Strategy not found")
    return strategy


@router.post(
    "",
    response_model=StrategyResponse,
    status_code=status.HTTP_201_CREATED,
    responses=ERROR_RESPONSES,
    summary="Create a strategy (admin)",
)
def create_strategy(
    payload: StrategyCreate,
    db: Session = Depends(get_db),
    admin: User = Depends(admin_only),
) -> Strategy:
    strategy = Strategy(name=payload.name, description=payload.description, created_by=admin.id)
    db.add(strategy)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="A strategy with this name already exists"
        ) from exc
    return strategy


@router.get("", response_model=list[StrategyResponse], summary="List strategies")
def list_strategies(
    include_inactive: bool = False,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> list[Strategy]:
    query = select(Strategy).order_by(Strategy.name)
    # Only admins may see switched-off strategies; everyone else gets active ones.
    if not (include_inactive and user.role_names & {"sub_admin", "super_admin"}):
        query = query.where(Strategy.is_active.is_(True))
    return list(db.scalars(query))


@router.get(
    "/subscriptions/mine",
    response_model=list[SubscriptionResponse],
    summary="List the strategies my broker accounts follow",
)
def my_subscriptions(
    db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> list[Subscription]:
    return list(
        db.scalars(
            select(Subscription)
            .join(BrokerAccount, Subscription.broker_account_id == BrokerAccount.id)
            .where(BrokerAccount.user_id == user.id, Subscription.is_active.is_(True))
            .order_by(Subscription.created_at)
        )
    )


@router.patch(
    "/{strategy_id}",
    response_model=StrategyResponse,
    responses=ERROR_RESPONSES,
    summary="Switch a strategy on or off (admin kill switch)",
)
def update_strategy(
    strategy_id: uuid.UUID,
    payload: StrategyUpdate,
    db: Session = Depends(get_db),
    _admin: User = Depends(admin_only),
) -> Strategy:
    strategy = _strategy_or_404(db, strategy_id)
    strategy.is_active = payload.is_active
    db.commit()
    return strategy


@router.post(
    "/{strategy_id}/subscriptions",
    response_model=SubscriptionResponse,
    status_code=status.HTTP_201_CREATED,
    responses=ERROR_RESPONSES,
    summary="Follow a strategy with one of my broker accounts",
)
def subscribe(
    strategy_id: uuid.UUID,
    payload: SubscribeRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> Subscription:
    strategy = _strategy_or_404(db, strategy_id)
    if not strategy.is_active:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Strategy is not active")

    account = db.get(BrokerAccount, payload.broker_account_id)
    if account is None or account.user_id != user.id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Broker account not found"
        )

    subscription = Subscription(
        strategy_id=strategy.id,
        broker_account_id=account.id,
        quantity_multiplier=payload.quantity_multiplier,
        max_quantity=payload.max_quantity,
    )
    db.add(subscription)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Already following this strategy"
        ) from exc
    return subscription


@router.delete(
    "/{strategy_id}/subscriptions/{broker_account_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=ERROR_RESPONSES,
    summary="Stop following a strategy",
)
def unsubscribe(
    strategy_id: uuid.UUID,
    broker_account_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> None:
    subscription = db.scalar(
        select(Subscription)
        .join(BrokerAccount, Subscription.broker_account_id == BrokerAccount.id)
        .where(
            Subscription.strategy_id == strategy_id,
            Subscription.broker_account_id == broker_account_id,
            BrokerAccount.user_id == user.id,
        )
    )
    if subscription is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Subscription not found")
    db.delete(subscription)
    db.commit()


@router.post(
    "/{strategy_id}/signals",
    response_model=SignalResponse,
    status_code=status.HTTP_201_CREATED,
    responses=ERROR_RESPONSES,
    summary="Send a trade signal to every subscribed client (admin)",
    description=(
        "Copies the trade to every active subscriber, scaled by each client's multiplier. "
        "Send an idempotency_key so a retried request never places the trade twice."
    ),
)
def publish_signal(
    strategy_id: uuid.UUID,
    payload: SignalCreate,
    db: Session = Depends(get_db),
    admin: User = Depends(admin_only),
) -> Signal:
    strategy = _strategy_or_404(db, strategy_id)
    try:
        return dispatch_signal(db, strategy, payload, created_by=admin.id)
    except StrategyInactiveError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Strategy is switched off"
        ) from exc


@router.get(
    "/{strategy_id}/signals/{signal_id}",
    response_model=SignalResponse,
    responses=ERROR_RESPONSES,
    summary="See what happened to a signal for each client (admin)",
)
def get_signal(
    strategy_id: uuid.UUID,
    signal_id: uuid.UUID,
    db: Session = Depends(get_db),
    _admin: User = Depends(admin_only),
) -> Signal:
    signal = db.get(Signal, signal_id)
    if signal is None or signal.strategy_id != strategy_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Signal not found")
    return signal
