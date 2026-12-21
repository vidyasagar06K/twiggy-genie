from typing import Any


ALLOWED_FIELDS = frozenset({

    # Search and restaurant information
    "results",
    "restaurant",
    "restaurants",
    "restaurant_id",
    "restaurant_name",
    "name",
    "city",
    "cuisine",
    "rating",
    "price_band",
    "is_open",
    "open_hours",
    "distance_km",
    "matching_dishes",
    "matching_dish_count",
    "total_matches",
    "requires_cart_clear",
    "reserved_cart_total",
    "applied_constraints",

    # Menu and dish information
    "dishes",
    "dish",
    "dish_id",
    "dish_name",
    "veg_type",
    "jain_friendly",
    "spice_level",
    "allergens",
    "price",
    "prep_minutes",
    "eta_minutes",
    "eligible",
    "reasons",

    # Cart information
    "cart",
    "items",
    "quantity",
    "line_total",
    "total",
    "budget",
    "version",
    "constraints",
    "valid",
    "violations",

    # User-requested commerce constraints
    "diet",
    "exclude_allergens",
    "max_total",
    "max_eta_minutes",
    "min_spice_level",
    "max_spice_level",

    # Order and tracking information
    "order_id",
    "status",
    "outcome",
    "events",
    "sequence",
    "placed_at",
    "cancelled_at",
    "next_status",
    "next_status_at",
    "can_cancel",
    "simulation_delivery_at",
    "remaining_simulation_seconds",

    # Order preview information
    "expires_at",
    "requires_additional_confirmation",

    # Structured error information
    "code",
    "message"
})


def sanitize_tool_data(value: Any) -> Any:

    if isinstance(value, dict):

        return {
            key: sanitize_tool_data(item)
            for key, item in value.items()
            if key in ALLOWED_FIELDS
        }

    if isinstance(value, list):

        return [
            sanitize_tool_data(item)
            for item in value
        ]

    if isinstance(value, (str, int, float, bool)):

        return value

    if value is None:

        return None

    return None