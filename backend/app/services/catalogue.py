from sqlalchemy import select, func
from sqlalchemy.orm import Session

from backend.app.models import User, Restaurant, Dish

from backend.app.guardrails.commerce import (
    resolve_constraints,
    dish_violations
)

from backend.app.schemas.catalogue import (
    SearchRequest,
    SearchResponse,
    RestaurantMatch,
    RestaurantSummary,
    DishSummary,
    MenuRequest,
    MenuResponse,
    MenuDish
)

from backend.app.services.eta import (
    haversine_km,
    delivery_eta_minutes
)


class CatalogueNotFoundError(Exception):
    pass


def restaurant_distance(
    user: User,
    restaurant: Restaurant
) -> float:

    return haversine_km(
        user.lat,
        user.lng,
        restaurant.lat,
        restaurant.lng
    )


def restaurant_summary(
    restaurant: Restaurant,
    distance_km: float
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
        distance_km=round(distance_km, 2)
    )


def dish_summary(
    dish: Dish,
    distance_km: float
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
            distance_km
        )
    )


def normalize_query(value: str) -> str:

    return " ".join(value.casefold().split())


def search_restaurants(
    db: Session,
    user: User,
    requested: SearchRequest
) -> SearchResponse:

    constraints = resolve_constraints(user, requested)

    statement = (
        select(Restaurant, Dish)
        .join(Dish, Dish.restaurant_id == Restaurant.id)
        .where(
            Restaurant.city == user.city,
            Restaurant.is_open.is_(True)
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

    query = normalize_query(requested.query or "")

    for restaurant, dish in rows:

        if query:

            searchable = [
                restaurant.name,
                restaurant.cuisine,
                dish.name
            ]

            if not any(
                query in normalize_query(value)
                for value in searchable
            ):
                continue

        if restaurant.id not in distances:

            distances[restaurant.id] = restaurant_distance(
                user,
                restaurant
            )

        distance = distances[restaurant.id]

        violations = dish_violations(
            user=user,
            restaurant=restaurant,
            dish=dish,
            constraints=constraints,
            distance_km=distance,
            quantity=requested.quantity
        )

        if violations:
            continue

        if restaurant.id not in grouped:

            grouped[restaurant.id] = RestaurantMatch(
                restaurant=restaurant_summary(
                    restaurant,
                    distance
                ),
                matching_dishes=[],
                matching_dish_count=0
            )

        match = grouped[restaurant.id]

        match.matching_dishes.append(
            dish_summary(dish, distance)
        )

        match.matching_dish_count += 1

    results = list(grouped.values())

    for result in results:

        result.matching_dishes.sort(
            key=lambda dish: (
                -dish.rating,
                dish.eta_minutes,
                dish.price,
                dish.dish_id
            )
        )

        result.matching_dishes = result.matching_dishes[:5]

    results.sort(
        key=lambda item: (
            -item.restaurant.rating,
            item.matching_dishes[0].eta_minutes,
            item.restaurant.restaurant_id
        )
    )

    return SearchResponse(
        results=results[
            requested.offset:requested.offset + requested.limit
        ],
        total_matches=len(results),
        applied_constraints=constraints
    )


def get_menu(
    db: Session,
    user: User,
    restaurant_id: str,
    requested: MenuRequest
) -> MenuResponse:

    restaurant = db.get(Restaurant, restaurant_id)

    if restaurant is None or restaurant.city != user.city:

        raise CatalogueNotFoundError(
            "Restaurant not found"
        )

    distance = restaurant_distance(user, restaurant)

    constraints = resolve_constraints(user, requested)

    statement = select(Dish).where(
        Dish.restaurant_id == restaurant_id
    )

    dishes = db.scalars(statement).all()

    results = []

    query = normalize_query(requested.query or "")

    for dish in dishes:

        if query and query not in normalize_query(dish.name):
            continue

        violations = dish_violations(
            user=user,
            restaurant=restaurant,
            dish=dish,
            constraints=constraints,
            distance_km=distance
        )

        if violations and not requested.include_incompatible:
            continue

        results.append(
            MenuDish(
                dish=dish_summary(dish, distance),
                eligible=not violations,
                reasons=violations
            )
        )

    results.sort(
        key=lambda item: (
            not item.eligible,
            -item.dish.rating,
            item.dish.eta_minutes,
            item.dish.dish_id
        )
    )

    return MenuResponse(
        restaurant=restaurant_summary(
            restaurant,
            distance
        ),
        dishes=results[
            requested.offset:requested.offset + requested.limit
        ],
        total_matches=len(results)
    )