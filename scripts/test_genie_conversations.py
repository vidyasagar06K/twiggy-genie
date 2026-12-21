import asyncio

import httpx


BASE_URL = "http://127.0.0.1:8000"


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


async def chat(
    client,
    headers,
    message,
    previous=None
):

    payload = {
        "message": message
    }

    if previous:

        payload["conversation_id"] = (
            previous["conversation_id"]
        )

        payload["expected_version"] = (
            previous["version"]
        )

    response = await client.post(
        f"{BASE_URL}/api/genie/chat",
        headers=headers,
        json=payload
    )

    response.raise_for_status()

    return response.json()


async def main():

    print("=" * 60)

    print("TWIGGY GENIE - CONVERSATION AND ORDER ACTION TEST")

    print("=" * 60)

    async with httpx.AsyncClient(timeout=150) as client:

        headers = await evaluation_headers(client)

        print("[PASS] Fresh evaluation user created")

        # Prepare a deterministic cart.

        cart = await client.post(
            f"{BASE_URL}/api/cart/items",
            headers=headers,
            json={
                "dish_id": "D0001",
                "quantity": 1,
                "operation": "add"
            }
        )

        cart.raise_for_status()

        preview = await chat(
            client,
            headers,
            "Preview my existing cart. "
            "Do not change it or place the order."
        )

        assert (
            preview["status"]
            == "awaiting_confirmation"
        ), preview["reply"]

        conversation_id = preview["conversation_id"]

        print("[PASS] Conversation with preview created")

        # Retrieve conversation list.

        response = await client.get(
            f"{BASE_URL}/api/genie/conversations",
            headers=headers
        )

        response.raise_for_status()

        conversations = response.json()

        assert any(
            item["conversation_id"] == conversation_id
            for item in conversations["conversations"]
        )

        print("[PASS] Conversation list retrieved")

        # Retrieve conversation detail.

        response = await client.get(
            f"{BASE_URL}/api/genie/conversations/"
            f"{conversation_id}",
            headers=headers
        )

        response.raise_for_status()

        detail = response.json()

        assert detail["total_messages"] == 2

        assert detail["messages"][0]["role"] == "user"

        assert detail["messages"][1]["role"] == "assistant"

        assert detail["pending_preview"] is not None

        assert (
            detail["conversation"]["version"]
            == preview["version"]
        )

        assert (
            "confirmation_id"
            not in detail["pending_preview"]
        )

        print("[PASS] Saved conversation messages retrieved")

        print("[PASS] Pending preview restored")

        print("[PASS] Confirmation credentials not exposed")

        # Verify conversation ownership.

        other_headers = await evaluation_headers(client)

        forbidden = await client.get(
            f"{BASE_URL}/api/genie/conversations/"
            f"{conversation_id}",
            headers=other_headers
        )

        assert forbidden.status_code == 404

        print("[PASS] Cross-user conversation read blocked")

        # Resume the saved conversation.

        placed = await chat(
            client,
            headers,
            "Yes",
            previous=preview
        )

        assert (
            placed["status"] == "order_placed"
        ), placed["reply"]

        print("[PASS] Saved conversation resumed")

        print("[PASS] Order placed after confirmation")

        # Track the order using conversation context.

        tracked = await chat(
            client,
            headers,
            "Track my order",
            previous=placed
        )

        assert tracked["status"] == "order_tracked"

        assert tracked["model_rounds"] == 0

        assert any(
            entry["tool"] == "track_order"
            and entry["success"]
            for entry in tracked["trace"]
        )

        print("[PASS] Conversational order tracking")

        print("\nGenie:")

        print(tracked["reply"])

        # Cancel before the order becomes non-cancellable.

        cancelled = await chat(
            client,
            headers,
            "Cancel my order",
            previous=tracked
        )

        assert (
            cancelled["status"] == "order_cancelled"
        ), cancelled["reply"]

        assert cancelled["model_rounds"] == 0

        assert any(
            entry["tool"] == "cancel_order"
            and entry["success"]
            for entry in cancelled["trace"]
        )

        print("[PASS] Conversational order cancellation")

        print("\nGenie:")

        print(cancelled["reply"])

        # Verify persisted final history.

        response = await client.get(
            f"{BASE_URL}/api/genie/conversations/"
            f"{conversation_id}",
            headers=headers
        )

        response.raise_for_status()

        final_history = response.json()

        assert final_history["total_messages"] == 8

        assert final_history["messages"][-1][
            "status"
        ] == "order_cancelled"

        assert final_history["pending_preview"] is None

        print("[PASS] Final conversation history persisted")

    print("\n" + "=" * 60)

    print(
        "ALL CONVERSATION AND ORDER ACTION CHECKS PASSED"
    )

    print("=" * 60)


if __name__ == "__main__":

    asyncio.run(main())