import uuid
from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class BrokerInfo(BaseModel):
    name: str
    required_credentials: list[str]


class BrokerAccountCreate(BaseModel):
    broker: str = Field(min_length=1, max_length=30)
    client_code: str = Field(min_length=1, max_length=100)
    label: str | None = Field(default=None, max_length=100)
    mode: Literal["paper", "live"] = "paper"
    credentials: dict[str, str] = Field(default_factory=dict)


class BrokerAccountResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    broker: str
    client_code: str
    label: str | None
    mode: str
    status: str
    last_login_at: datetime | None
    token_expires_at: datetime | None
    login_required: bool


class BrokerTestResponse(BaseModel):
    ok: bool
    message: str


class LoginUrlResponse(BaseModel):
    url: str


class SessionRequest(BaseModel):
    request_token: str = Field(min_length=1, max_length=200)


class StrategyCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    description: str | None = None


class StrategyUpdate(BaseModel):
    is_active: bool


class StrategyResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    description: str | None
    is_active: bool


class SubscribeRequest(BaseModel):
    broker_account_id: uuid.UUID
    quantity_multiplier: Decimal = Field(default=Decimal("1"), gt=0, le=1000, decimal_places=2)
    max_quantity: int | None = Field(default=None, gt=0)


class SubscriptionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    strategy_id: uuid.UUID
    broker_account_id: uuid.UUID
    quantity_multiplier: Decimal
    max_quantity: int | None
    is_active: bool


class SignalCreate(BaseModel):
    symbol: str = Field(min_length=1, max_length=50)
    exchange: Literal["NSE", "BSE", "NFO", "MCX"] = "NSE"
    side: Literal["BUY", "SELL"]
    quantity: int = Field(gt=0)
    order_type: Literal["MARKET", "LIMIT"] = "MARKET"
    product_type: Literal["INTRADAY", "DELIVERY"] = "INTRADAY"
    price: Decimal | None = Field(default=None, gt=0)
    instrument_ids: dict[str, str] = Field(default_factory=dict)
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=100)

    @model_validator(mode="after")
    def limit_orders_need_a_price(self) -> "SignalCreate":
        if self.order_type == "LIMIT" and self.price is None:
            raise ValueError("price is required for LIMIT orders")
        return self


class OrderResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    broker_account_id: uuid.UUID
    status: str
    quantity: int
    broker_order_id: str | None
    error: str | None


class SignalResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    strategy_id: uuid.UUID
    symbol: str
    exchange: str
    side: str
    quantity: int
    order_type: str
    product_type: str
    price: Decimal | None
    orders: list[OrderResponse]
