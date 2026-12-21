import uuid
from datetime import datetime

from sqlalchemy import (
    String,
    Integer,
    Float,
    Boolean,
    Text,
    DateTime,
    ForeignKey,
    CheckConstraint,
    UniqueConstraint,
    Index,
    Uuid,
    func,
)

from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.database import Base


class OrderConfirmation(Base):

    __tablename__ = "order_confirmations"

    __table_args__ = (
        CheckConstraint(
            "stage IN ('INITIAL', 'HIGH_VALUE_SECOND')",
            name="ck_order_confirmation_stage",
        ),
        CheckConstraint(
            "amount > 0",
            name="ck_order_confirmation_amount",
        ),
    )

    token_hash: Mapped[str] = mapped_column(
        String(64),
        primary_key=True,
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    cart_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("carts.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    cart_version: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    profile_version: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    snapshot_hash: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
    )

    amount: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    stage: Mapped[str] = mapped_column(
        String(25),
        nullable=False,
        default="INITIAL",
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )

    used_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )


class Order(Base):

    __tablename__ = "orders"

    __table_args__ = (
        CheckConstraint(
            """
            status IN (
                'PLACED',
                'ACCEPTED',
                'PREPARING',
                'OUT_FOR_DELIVERY',
                'DELIVERED',
                'CANCELLED'
            )
            """,
            name="ck_order_status",
        ),
        CheckConstraint(
            "total > 0",
            name="ck_order_total",
        ),
        CheckConstraint(
            "eta_minutes >= 0",
            name="ck_order_eta",
        ),
        Index(
            "ix_orders_user_placed_at",
            "user_id",
            "placed_at",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )

    restaurant_id: Mapped[str] = mapped_column(
        String(4),
        ForeignKey("restaurants.id", ondelete="RESTRICT"),
        nullable=False,
    )

    confirmation_hash: Mapped[str] = mapped_column(
        String(64),
        ForeignKey(
            "order_confirmations.token_hash",
            ondelete="RESTRICT",
        ),
        unique=True,
        nullable=False,
    )

    restaurant_name: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    total: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    eta_minutes: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    status: Mapped[str] = mapped_column(
        String(25),
        default="PLACED",
        nullable=False,
    )

    delivery_city: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
    )

    delivery_address: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    delivery_lat: Mapped[float] = mapped_column(
        Float,
        nullable=False,
    )

    delivery_lng: Mapped[float] = mapped_column(
        Float,
        nullable=False,
    )

    placed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    cancelled_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    cancellation_reason: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )


class OrderItem(Base):

    __tablename__ = "order_items"

    __table_args__ = (
        CheckConstraint(
            "quantity BETWEEN 1 AND 99",
            name="ck_order_item_quantity",
        ),
        CheckConstraint(
            "unit_price > 0",
            name="ck_order_item_price",
        ),
    )

    order_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("orders.id", ondelete="CASCADE"),
        primary_key=True,
    )

    dish_id: Mapped[str] = mapped_column(
        String(5),
        ForeignKey("dishes.id", ondelete="RESTRICT"),
        primary_key=True,
    )

    dish_name: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    quantity: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    unit_price: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    veg_type: Mapped[str] = mapped_column(
        String(10),
        nullable=False,
    )

    jain_friendly: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
    )

    spice_level: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    allergens: Mapped[list[str]] = mapped_column(
        ARRAY(String(30)),
        nullable=False,
    )


class OrderEvent(Base):

    __tablename__ = "order_events"

    __table_args__ = (
        UniqueConstraint(
            "order_id",
            "sequence",
            name="uq_order_event_sequence",
        ),
        CheckConstraint(
            "sequence > 0",
            name="ck_order_event_sequence",
        ),
        CheckConstraint(
            """
            status IN (
                'PLACED',
                'ACCEPTED',
                'PREPARING',
                'OUT_FOR_DELIVERY',
                'DELIVERED',
                'CANCELLED'
            )
            """,
            name="ck_order_event_status",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    order_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("orders.id", ondelete="CASCADE"),
        nullable=False,
    )

    sequence: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    status: Mapped[str] = mapped_column(
        String(25),
        nullable=False,
    )

    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )