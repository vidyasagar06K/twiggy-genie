import hashlib
import json
import secrets
import uuid

from datetime import datetime, timedelta, timezone

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from backend.app.models import (
    User,
    Cart,
    CartItem,
    Dish,
    Restaurant,
    Order,
    OrderItem,
    OrderEvent,
    OrderConfirmation,
)

from backend.app.schemas.catalogue import Constraints
from backend.app.schemas.cart import CartResponse

from backend.app.schemas.order import (
    PreviewOrderRequest,
    PreviewOrderResponse,
    PlaceOrderRequest,
    PlaceOrderResponse,
    OrderResponse,
    OrderItemResponse,
    OrderEventResponse,
)

from backend.app.services.cart import (
    CartError,
    lock_user_and_cart,
    get_cart_items,
    build_cart_snapshot,
)


CONFIRMATION_TTL_MINUTES = 5
HIGH_VALUE_THRESHOLD = 2000


def utc_now() -> datetime:

    return datetime.now(timezone.utc)


def hash_confirmation_id(
    confirmation_id: str,
) -> str:

    return hashlib.sha256(
        confirmation_id.encode("utf-8")
    ).hexdigest()


def build_snapshot_hash(
    user: User,
    snapshot: CartResponse,
    restaurant: Restaurant,
) -> str:
    """
    Produce a fingerprint of the order details
    that the user is confirming.
    """

    cart_data = snapshot.model_dump(mode="json")

    cart_data["items"].sort(
        key=lambda item: item["dish"]["dish_id"]
    )

    payload = {
        "cart": cart_data,
        "restaurant_name": restaurant.name,
        "delivery": {
            "city": user.city,
            "address": user.address,
            "lat": user.lat,
            "lng": user.lng,
        },
    }

    serialized = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )

    return hashlib.sha256(
        serialized.encode("utf-8")
    ).hexdigest()


def revoke_pending_confirmations(
    db: Session,
    cart: Cart,
    now: datetime,
) -> None:

    db.execute(
        update(OrderConfirmation)
        .where(
            OrderConfirmation.cart_id == cart.id,
            OrderConfirmation.used_at.is_(None),
            OrderConfirmation.revoked_at.is_(None),
        )
        .values(
            revoked_at=now
        )
    )


def get_valid_checkout_snapshot(
    db: Session,
    user: User,
    cart: Cart,
) -> tuple[
    CartResponse,
    Restaurant,
    dict[str, CartItem],
]:
    """
    Build and validate a fresh checkout snapshot.

    Must be called after locking the user and cart.
    """

    cart_items = get_cart_items(
        db,
        cart,
    )

    if not cart_items:

        raise CartError(
            code="EMPTY_CART",
            message="Cannot checkout an empty cart.",
        )

    if cart.restaurant_id is None:

        raise CartError(
            code="INVALID_CART",
            message="Cart restaurant is missing.",
        )

    # Lock catalogue records against concurrent updates
    # while verifying prices and availability.
    restaurant = db.scalar(
        select(Restaurant)
        .where(
            Restaurant.id == cart.restaurant_id
        )
        .with_for_update(read=True)
        .execution_options(populate_existing=True)
    )

    if restaurant is None:

        raise CartError(
            code="RESTAURANT_NOT_FOUND",
            message="Cart restaurant no longer exists.",
        )

    db.scalars(
        select(Dish)
        .where(
            Dish.id.in_(list(cart_items.keys()))
        )
        .order_by(Dish.id)
        .with_for_update(read=True)
        .execution_options(populate_existing=True)
    ).all()

    quantities = {
        dish_id: item.quantity
        for dish_id, item in cart_items.items()
    }

    stored_constraints = Constraints.model_validate(
        cart.constraints or {}
    )

    snapshot = build_cart_snapshot(
        db=db,
        user=user,
        cart=cart,
        quantities=quantities,
        constraints=stored_constraints,
    )

    if not snapshot.valid:

        raise CartError(
            code="INVALID_CART",
            message="Cart no longer satisfies required constraints.",
            violations=snapshot.violations,
        )

    if (
        snapshot.restaurant_id != restaurant.id
        or snapshot.total <= 0
        or snapshot.eta_minutes is None
    ):

        raise CartError(
            code="INVALID_CART",
            message="Unable to prepare a valid checkout snapshot.",
        )

    return (
        snapshot,
        restaurant,
        cart_items,
    )


