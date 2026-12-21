from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from backend.app.schemas.cart import CartResponse


OrderStatus = Literal[
    "PLACED",
    "ACCEPTED",
    "PREPARING",
    "OUT_FOR_DELIVERY",
    "DELIVERED",
    "CANCELLED",
]


class PreviewOrderRequest(BaseModel):

    expected_cart_version: int | None = Field(
        default=None,
        ge=0,
    )


class PreviewOrderResponse(BaseModel):

    confirmation_id: str
    expires_at: datetime

    restaurant_name: str

    delivery_city: str
    delivery_address: str | None

    cart: CartResponse
    total: int

    requires_additional_confirmation: bool


class PlaceOrderRequest(BaseModel):

    confirmation_id: str = Field(
        min_length=1,
        max_length=256,
    )


class OrderItemResponse(BaseModel):

    dish_id: str
    dish_name: str

    quantity: int
    unit_price: int
    line_total: int

    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str]


class OrderEventResponse(BaseModel):

    sequence: int
    status: OrderStatus
    occurred_at: datetime


class OrderResponse(BaseModel):

    order_id: UUID

    restaurant_id: str
    restaurant_name: str

    items: list[OrderItemResponse]

    total: int
    eta_minutes: int
    status: OrderStatus

    delivery_city: str
    delivery_address: str | None

    placed_at: datetime

    cancelled_at: datetime | None = None
    cancellation_reason: str | None = None

    events: list[OrderEventResponse] = Field(
        default_factory=list
    )


class PlaceOrderResponse(BaseModel):

    outcome: Literal[
        "placed",
        "additional_confirmation_required",
    ]

    message: str
    total: int

    order: OrderResponse | None = None

    confirmation_id: str | None = None
    expires_at: datetime | None = None

    cart: CartResponse | None = None

class OrderTrackingResponse(OrderResponse):

    can_cancel: bool

    simulation_delivery_at: datetime | None

    remaining_simulation_seconds: int

    next_status: OrderStatus | None = None
    next_status_at: datetime | None = None


class CancelOrderRequest(BaseModel):

    reason: str | None = Field(
        default=None,
        max_length=250,
    )


class OrderHistoryResponse(BaseModel):

    orders: list[OrderTrackingResponse]

    total_count: int
    limit: int
    offset: int