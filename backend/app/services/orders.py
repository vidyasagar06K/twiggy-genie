import math

from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import select, func
from sqlalchemy.orm import Session

from backend.app.models import (
    User,
    Order,
    OrderItem,
    OrderEvent,
)

from backend.app.schemas.order import (
    OrderTrackingResponse,
    OrderItemResponse,
    OrderEventResponse,
    OrderHistoryResponse,
    CancelOrderRequest,
)

from backend.app.services.cart import CartError
from backend.app.services.checkout import utc_now


STATUS_SEQUENCE = (
    "PLACED",
    "ACCEPTED",
    "PREPARING",
    "OUT_FOR_DELIVERY",
    "DELIVERED",
)

CANCELLABLE_STATUSES = {
    "PLACED",
    "ACCEPTED",
}

TERMINAL_STATUSES = {
    "DELIVERED",
    "CANCELLED",
}

# Accelerated timing for the demonstration.
SIMULATION_SECONDS_PER_ETA_MINUTE = 3
MIN_SIMULATION_SECONDS = 120


def get_status_schedule(
    order: Order,
) -> list[tuple[str, datetime]]:
    """
    Calculate deterministic transition times
    using the order placement time and ETA.
    """

    duration = max(
        MIN_SIMULATION_SECONDS,
        order.eta_minutes
        * SIMULATION_SECONDS_PER_ETA_MINUTE,
    )

    return [
        (
            "ACCEPTED",
            order.placed_at + timedelta(
                seconds=duration // 10
            ),
        ),
        (
            "PREPARING",
            order.placed_at + timedelta(
                seconds=duration * 3 // 10
            ),
        ),
        (
            "OUT_FOR_DELIVERY",
            order.placed_at + timedelta(
                seconds=duration * 3 // 4
            ),
        ),
        (
            "DELIVERED",
            order.placed_at + timedelta(
                seconds=duration
            ),
        ),
    ]


