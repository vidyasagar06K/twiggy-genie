import asyncio

import httpx


BASE_URL = "http://127.0.0.1:8000"

DISH_ID = "D0001"


async def evaluation_headers(client):

    response = await client.post(
        f"{BASE_URL}/api/eval/token",
        json={
            "diet": "veg",
            "allergens": [],
            "city": "Bengaluru",
            "budget": 1000
        }
    )

    response.raise_for_status()

    return {
        "Authorization": (
            f"Bearer {response.json()['token']}"
        )
    }


async def get_preferences(client, headers):

    response = await client.get(
        f"{BASE_URL}/api/genie/preferences",
        headers=headers
    )

    response.raise_for_status()

    return response.json()


async def create_historical_order(client, headers):

    response = await client.post(
        f"{BASE_URL}/api/cart/items",
        headers=headers,
        json={
            "dish_id": DISH_ID,
            "quantity": 1,
            "operation": "add"
        }
    )

    response.raise_for_status()

    response = await client.post(
        f"{BASE_URL}/api/cart/preview",
        headers=headers,
        json={}
    )

    response.raise_for_status()

    confirmation_id = response.json()[
        "confirmation_id"
    ]

    response = await client.post(
        f"{BASE_URL}/api/orders",
        headers=headers,
        json={
            "confirmation_id": confirmation_id
        }
    )

    response.raise_for_status()

    result = response.json()

    assert result["outcome"] == "placed"

    return result["order"]["order_id"]


async def main():

    print("=" * 60)

    print("TWIGGY GENIE - PREFERENCE MEMORY TEST")

    print("=" * 60)

    async with httpx.AsyncClient(timeout=150) as client:

        headers = await evaluation_headers(client)

        empty_memory = await get_preferences(
            client,
            headers
        )

        assert (
            empty_memory["past_orders_considered"] == 0
        )

        assert empty_memory["favorite_dishes"] == []

        print("[PASS] New user has no historical preferences")

        # Create two successful historical orders.

        await create_historical_order(
            client,
            headers
        )

        await create_historical_order(
            client,
            headers
        )

        print("[PASS] Two historical orders created")

        # Create a third order and cancel it.

        cancelled_order_id = (
            await create_historical_order(
                client,
                headers
            )
        )

        response = await client.post(
            f"{BASE_URL}/api/orders/"
            f"{cancelled_order_id}/cancel",
            headers=headers,
            json={
                "reason": "Synthetic preference test"
            }
        )

        response.raise_for_status()

        print("[PASS] Additional test order cancelled")

        memory = await get_preferences(
            client,
            headers
        )

        assert memory["past_orders_considered"] == 2

        assert len(memory["favorite_dishes"]) == 1

        favorite = memory["favorite_dishes"][0]

        assert favorite["dish_id"] == DISH_ID

        assert favorite["order_count"] == 2

        assert favorite["last_quantity"] == 1

        print("[PASS] Preference learned from repeated orders")

        print("[PASS] Cancelled orders excluded")

        print("\nLearned preference:")

        print(
            favorite["dish_name"],
            "from",
            favorite["restaurant_name"]
        )

        # Verify preference isolation.

        other_headers = await evaluation_headers(
            client
        )

        other_memory = await get_preferences(
            client,
            other_headers
        )

        assert other_memory["favorite_dishes"] == []

        print("[PASS] Preference memory is user-isolated")

        # Ask about the usual order in a brand-new
        # conversation to verify cross-chat memory.

        response = await client.post(
            f"{BASE_URL}/api/genie/chat",
            headers=headers,
            json={
                "message": (
                    "What is my usual order from "
                    "Chaat Hub 1? "
                    "Use my past ordering history. "
                    "Do not add anything to my cart."
                )
            }
        )

        response.raise_for_status()

        recommendation = response.json()

        print("\nGenie:")

        print(recommendation["reply"])

        assert favorite["dish_name"].casefold() in (
            recommendation["reply"].casefold()
        )

        assert not any(
            item["tool"] == "add_to_cart"
            for item in recommendation["trace"]
        )

        print("[PASS] Agent recalled the user's usual order")

        print("[PASS] Recommendation did not modify cart")

        # Request the usual dish through a new conversation.

        response = await client.post(
            f"{BASE_URL}/api/genie/chat",
            headers=headers,
            json={
                "message": (
                    "Order my usual from Chaat Hub 1. "
                    "Add it to my cart and show an "
                    "order preview. Do not place it yet."
                )
            }
        )

        response.raise_for_status()

        preview = response.json()

        print("\nGenie:")

        print(preview["reply"])

        assert (
            preview["status"] == "awaiting_confirmation"
        ), preview["reply"]

        assert preview["pending_preview"] is not None

        items = preview["pending_preview"]["cart"]["items"]

        assert len(items) == 1

        assert items[0]["dish"]["dish_id"] == DISH_ID

        assert items[0]["quantity"] == favorite["last_quantity"]

        assert any(
            entry["tool"] in {
                "search_restaurants",
                "get_menu"
            }
            and entry["success"]
            for entry in preview["trace"]
        )

        assert not any(
            entry["tool"] == "place_order"
            for entry in preview["trace"]
        )

        print("[PASS] Usual order selected using memory")

        print("[PASS] Current catalogue revalidated")

        print("[PASS] Preview generated")

        print("[PASS] Human confirmation still required")

    print("\n" + "=" * 60)

    print("ALL PREFERENCE MEMORY CHECKS PASSED")

    print("=" * 60)


if __name__ == "__main__":

    asyncio.run(main())