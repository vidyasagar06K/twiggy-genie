from sqlalchemy import select, func
from sqlalchemy.orm import Session

from backend.app.models import (
    User,
    Restaurant,
    Dish,
    Cart,
    CartItem,
)

from backend.app.guardrails.commerce import (
    resolve_constraints,
    merge_cart_constraints,
    dish_violations,
)

from backend.app.schemas.catalogue import (
    SearchRequest,
    SearchResponse,
    RestaurantMatch,
    RestaurantSummary,
    DishSummary,
    MenuRequest,
    MenuResponse,
    MenuDish,
    Constraints,
    ErrorInfo,
)

from backend.app.services.eta import (
    haversine_km,
    delivery_eta_minutes,
)


class CatalogueNotFoundError(Exception):
    pass


def restaurant_distance(
    user: User,
    restaurant: Restaurant,
) -> float:

    return haversine_km(
        user.lat,
        user.lng,
        restaurant.lat,
        restaurant.lng,
    )


def restaurant_summary(
    restaurant: Restaurant,
    distance_km: float,
) -> RestaurantSummary:

    return RestaurantSummary(
        restaurant_id=restaurant.id,
        name=restaurant.name,
        city=restaurant.city,
        cuisine=restaurant.cuisine,
        rating=restaurant.rating,
        price_band=restaurant.price_band,
        is_open=restaurant.is_open,
        open_hours=restaurant.open_hours,
        distance_km=round(distance_km, 2),
    )


def dish_summary(
    dish: Dish,
    distance_km: float,
) -> DishSummary:

    return DishSummary(
        dish_id=dish.id,
        restaurant_id=dish.restaurant_id,
        name=dish.name,
        veg_type=dish.veg_type,
        jain_friendly=dish.jain_friendly,
        spice_level=dish.spice_level,
        allergens=dish.allergens,
        price=dish.price,
        prep_minutes=dish.prep_minutes,
        rating=dish.rating,
        eta_minutes=delivery_eta_minutes(
            dish.prep_minutes,
            distance_km,
        ),
    )


def normalize_query(value: str) -> str:

    return " ".join(value.casefold().split())


def get_cart_context(
    db: Session,
    user: User,
    replace_dish_id: str | None = None,
) -> tuple[Constraints, int, str | None]:
    """
    Retrieve the authenticated user's cart context.

    Returns:
        stored_constraints:
            Previously established cart constraints.

        reserved_total:
            Total price of existing cart items, excluding
            the dish being hypothetically replaced.

        remaining_restaurant_id:
            Restaurant associated with the remaining items.

    This function does not modify the cart.
    """

    cart = db.scalar(
        select(Cart).where(
            Cart.user_id == user.id
        )
    )

    if cart is None:

        if replace_dish_id is not None:
            raise CatalogueNotFoundError(
                "Replacement dish not found in your cart"
            )

        return Constraints(), 0, None

    statement = (
        select(CartItem, Dish)
        .join(
            Dish,
            Dish.id == CartItem.dish_id,
        )
        .where(
            CartItem.cart_id == cart.id
        )
    )

    rows = db.execute(statement).all()

    if replace_dish_id is not None:

        replacement_exists = any(
            item.dish_id == replace_dish_id
            for item, dish in rows
        )

        if not replacement_exists:
            raise CatalogueNotFoundError(
                "Replacement dish not found in your cart"
            )

    stored_constraints = Constraints.model_validate(
        cart.constraints or {}
    )

    reserved_total = 0
    remaining_restaurant_id = None

    for item, dish in rows:

        # Exclude the existing item when searching
        # for a possible replacement.
        if item.dish_id == replace_dish_id:
            continue

        reserved_total += dish.price * item.quantity

        remaining_restaurant_id = dish.restaurant_id

    return (
        stored_constraints,
        reserved_total,
        remaining_restaurant_id,
    )