def get_locked_order(
    db: Session,
    user: User,
    order_id: UUID,
) -> Order:

    order = db.scalar(
        select(Order)
        .where(
            Order.id == order_id,
            Order.user_id == user.id,
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )

    if order is None:

        raise CartError(
            code="ORDER_NOT_FOUND",
            message="Order not found.",
            status_code=404,
        )

    return order


def get_order_events(
    db: Session,
    order: Order,
) -> list[OrderEvent]:

    return list(
        db.scalars(
            select(OrderEvent)
            .where(
                OrderEvent.order_id == order.id
            )
            .order_by(
                OrderEvent.sequence
            )
        ).all()
    )


def advance_order_status(
    db: Session,
    order: Order,
    now: datetime,
) -> list[OrderEvent]:
    """
    Advance all due transitions and persist
    every intermediate status event.

    Must be called while holding the order row lock.
    """

    events = get_order_events(
        db,
        order,
    )

    if order.status in TERMINAL_STATUSES:

        return events

    current_index = STATUS_SEQUENCE.index(
        order.status
    )

    sequence = (
        events[-1].sequence
        if events else 0
    )

    for status, scheduled_at in get_status_schedule(order):

        next_index = STATUS_SEQUENCE.index(
            status
        )

        # Skip transitions that already occurred.
        if next_index <= current_index:

            continue

        # Stop when the next transition is not due.
        if scheduled_at > now:

            break

        sequence += 1

        event = OrderEvent(
            order_id=order.id,
            sequence=sequence,
            status=status,
            occurred_at=scheduled_at,
        )

        db.add(event)

        events.append(event)

        order.status = status

        current_index = next_index

    return events


def build_order_response(
    db: Session,
    order: Order,
    events: list[OrderEvent],
    now: datetime,
) -> OrderTrackingResponse:

    items = db.scalars(
        select(OrderItem)
        .where(
            OrderItem.order_id == order.id
        )
        .order_by(
            OrderItem.dish_id
        )
    ).all()

    item_responses = [
        OrderItemResponse(
            dish_id=item.dish_id,
            dish_name=item.dish_name,
            quantity=item.quantity,
            unit_price=item.unit_price,
            line_total=(
                item.unit_price * item.quantity
            ),
            veg_type=item.veg_type,
            jain_friendly=item.jain_friendly,
            spice_level=item.spice_level,
            allergens=list(item.allergens),
        )
        for item in items
    ]

    event_responses = [
        OrderEventResponse(
            sequence=event.sequence,
            status=event.status,
            occurred_at=event.occurred_at,
        )
        for event in events
    ]

    schedule = get_status_schedule(
        order
    )

    simulation_delivery_at = schedule[-1][1]

    next_status = None
    next_status_at = None
    remaining_seconds = 0

    if order.status == "CANCELLED":

        simulation_delivery_at = None

    elif order.status != "DELIVERED":

        current_index = STATUS_SEQUENCE.index(
            order.status
        )

        for status, scheduled_at in schedule:

            if (
                STATUS_SEQUENCE.index(status)
                > current_index
            ):

                next_status = status
                next_status_at = scheduled_at

                break

        remaining_seconds = max(
            0,
            math.ceil(
                (
                    simulation_delivery_at - now
                ).total_seconds()
            ),
        )

    return OrderTrackingResponse(
        order_id=order.id,
        restaurant_id=order.restaurant_id,
        restaurant_name=order.restaurant_name,
        items=item_responses,
        total=order.total,
        eta_minutes=order.eta_minutes,
        status=order.status,
        delivery_city=order.delivery_city,
        delivery_address=order.delivery_address,
        placed_at=order.placed_at,
        cancelled_at=order.cancelled_at,
        cancellation_reason=order.cancellation_reason,
        events=event_responses,
        can_cancel=(
            order.status in CANCELLABLE_STATUSES
        ),
        simulation_delivery_at=simulation_delivery_at,
        remaining_simulation_seconds=remaining_seconds,
        next_status=next_status,
        next_status_at=next_status_at,
    )


def track_order(
    db: Session,
    user: User,
    order_id: UUID,
) -> OrderTrackingResponse:

    try:

        order = get_locked_order(
            db,
            user,
            order_id,
        )

        now = utc_now()

        events = advance_order_status(
            db,
            order,
            now,
        )

        response = build_order_response(
            db,
            order,
            events,
            now,
        )

        db.commit()

        return response

    except Exception:

        db.rollback()
        raise


def list_orders(
    db: Session,
    user: User,
    limit: int = 20,
    offset: int = 0,
) -> OrderHistoryResponse:

    try:

        total_count = db.scalar(
            select(func.count())
            .select_from(Order)
            .where(
                Order.user_id == user.id
            )
        ) or 0

        statement = (
            select(Order)
            .where(
                Order.user_id == user.id
            )
            .order_by(
                Order.placed_at.desc(),
                Order.id.desc(),
            )
            .offset(offset)
            .limit(limit)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        orders = db.scalars(
            statement
        ).all()

        now = utc_now()

        responses = []

        for order in orders:

            events = advance_order_status(
                db,
                order,
                now,
            )

            responses.append(
                build_order_response(
                    db,
                    order,
                    events,
                    now,
                )
            )

        response = OrderHistoryResponse(
            orders=responses,
            total_count=total_count,
            limit=limit,
            offset=offset,
        )

        db.commit()

        return response

    except Exception:

        db.rollback()
        raise


def cancel_order(
    db: Session,
    user: User,
    order_id: UUID,
    requested: CancelOrderRequest,
) -> OrderTrackingResponse:

    try:

        order = get_locked_order(
            db,
            user,
            order_id,
        )

        now = utc_now()

        # Bring the status up to date before checking
        # whether cancellation is permitted.
        events = advance_order_status(
            db,
            order,
            now,
        )

        # Repeated cancellation returns the existing
        # cancelled order without creating another event.
        if order.status == "CANCELLED":

            response = build_order_response(
                db,
                order,
                events,
                now,
            )

            db.commit()

            return response

        if order.status not in CANCELLABLE_STATUSES:

            raise CartError(
                code="ORDER_NOT_CANCELLABLE",
                message=(
                    "Order cannot be cancelled "
                    f"because its current status is "
                    f"{order.status}."
                ),
                status_code=409,
            )

        sequence = (
            events[-1].sequence + 1
            if events else 1
        )

        order.status = "CANCELLED"
        order.cancelled_at = now

        order.cancellation_reason = (
            requested.reason.strip() or None
            if requested.reason
            else None
        )

        event = OrderEvent(
            order_id=order.id,
            sequence=sequence,
            status="CANCELLED",
            occurred_at=now,
        )

        db.add(event)

        events.append(event)

        response = build_order_response(
            db,
            order,
            events,
            now,
        )

        db.commit()

        return response

    except Exception:

        db.rollback()
        raise