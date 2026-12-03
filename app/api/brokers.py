import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user
from app.brokers.base import BrokerError
from app.brokers.registry import BROKERS, create_broker, get_broker_class
from app.brokers.zerodha import ZerodhaBroker, login_url, next_token_expiry
from app.core.crypto import CredentialCryptoError, decrypt_credentials, encrypt_credentials
from app.core.database import get_db
from app.models.broker import BrokerAccount
from app.models.user import User
from app.schemas.broker import (
    BrokerAccountCreate,
    BrokerAccountResponse,
    BrokerInfo,
    BrokerTestResponse,
    LoginUrlResponse,
    SessionRequest,
)
from app.schemas.common import ERROR_RESPONSES

router = APIRouter(prefix="/brokers", tags=["Brokers"])


def _own_account(db: Session, user: User, account_id: uuid.UUID) -> BrokerAccount:
    account = db.get(BrokerAccount, account_id)
    if account is None or account.user_id != user.id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Broker account not found"
        )
    return account


@router.get("/supported", response_model=list[BrokerInfo], summary="List supported brokers")
def supported_brokers() -> list[BrokerInfo]:
    return [
        BrokerInfo(name=name, required_credentials=list(cls.required_credentials))
        for name, cls in BROKERS.items()
    ]


@router.post(
    "/accounts",
    response_model=BrokerAccountResponse,
    status_code=status.HTTP_201_CREATED,
    responses=ERROR_RESPONSES,
    summary="Connect a broker account",
)
def connect_account(
    payload: BrokerAccountCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> BrokerAccount:
    try:
        broker_class = get_broker_class(payload.broker)
    except BrokerError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    if payload.mode == "live":
        missing = [
            field
            for field in broker_class.required_credentials
            if not payload.credentials.get(field)
        ]
        if missing:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Missing credentials: {', '.join(missing)}",
            )

    try:
        encrypted = encrypt_credentials(payload.credentials)
    except CredentialCryptoError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Broker credential storage is not configured",
        ) from exc

    account = BrokerAccount(
        user_id=user.id,
        broker=payload.broker,
        client_code=payload.client_code,
        label=payload.label,
        mode=payload.mode,
        encrypted_credentials=encrypted,
    )
    db.add(account)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="This broker account is already connected"
        ) from exc
    return account


@router.get("/accounts", response_model=list[BrokerAccountResponse], summary="My broker accounts")
def list_accounts(
    db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> list[BrokerAccount]:
    return list(
        db.scalars(
            select(BrokerAccount)
            .where(BrokerAccount.user_id == user.id)
            .order_by(BrokerAccount.created_at)
        )
    )


@router.delete(
    "/accounts/{account_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=ERROR_RESPONSES,
    summary="Disconnect a broker account",
)
def delete_account(
    account_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> None:
    db.delete(_own_account(db, user, account_id))
    db.commit()


@router.post(
    "/accounts/{account_id}/test-login",
    response_model=BrokerTestResponse,
    responses=ERROR_RESPONSES,
    summary="Check that the broker login works",
)
def test_login(
    account_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> BrokerTestResponse:
    account = _own_account(db, user, account_id)
    try:
        broker = create_broker(
            account.broker, decrypt_credentials(account.encrypted_credentials), account.mode
        )
        broker.login()
    except (BrokerError, CredentialCryptoError) as exc:
        return BrokerTestResponse(ok=False, message=str(exc))

    account.last_login_at = datetime.now(timezone.utc)
    db.commit()
    return BrokerTestResponse(ok=True, message="Login successful")


def _own_zerodha_account(db: Session, user: User, account_id: uuid.UUID) -> BrokerAccount:
    account = _own_account(db, user, account_id)
    if account.broker != ZerodhaBroker.name or account.mode != "live":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only live Zerodha accounts use this login",
        )
    return account


@router.get(
    "/accounts/{account_id}/zerodha/login-url",
    response_model=LoginUrlResponse,
    responses=ERROR_RESPONSES,
    summary="Where to send the client for today's Zerodha login",
)
def zerodha_login_url(
    account_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> LoginUrlResponse:
    account = _own_zerodha_account(db, user, account_id)
    try:
        credentials = decrypt_credentials(account.encrypted_credentials)
    except CredentialCryptoError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Broker credential storage is not configured",
        ) from exc
    return LoginUrlResponse(url=login_url(credentials["api_key"]))


@router.post(
    "/accounts/{account_id}/zerodha/session",
    response_model=BrokerAccountResponse,
    responses=ERROR_RESPONSES,
    summary="Finish today's Zerodha login with the token from the redirect",
    description=(
        "Zerodha redirects the client back with a one-time request_token. "
        "Send it here to get today's access token, which is stored encrypted."
    ),
)
def zerodha_session(
    account_id: uuid.UUID,
    payload: SessionRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> BrokerAccount:
    account = _own_zerodha_account(db, user, account_id)
    try:
        credentials = decrypt_credentials(account.encrypted_credentials)
        broker = ZerodhaBroker(credentials)
        credentials["access_token"] = broker.exchange_request_token(payload.request_token)
        account.encrypted_credentials = encrypt_credentials(credentials)
    except BrokerError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except CredentialCryptoError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Broker credential storage is not configured",
        ) from exc

    now = datetime.now(timezone.utc)
    account.last_login_at = now
    account.token_expires_at = next_token_expiry(now)
    db.commit()
    return account
