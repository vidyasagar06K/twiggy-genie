from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.models import (
    User,
    Cart,
    CartItem,
    Dish,
    Restaurant
)

from backend.app.guardrails.commerce import (
    resolve_constraints,
    merge_cart_constraints,
    dish_violations
)

from backend.app.schemas.catalogue import (
    Constraints,
    ErrorInfo
)

from backend.app.schemas.cart import (
    CartMutation,
    CartResponse,
    CartItemResponse
)

from backend.app.services.catalogue import (
    restaurant_distance,
    dish_summary
)


class CartError(Exception):

    def __init__(
        self,
        code: str,
        message: str,
        status_code: int = 409,
        violations: list[ErrorInfo] | None = None
    ):

        super().__init__(message)

        self.code = code
        self.message = message
        self.status_code = status_code
        self.violations = violations or []


def lock_user_and_cart(
    db: Session,
    user: User
) -> tuple[User, Cart]:

    locked_user = db.scalar(
        select(User)
        .where(User.id == user.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )

    if locked_user is None:

        raise CartError(
            "NOT_FOUND",
            "User not found",
            404
        )

    cart = db.scalar(
        select(Cart)
        .where(Cart.user_id == locked_user.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )

    if cart is None:

        cart = Cart(
            user_id=locked_user.id,
            version=0,
            constraints={}
        )

        db.add(cart)
        db.flush()

    return locked_user, cart


def get_cart_items(
    db: Session,
    cart: Cart
) -> dict[str, CartItem]:

    rows = db.scalars(
        select(CartItem).where(
            CartItem.cart_id == cart.id
        )
    ).all()

    return {
        row.dish_id: row
        for row in rows
    }


def build_cart_snapshot(
    db: Session,
    user: User,
    cart: Cart,
    quantities: dict[str, int],
    constraints: Constraints,
    target_dish_id: str | None = None,
    target_constraints: Constraints | None = None
) -> CartResponse:

    effective = resolve_constraints(user, constraints)

    items = []
    violations = []

    total = 0
    eta_minutes = None

    restaurant_ids = set()

    if quantities:

        rows = db.execute(
            select(Dish, Restaurant)
            .join(
                Restaurant,
                Dish.restaurant_id == Restaurant.id
            )
            .where(Dish.id.in_(list(quantities)))
            .order_by(Dish.id)
        ).all()

        if len(rows) != len(quantities):

            raise CartError(
                "NOT_FOUND",
                "One or more dishes do not exist",
                404
            )

        for dish, restaurant in rows:

            quantity = quantities[dish.id]

            restaurant_ids.add(restaurant.id)

            distance = restaurant_distance(
                user,
                restaurant
            )

            item_constraints = effective

            if (
                dish.id == target_dish_id
                and target_constraints is not None
            ):

                item_constraints = effective.model_copy(
                    update={
                        "min_spice_level":
                            target_constraints.min_spice_level,
                        "max_spice_level":
                            target_constraints.max_spice_level
                    }
                )

            violations.extend(
                dish_violations(
                    user=user,
                    restaurant=restaurant,
                    dish=dish,
                    constraints=item_constraints,
                    distance_km=distance,
                    quantity=quantity
                )
            )

            summary = dish_summary(dish, distance)

            line_total = dish.price * quantity

            total += line_total

            eta_minutes = max(
                eta_minutes or 0,
                summary.eta_minutes
            )

            items.append(
                CartItemResponse(
                    dish=summary,
                    quantity=quantity,
                    line_total=line_total
                )
            )

    if len(restaurant_ids) > 1:

        violations.append(ErrorInfo(
            code="DIFFERENT_RESTAURANT",
            message="Cart can contain items from only one restaurant"
        ))

    if total > effective.max_total:

        violations.append(ErrorInfo(
            code="BUDGET_EXCEEDED",
            message="Total cart amount exceeds the budget"
        ))

    return CartResponse(
        cart_id=cart.id,
        version=cart.version,
        profile_version=user.profile_version,
        restaurant_id=(
            next(iter(restaurant_ids))
            if len(restaurant_ids) == 1
            else None
        ),
        items=items,
        total=total,
        budget=effective.max_total,
        eta_minutes=eta_minutes,
        constraints=effective,
        valid=not violations,
        violations=violations
    )


def view_cart(
    db: Session,
    user: User
) -> CartResponse:

    try:

        user, cart = lock_user_and_cart(db, user)

        items = get_cart_items(db, cart)

        quantities = {
            dish_id: item.quantity
            for dish_id, item in items.items()
        }

        snapshot = build_cart_snapshot(
            db=db,
            user=user,
            cart=cart,
            quantities=quantities,
            constraints=Constraints.model_validate(
                cart.constraints
            )
        )

        db.commit()

        return snapshot

    except Exception:

        db.rollback()
        raise


def mutate_cart(
    db: Session,
    user: User,
    request: CartMutation
) -> CartResponse:

    try:

        user, cart = lock_user_and_cart(db, user)

        if (
            request.expected_cart_version is not None
            and request.expected_cart_version != cart.version
        ):

            raise CartError(
                "CART_CHANGED",
                "Cart has changed. Please reload the cart."
            )

        current_items = get_cart_items(db, cart)

        proposed = {
            dish_id: item.quantity
            for dish_id, item in current_items.items()
        }

        merged = merge_cart_constraints(
            Constraints.model_validate(cart.constraints),
            request.constraints
        )

        if request.operation == "add":

            proposed[request.dish_id] = (
                proposed.get(request.dish_id, 0)
                + request.quantity
            )

        elif request.operation == "set_quantity":

            if request.dish_id not in proposed:

                raise CartError(
                    "NOT_FOUND",
                    "Dish is not in the cart",
                    404
                )

            proposed[request.dish_id] = request.quantity

        elif request.operation == "remove":

            if request.dish_id not in proposed:

                raise CartError(
                    "NOT_FOUND",
                    "Dish is not in the cart",
                    404
                )

            proposed.pop(request.dish_id)

        elif request.operation == "replace":

            if request.replace_dish_id not in proposed:

                raise CartError(
                    "NOT_FOUND",
                    "Dish to replace is not in the cart",
                    404
                )

            proposed.pop(request.replace_dish_id)

            proposed[request.dish_id] = (
                proposed.get(request.dish_id, 0)
                + request.quantity
            )

        if any(
            quantity < 1 or quantity > 99
            for quantity in proposed.values()
        ):

            raise CartError(
                "INVALID_QUANTITY",
                "Quantity must be between 1 and 99",
                422
            )

        stored_constraints = merged.model_copy(
            update={
                "min_spice_level": None,
                "max_spice_level": None
            }
        )

        if not proposed:

            stored_constraints = Constraints()

        snapshot = build_cart_snapshot(
            db=db,
            user=user,
            cart=cart,
            quantities=proposed,
            constraints=stored_constraints,
            target_dish_id=(
                request.dish_id
                if request.operation != "remove"
                else None
            ),
            target_constraints=merged
        )

        if not snapshot.valid and request.operation != "remove":

            first = snapshot.violations[0]

            raise CartError(
                first.code,
                first.message,
                violations=snapshot.violations
            )

        for dish_id, item in current_items.items():

            if dish_id not in proposed:

                db.delete(item)

            else:

                item.quantity = proposed[dish_id]

        for dish_id, quantity in proposed.items():

            if dish_id not in current_items:

                db.add(
                    CartItem(
                        cart_id=cart.id,
                        dish_id=dish_id,
                        quantity=quantity
                    )
                )

        cart.restaurant_id = snapshot.restaurant_id

        cart.constraints = stored_constraints.model_dump(
            mode="json",
            exclude_none=True
        )

        cart.version += 1

        db.flush()

        snapshot.version = cart.version

        db.commit()

        return snapshot

    except Exception:

        db.rollback()
        raise