def issue_confirmation(
    db: Session,
    user: User,
    cart: Cart,
    snapshot: CartResponse,
    snapshot_hash: str,
    stage: str,
) -> tuple[str, datetime]:

    # Generate a cryptographically random opaque token.
    confirmation_id = secrets.token_urlsafe(32)

    now = utc_now()

    expires_at = now + timedelta(
        minutes=CONFIRMATION_TTL_MINUTES
    )

    confirmation = OrderConfirmation(
        token_hash=hash_confirmation_id(
            confirmation_id
        ),
        user_id=user.id,
        cart_id=cart.id,
        cart_version=cart.version,
        profile_version=user.profile_version,
        snapshot_hash=snapshot_hash,
        amount=snapshot.total,
        stage=stage,
        created_at=now,
        expires_at=expires_at,
    )

    db.add(confirmation)

    return confirmation_id, expires_at


def preview_order(
    db: Session,
    user: User,
    requested: PreviewOrderRequest,
) -> PreviewOrderResponse:

    try:

        locked_user, cart = lock_user_and_cart(
            db,
            user,
        )

        if (
            requested.expected_cart_version is not None
            and requested.expected_cart_version != cart.version
        ):

            raise CartError(
                code="STALE_CART_VERSION",
                message="Cart changed. Refresh and preview again.",
            )

        (
            snapshot,
            restaurant,
            _,
        ) = get_valid_checkout_snapshot(
            db,
            locked_user,
            cart,
        )

        snapshot_hash = build_snapshot_hash(
            locked_user,
            snapshot,
            restaurant,
        )

        # Only the latest preview remains valid.
        revoke_pending_confirmations(
            db,
            cart,
            utc_now(),
        )

        (
            confirmation_id,
            expires_at,
        ) = issue_confirmation(
            db=db,
            user=locked_user,
            cart=cart,
            snapshot=snapshot,
            snapshot_hash=snapshot_hash,
            stage="INITIAL",
        )

        response = PreviewOrderResponse(
            confirmation_id=confirmation_id,
            expires_at=expires_at,
            restaurant_name=restaurant.name,
            delivery_city=locked_user.city,
            delivery_address=locked_user.address,
            cart=snapshot,
            total=snapshot.total,
            requires_additional_confirmation=(
                snapshot.total > HIGH_VALUE_THRESHOLD
            ),
        )

        db.commit()

        return response

    except Exception:

        db.rollback()
        raise


