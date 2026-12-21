import asyncio
import json

import httpx


BASE_URL = "http://127.0.0.1:8000"


async def create_eval_headers(client):

    response = await client.post(
        f"{BASE_URL}/api/eval/token",
        json={
            "diet": "veg",
            "allergens": [],
            "city": "Hyderabad",
            "budget": 500
        }
    )

    response.raise_for_status()

    token = response.json()["token"]

    return {
        "Authorization": f"Bearer {token}"
    }


async def main():

    print("=" * 60)

    print("TWIGGY GENIE - PERSISTENT CHAT TEST")

    print("=" * 60)

    async with httpx.AsyncClient(timeout=150) as client:

        headers = await create_eval_headers(client)

        print("[PASS] Fresh evaluation user created")

        preview_response = await client.post(
            f"{BASE_URL}/api/genie/chat",
            headers=headers,
            json={
                "message": (
                    "Add one eligible vegetarian dosa "
                    "under ₹300 to my cart. If unavailable, "
                    "choose an eligible vegetarian dish "
                    "under ₹300. Preview the order but "
                    "do not place it."
                )
            }
        )

        preview_response.raise_for_status()

        preview = preview_response.json()

        assert (
            preview["status"]
            == "awaiting_confirmation"
        ), preview["reply"]

        conversation_id = preview["conversation_id"]

        version = preview["version"]

        assert preview["pending_preview"] is not None

        assert "confirmation_id" not in (
            preview["pending_preview"]
        )

        print("[PASS] Conversation created")

        print("[PASS] Order preview persisted")

        print("[PASS] Confirmation credential hidden")

        print("\nGenie:")

        print(preview["reply"])

        # Verify conversation ownership.

        other_headers = await create_eval_headers(
            client
        )

        foreign_response = await client.post(
            f"{BASE_URL}/api/genie/chat",
            headers=other_headers,
            json={
                "conversation_id": conversation_id,
                "expected_version": version,
                "message": "Yes"
            }
        )

        assert foreign_response.status_code == 404

        print("[PASS] Cross-user conversation access blocked")

        # A confirmation without an expected version
        # must not place an order.

        missing_version = await client.post(
            f"{BASE_URL}/api/genie/chat",
            headers=headers,
            json={
                "conversation_id": conversation_id,
                "message": "Yes"
            }
        )

        assert missing_version.status_code == 409

        print("[PASS] Missing confirmation version rejected")

        # Confirm the exact preview.

        confirmed_response = await client.post(
            f"{BASE_URL}/api/genie/chat",
            headers=headers,
            json={
                "conversation_id": conversation_id,
                "expected_version": version,
                "message": "Yes"
            }
        )

        confirmed_response.raise_for_status()

        confirmed = confirmed_response.json()

        assert (
            confirmed["status"] == "order_placed"
        ), confirmed["reply"]

        assert confirmed["model_rounds"] == 0

        assert confirmed["pending_preview"] is None

        print("[PASS] Explicit human confirmation accepted")

        print("[PASS] Order placed without an LLM decision")

        print("\nGenie:")

        print(confirmed["reply"])

        # Check that checkout cleared the cart.

        cart_response = await client.get(
            f"{BASE_URL}/api/cart",
            headers=headers
        )

        cart_response.raise_for_status()

        cart = cart_response.json()

        assert cart["items"] == []

        assert cart["total"] == 0

        print("[PASS] Cart cleared after order placement")

        # Attempt to replay the previous version.

        replay_response = await client.post(
            f"{BASE_URL}/api/genie/chat",
            headers=headers,
            json={
                "conversation_id": conversation_id,
                "expected_version": version,
                "message": "Yes"
            }
        )

        assert replay_response.status_code == 409

        print("[PASS] Stale confirmation replay rejected")

        # Confirm again using the current version.

        repeated_response = await client.post(
            f"{BASE_URL}/api/genie/chat",
            headers=headers,
            json={
                "conversation_id": conversation_id,
                "expected_version": confirmed["version"],
                "message": "Yes"
            }
        )

        repeated_response.raise_for_status()

        repeated = repeated_response.json()

        assert (
            repeated["status"]
            == "no_pending_confirmation"
        )

        print("[PASS] Duplicate approval cannot create order")

        print("\nFinal cart summary:")

        print(json.dumps({
            "items": cart["items"],
            "total": cart["total"]
        }, indent=2))

    print("\n" + "=" * 60)

    print("ALL PERSISTENT CHAT CHECKS PASSED")

    print("=" * 60)


if __name__ == "__main__":

    asyncio.run(main())