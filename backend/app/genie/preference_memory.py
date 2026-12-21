from collections import defaultdict
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.database import get_engine

from backend.app.models import (
    Order,
    OrderItem
)

from backend.app.schemas.preferences import (
    FavoriteDish,
    PreferenceMemoryResponse
)


MAX_PAST_ORDERS = 30

MAX_FAVORITES = 5


def get_preference_memory(
    user_id: UUID
) -> PreferenceMemoryResponse:

    with Session(get_engine()) as db:

        # Learn only from the authenticated user's
        # successfully placed, non-cancelled orders.

        orders = db.scalars(
            select(Order)
            .where(
                Order.user_id == user_id,
                Order.status != "CANCELLED"
            )
            .order_by(
                Order.placed_at.desc(),
                Order.id.desc()
            )
            .limit(MAX_PAST_ORDERS)
        ).all()

        if not orders:

            return PreferenceMemoryResponse(
                past_orders_considered=0,
                favorite_dishes=[]
            )

        order_ids = [
            order.id
            for order in orders
        ]

        items = db.scalars(
            select(OrderItem)
            .where(
                OrderItem.order_id.in_(order_ids)
            )
        ).all()

        items_by_order = defaultdict(list)

        for item in items:

            items_by_order[item.order_id].append(item)

        favorites = {}

        # Orders are processed from newest to oldest.

        for recency, order in enumerate(orders):

            seen_dishes = set()

            for item in items_by_order[order.id]:

                key = (
                    str(order.restaurant_id),
                    str(item.dish_id)
                )

                # Count how many separate orders included
                # the dish, rather than total quantity.

                if key in seen_dishes:

                    continue

                seen_dishes.add(key)

                if key not in favorites:

                    favorites[key] = {
                        "dish_id": str(item.dish_id),
                        "dish_name": item.dish_name,
                        "restaurant_id": str(
                            order.restaurant_id
                        ),
                        "restaurant_name": (
                            order.restaurant_name
                        ),
                        "order_count": 0,
                        "last_quantity": item.quantity,
                        "recency": recency
                    }

                favorites[key]["order_count"] += 1

        # Rank primarily by frequency and then recency.

        ranked_favorites = sorted(
            favorites.values(),
            key=lambda item: (
                -item["order_count"],
                item["recency"],
                item["dish_id"]
            )
        )

        response_items = []

        for item in ranked_favorites[:MAX_FAVORITES]:

            response_items.append(
                FavoriteDish(
                    dish_id=item["dish_id"],
                    dish_name=item["dish_name"],
                    restaurant_id=item["restaurant_id"],
                    restaurant_name=item["restaurant_name"],
                    order_count=item["order_count"],
                    last_quantity=item["last_quantity"]
                )
            )

        return PreferenceMemoryResponse(
            past_orders_considered=len(orders),
            favorite_dishes=response_items
        )