def validate_confirmation(
    db: Session,
    user: User,
    cart: Cart,
    confirmation_id: str,
) -> OrderConfirmation:

    token_hash = hash_confirmation_id(
        confirmation_id
    )

    confirmation = db.scalar(
        select(OrderConfirmation)
        .where(
            OrderConfirmation.token_hash == token_hash,
            OrderConfirmation.user_id == user.id,
            OrderConfirmation.cart_id == cart.id,
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )

    if confirmation is None:

        raise CartError(
            code="INVALID_CONFIRMATION",
            message="Confirmation is invalid.",
        )

    if confirmation.used_at is not None:

        raise CartError(
            code="CONFIRMATION_ALREADY_USED",
            message="Confirmation has already been used.",
        )

    if confirmation.revoked_at is not None:

        raise CartError(
            code="CONFIRMATION_REVOKED",
            message="Confirmation has been replaced or revoked.",
        )

    if confirmation.expires_at <= utc_now():

        raise CartError(
            code="CONFIRMATION_EXPIRED",
            message="Confirmation expired. Preview the order again.",
        )

    if confirmation.cart_version != cart.version:

        raise CartError(
            code="CART_CHANGED",
            message="Cart changed after preview.",
        )

    if confirmation.profile_version != user.profile_version:

        raise CartError(
            code="PROFILE_CHANGED",
            message="User profile changed after preview.",
        )

    return confirmation


def place_order(
    db: Session,
    user: User,
    requested: PlaceOrderRequest,
) -> PlaceOrderResponse:

    try:

        locked_user, cart = lock_user_and_cart(
            db,
            user,
        )

        confirmation = validate_confirmation(
            db=db,
            user=locked_user,
            cart=cart,
            confirmation_id=requested.confirmation_id,
        )

        (
            snapshot,
            restaurant,
            cart_items,
        ) = get_valid_checkout_snapshot(
            db,
            locked_user,
            cart,
        )

        current_snapshot_hash = build_snapshot_hash(
            locked_user,
            snapshot,
            restaurant,
        )

        if (
            current_snapshot_hash != confirmation.snapshot_hash
            or snapshot.total != confirmation.amount
        ):

            raise CartError(
                code="CHECKOUT_CHANGED",
                message=(
                    "Order details changed after preview. "
                    "Generate a new preview."
                ),
            )

        now = utc_now()

        # Recheck expiry after obtaining all required locks.
        if confirmation.expires_at <= now:

            raise CartError(
                code="CONFIRMATION_EXPIRED",
                message="Confirmation expired. Preview again.",
            )

        # High-value orders require a distinct second confirmation.
        if (
            snapshot.total > HIGH_VALUE_THRESHOLD
            and confirmation.stage == "INITIAL"
        ):

            confirmation.used_at = now

            revoke_pending_confirmations(
                db,
                cart,
                now,
            )

            (
                new_confirmation_id,
                expires_at,
            ) = issue_confirmation(
                db=db,
                user=locked_user,
                cart=cart,
                snapshot=snapshot,
                snapshot_hash=current_snapshot_hash,
                stage="HIGH_VALUE_SECOND",
            )

            response = PlaceOrderResponse(
                outcome="additional_confirmation_required",
                message=(
                    "Order exceeds Rs 2,000. "
                    "Additional confirmation is required."
                ),
                total=snapshot.total,
                confirmation_id=new_confirmation_id,
                expires_at=expires_at,
                cart=snapshot,
            )

            db.commit()

            return response

        # Create the order only after successful validation.
        order = Order(
            id=uuid.uuid4(),
            user_id=locked_user.id,
            restaurant_id=restaurant.id,
            confirmation_hash=confirmation.token_hash,
            restaurant_name=restaurant.name,
            total=snapshot.total,
            eta_minutes=snapshot.eta_minutes,
            status="PLACED",
            delivery_city=locked_user.city,
            delivery_address=locked_user.address,
            delivery_lat=locked_user.lat,
            delivery_lng=locked_user.lng,
            placed_at=now,
        )

        db.add(order)
        db.flush()

        response_items = []

        for item in snapshot.items:

            dish = item.dish

            order_item = OrderItem(
                order_id=order.id,
                dish_id=dish.dish_id,
                dish_name=dish.name,
                quantity=item.quantity,
                unit_price=dish.price,
                veg_type=dish.veg_type,
                jain_friendly=dish.jain_friendly,
                spice_level=dish.spice_level,
                allergens=list(dish.allergens),
            )

            db.add(order_item)

            response_items.append(
                OrderItemResponse(
                    dish_id=dish.dish_id,
                    dish_name=dish.name,
                    quantity=item.quantity,
                    unit_price=dish.price,
                    line_total=dish.price * item.quantity,
                    veg_type=dish.veg_type,
                    jain_friendly=dish.jain_friendly,
                    spice_level=dish.spice_level,
                    allergens=list(dish.allergens),
                )
            )

        # Create the first event for our tracking simulator.
        order_event = OrderEvent(
            order_id=order.id,
            sequence=1,
            status="PLACED",
            occurred_at=now,
        )

        db.add(order_event)

        # Consume the confirmation to prevent replay.
        confirmation.used_at = now

        revoke_pending_confirmations(
            db,
            cart,
            now,
        )

        # Clear the cart only after successful order creation.
        for cart_item in cart_items.values():

            db.delete(cart_item)

        cart.restaurant_id = None
        cart.constraints = {}
        cart.version += 1

        response = PlaceOrderResponse(
            outcome="placed",
            message="Order placed successfully.",
            total=order.total,
            order=OrderResponse(
                order_id=order.id,
                restaurant_id=order.restaurant_id,
                restaurant_name=order.restaurant_name,
                items=response_items,
                total=order.total,
                eta_minutes=order.eta_minutes,
                status="PLACED",
                delivery_city=order.delivery_city,
                delivery_address=order.delivery_address,
                placed_at=now,
                events=[
                    OrderEventResponse(
                        sequence=1,
                        status="PLACED",
                        occurred_at=now,
                    )
                ],
            ),
        )

        # Everything succeeds or everything is rolled back.
        db.commit()

        return response

    except Exception:

        db.rollback()
        raise