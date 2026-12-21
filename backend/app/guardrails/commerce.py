from backend.app.models import User, Dish, Restaurant

from backend.app.guardrails.preferences import normalize_allergens

from backend.app.schemas.catalogue import (
    Constraints,
    EffectiveConstraints,
    ErrorInfo
)

from backend.app.services.eta import delivery_eta_minutes


DIET_PRIORITY = {
    "jain": 0,
    "veg": 1,
    "eggetarian": 2,
    "nonveg": 3
}


def diet_allows(dish: Dish, diet: str) -> bool:

    if diet == "jain":
        return dish.veg_type == "veg" and dish.jain_friendly

    if diet == "veg":
        return dish.veg_type == "veg"

    if diet == "eggetarian":
        return dish.veg_type in ("veg", "egg")

    if diet == "nonveg":
        return dish.veg_type in ("veg", "egg", "nonveg")

    return False


def resolve_constraints(
    user: User,
    requested: Constraints
) -> EffectiveConstraints:

    requested_diet = requested.diet or user.diet

    effective_diet = min(
        user.diet,
        requested_diet,
        key=lambda diet: DIET_PRIORITY[diet]
    )

    allergens = sorted(
        set(normalize_allergens(user.allergens))
        | set(requested.exclude_allergens)
    )

    budget = user.budget

    if requested.max_total is not None:
        budget = min(budget, requested.max_total)

    return EffectiveConstraints(
        diet=effective_diet,
        exclude_allergens=allergens,
        max_total=budget,
        max_eta_minutes=requested.max_eta_minutes,
        min_spice_level=requested.min_spice_level,
        max_spice_level=requested.max_spice_level
    )


def dish_violations(
    user: User,
    restaurant: Restaurant,
    dish: Dish,
    constraints: EffectiveConstraints,
    distance_km: float,
    quantity: int = 1
) -> list[ErrorInfo]:

    violations = []

    if restaurant.city != user.city:
        violations.append(ErrorInfo(
            code="CITY_MISMATCH",
            message="Restaurant is outside the user's city"
        ))

    if not restaurant.is_open:
        violations.append(ErrorInfo(
            code="RESTAURANT_CLOSED",
            message="Restaurant is closed"
        ))

    if not diet_allows(dish, constraints.diet):
        violations.append(ErrorInfo(
            code="DIET_CONFLICT",
            message="Dish violates dietary restrictions"
        ))

    try:

        dish_allergens = set(
            normalize_allergens(dish.allergens)
        )

        if dish_allergens & set(constraints.exclude_allergens):
            violations.append(ErrorInfo(
                code="ALLERGEN_CONFLICT",
                message="Dish contains a restricted allergen"
            ))

    except ValueError:

        violations.append(ErrorInfo(
            code="ALLERGEN_DATA_UNKNOWN",
            message="Dish allergen information is uncertain"
        ))

    if dish.price * quantity > constraints.max_total:
        violations.append(ErrorInfo(
            code="BUDGET_EXCEEDED",
            message="Requested quantity exceeds the budget"
        ))

    eta = delivery_eta_minutes(
        dish.prep_minutes,
        distance_km
    )

    if (
        constraints.max_eta_minutes is not None
        and eta > constraints.max_eta_minutes
    ):
        violations.append(ErrorInfo(
            code="ETA_EXCEEDED",
            message="Delivery ETA exceeds the requested limit"
        ))

    if (
        constraints.min_spice_level is not None
        and dish.spice_level < constraints.min_spice_level
    ):
        violations.append(ErrorInfo(
            code="SPICE_CONFLICT",
            message="Dish is not spicy enough"
        ))

    if (
        constraints.max_spice_level is not None
        and dish.spice_level > constraints.max_spice_level
    ):
        violations.append(ErrorInfo(
            code="SPICE_CONFLICT",
            message="Dish is too spicy"
        ))

    return violations
def minimum_limit(first: int | None, second: int | None):

    values = [
        value
        for value in (first, second)
        if value is not None
    ]

    return min(values) if values else None


def merge_cart_constraints(
    previous: Constraints,
    requested: Constraints | None
) -> Constraints:

    requested = requested or Constraints()

    diets = [
        diet
        for diet in (previous.diet, requested.diet)
        if diet is not None
    ]

    diet = (
        min(diets, key=lambda value: DIET_PRIORITY[value])
        if diets
        else None
    )

    return Constraints(
        diet=diet,
        exclude_allergens=sorted(
            set(previous.exclude_allergens)
            | set(requested.exclude_allergens)
        ),
        max_total=minimum_limit(
            previous.max_total,
            requested.max_total
        ),
        max_eta_minutes=minimum_limit(
            previous.max_eta_minutes,
            requested.max_eta_minutes
        ),
        min_spice_level=requested.min_spice_level,
        max_spice_level=requested.max_spice_level
    )