def search_restaurants(
    db: Session,
    user: User,
    requested: SearchRequest,
) -> SearchResponse:

    (
        stored_constraints,
        reserved_total,
        cart_restaurant_id,
    ) = get_cart_context(
        db=db,
        user=user,
        replace_dish_id=requested.replace_dish_id,
    )

    # Preserve previously established cart constraints.
    merged_constraints = merge_cart_constraints(
        stored_constraints,
        requested,
    )

    # Apply the authenticated user's profile constraints.
    constraints = resolve_constraints(
        user,
        merged_constraints,
    )

    statement = (
        select(Restaurant, Dish)
        .join(
            Dish,
            Dish.restaurant_id == Restaurant.id,
        )
        .where(
            Restaurant.city == user.city,
            Restaurant.is_open.is_(True),
        )
    )

    if requested.cuisine:

        statement = statement.where(
            func.lower(Restaurant.cuisine)
            == requested.cuisine.strip().lower()
        )

    if requested.max_price is not None:

        statement = statement.where(
            Dish.price <= requested.max_price
        )

    if requested.min_rating is not None:

        statement = statement.where(
            Restaurant.rating >= requested.min_rating
        )

    if requested.min_dish_rating is not None:

        statement = statement.where(
            Dish.rating >= requested.min_dish_rating
        )

    rows = db.execute(statement).all()

    grouped = {}
    distances = {}

    query = normalize_query(
        requested.query or ""
    )

    for restaurant, dish in rows:

        if query:

            # Only trusted catalogue fields participate
            # in natural-language search.
            searchable = [
                restaurant.name,
                restaurant.cuisine,
                dish.name,
            ]

            if not any(
                query in normalize_query(value)
                for value in searchable
            ):
                continue

        if restaurant.id not in distances:

            distances[restaurant.id] = restaurant_distance(
                user,
                restaurant,
            )

        distance = distances[restaurant.id]

        violations = dish_violations(
            user=user,
            restaurant=restaurant,
            dish=dish,
            constraints=constraints,
            distance_km=distance,
            quantity=requested.quantity,
        )

        if violations:
            continue

        # A cart can contain items from only one restaurant.
        requires_cart_clear = (
            cart_restaurant_id is not None
            and restaurant.id != cart_restaurant_id
        )

        candidate_total = (
            dish.price * requested.quantity
        )

        # For the existing restaurant, the new dish must
        # fit within the remaining cart budget.
        #
        # Other restaurants may be shown as alternatives,
        # but switching requires clearing existing items.
        if not requires_cart_clear:

            projected_total = (
                reserved_total + candidate_total
            )

            if projected_total > constraints.max_total:
                continue

        if restaurant.id not in grouped:

            grouped[restaurant.id] = RestaurantMatch(
                restaurant=restaurant_summary(
                    restaurant,
                    distance,
                ),
                matching_dishes=[],
                matching_dish_count=0,
                requires_cart_clear=requires_cart_clear,
            )

        match = grouped[restaurant.id]

        match.matching_dishes.append(
            dish_summary(
                dish,
                distance,
            )
        )

        match.matching_dish_count += 1

    results = list(
        grouped.values()
    )

    for result in results:

        result.matching_dishes.sort(
            key=lambda dish: (
                -dish.rating,
                dish.eta_minutes,
                dish.price,
                dish.dish_id,
            )
        )

        result.matching_dishes = (
            result.matching_dishes[:5]
        )

    # Prefer restaurants compatible with the current cart,
    # followed by the existing ranking criteria.
    results.sort(
        key=lambda item: (
            item.requires_cart_clear,
            -item.restaurant.rating,
            item.matching_dishes[0].eta_minutes,
            item.restaurant.restaurant_id,
        )
    )

    return SearchResponse(
        results=results[
            requested.offset:
            requested.offset + requested.limit
        ],
        total_matches=len(results),
        applied_constraints=constraints,
        reserved_cart_total=reserved_total,
    )


def get_menu(
    db: Session,
    user: User,
    restaurant_id: str,
    requested: MenuRequest,
) -> MenuResponse:

    restaurant = db.get(
        Restaurant,
        restaurant_id,
    )

    if restaurant is None or restaurant.city != user.city:

        raise CatalogueNotFoundError(
            "Restaurant not found"
        )

    (
        stored_constraints,
        reserved_total,
        cart_restaurant_id,
    ) = get_cart_context(
        db=db,
        user=user,
        replace_dish_id=requested.replace_dish_id,
    )

    distance = restaurant_distance(
        user,
        restaurant,
    )

    merged_constraints = merge_cart_constraints(
        stored_constraints,
        requested,
    )

    constraints = resolve_constraints(
        user,
        merged_constraints,
    )

    requires_cart_clear = (
        cart_restaurant_id is not None
        and restaurant.id != cart_restaurant_id
    )

    statement = select(Dish).where(
        Dish.restaurant_id == restaurant_id
    )

    dishes = db.scalars(
        statement
    ).all()

    results = []

    query = normalize_query(
        requested.query or ""
    )

    for dish in dishes:

        if query and query not in normalize_query(dish.name):
            continue

        violations = dish_violations(
            user=user,
            restaurant=restaurant,
            dish=dish,
            constraints=constraints,
            distance_km=distance,
        )

        # Check whether adding one unit of this dish
        # would exceed the existing cart budget.
        if not requires_cart_clear:

            projected_total = (
                reserved_total + dish.price
            )

            if projected_total > constraints.max_total:

                if not any(
                    violation.code == "BUDGET_EXCEEDED"
                    for violation in violations
                ):

                    violations.append(
                        ErrorInfo(
                            code="BUDGET_EXCEEDED",
                            message=(
                                "Adding this dish would "
                                "exceed the remaining cart budget."
                            ),
                        )
                    )

        if violations and not requested.include_incompatible:
            continue

        results.append(
            MenuDish(
                dish=dish_summary(
                    dish,
                    distance,
                ),
                eligible=not violations,
                reasons=violations,
            )
        )

    results.sort(
        key=lambda item: (
            not item.eligible,
            -item.dish.rating,
            item.dish.eta_minutes,
            item.dish.dish_id,
        )
    )

    return MenuResponse(
        restaurant=restaurant_summary(
            restaurant,
            distance,
        ),
        dishes=results[
            requested.offset:
            requested.offset + requested.limit
        ],
        total_matches=len(results),
        requires_cart_clear=requires_cart_clear,
    )