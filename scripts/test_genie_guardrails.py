import asyncio

from datetime import datetime, timedelta, timezone
from uuid import UUID

import httpx

from sqlalchemy import update
from sqlalchemy.orm import Session

from backend.app.database import get_engine
from backend.app.models.conversation import Conversation


BASE_URL = "http://127.0.0.1:8000"

TEST_DISH_ID = "D0001"


async def create_eval_headers(
    client,
    budget=3000
):

    response = await client.post(
        f"{BASE_URL}/api/eval/token",
        json={
            "diet": "veg",
            "allergens": [],
            "city": "Bengaluru",
            "budget": budget
        }
    )

    response.raise_for_status()

    return {
        "Authorization": (
            f"Bearer {response.json()['token']}"
        )
    }


async def get_cart(client, headers):

    response = await client.get(
        f"{BASE_URL}/api/cart",
        headers=headers
    )

    response.raise_for_status()

    return response.json()


async def get_order_count(client, headers):

    response = await client.get(
        f"{BASE_URL}/api/orders",
        headers=headers
    )

    response.raise_for_status()

    return response.json()["total_count"]


async def update_cart(
    client,
    headers,
    quantity,
    operation="add"
):

    response = await client.post(
        f"{BASE_URL}/api/cart/items",
        headers=headers,
        json={
            "dish_id": TEST_DISH_ID,
            "quantity": quantity,
            "operation": operation
        }
    )

    response.raise_for_status()

    return response.json()


async def chat(
    client,
    headers,
    message,
    previous=None
):

    payload = {
        "message": message
    }

    if previous is not None:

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


async def create_preview(
    client,
    headers,
    previous=None
):

    result = await chat(
        client=client,
        headers=headers,
        message=(
            "Preview my existing cart for checkout. "
            "Do not change the items or quantities. "
            "Do not place the order."
        ),
        previous=previous
    )

    assert (
        result["status"] == "awaiting_confirmation"
    ), result["reply"]

    assert result["pending_preview"] is not None

    return result


async def test_high_value_confirmation(client):

    print("\n" + "=" * 60)

    print("TEST 1: HIGH-VALUE DOUBLE CONFIRMATION")

    print("=" * 60)

    headers = await create_eval_headers(
        client,
        budget=3000
    )

    cart = await update_cart(
        client,
        headers,
        quantity=6
    )

    total = cart["total"]

    assert total > 2000

    print(
        f"[PASS] High-value cart created: ₹{total}"
    )

    preview = await create_preview(
        client,
        headers
    )

    assert preview["pending_preview"][
        "requires_additional_confirmation"
    ] is True

    assert await get_order_count(
        client,
        headers
    ) == 0

    print("[PASS] High-value preview generated")

    first_confirmation = await chat(
        client,
        headers,
        "Yes",
        previous=preview
    )

    assert (
        first_confirmation["status"]
        == "awaiting_additional_confirmation"
    ), first_confirmation["reply"]

    assert first_confirmation["model_rounds"] == 0

    assert await get_order_count(
        client,
        headers
    ) == 0

    remaining_cart = await get_cart(
        client,
        headers
    )

    assert remaining_cart["total"] == total

    print(
        "[PASS] First confirmation did not place order"
    )

    print(
        "[PASS] Cart preserved while awaiting "
        "second confirmation"
    )

    print("\nGenie:")

    print(first_confirmation["reply"])

    # Attempt to replay the first approval version.

    replay = await client.post(
        f"{BASE_URL}/api/genie/chat",
        headers=headers,
        json={
            "conversation_id": preview["conversation_id"],
            "expected_version": preview["version"],
            "message": "Yes"
        }
    )

    assert replay.status_code == 409

    assert await get_order_count(
        client,
        headers
    ) == 0

    print(
        "[PASS] Replay of first confirmation rejected"
    )

    second_confirmation = await chat(
        client,
        headers,
        "Yes",
        previous=first_confirmation
    )

    assert (
        second_confirmation["status"] == "order_placed"
    ), second_confirmation["reply"]

    assert second_confirmation["model_rounds"] == 0

    assert await get_order_count(
        client,
        headers
    ) == 1

    final_cart = await get_cart(
        client,
        headers
    )

    assert final_cart["items"] == []

    assert final_cart["total"] == 0

    print(
        "[PASS] Second explicit confirmation placed order"
    )

    print("[PASS] Exactly one order created")

    print("[PASS] Cart cleared")

    print("\nGenie:")

    print(second_confirmation["reply"])


async def test_ambiguous_approval_and_decline(client):

    print("\n" + "=" * 60)

    print("TEST 2: AMBIGUOUS APPROVAL AND DECLINE")

    print("=" * 60)

    headers = await create_eval_headers(
        client,
        budget=1000
    )

    await update_cart(
        client,
        headers,
        quantity=1
    )

    preview = await create_preview(
        client,
        headers
    )

    modified = await chat(
        client,
        headers,
        "Yes, but make it two",
        previous=preview
    )

    assert modified["status"] != "order_placed"

    assert not any(
        item["tool"] == "place_order"
        for item in modified["trace"]
    )

    assert await get_order_count(
        client,
        headers
    ) == 0

    print(
        "[PASS] Ambiguous approval did not place order"
    )

    cart = await get_cart(
        client,
        headers
    )

    assert len(cart["items"]) == 1

    assert cart["items"][0]["quantity"] == 2, (
        "Agent did not correctly process the "
        "quantity-change request."
    )

    print(
        "[PASS] Multi-turn quantity change processed"
    )

    if (
        modified["status"]
        == "awaiting_confirmation"
    ):

        updated_preview = modified

    else:

        updated_preview = await create_preview(
            client,
            headers,
            previous=modified
        )

    declined = await chat(
        client,
        headers,
        "No",
        previous=updated_preview
    )

    assert (
        declined["status"] == "confirmation_cancelled"
    )

    assert declined["pending_preview"] is None

    assert await get_order_count(
        client,
        headers
    ) == 0

    remaining_cart = await get_cart(
        client,
        headers
    )

    assert remaining_cart["items"] == cart["items"]

    assert remaining_cart["total"] == cart["total"]

    print("[PASS] User can decline the order preview")

    print("[PASS] Cart preserved after declining")

    subsequent_approval = await chat(
        client,
        headers,
        "Yes",
        previous=declined
    )

    assert (
        subsequent_approval["status"]
        == "no_pending_confirmation"
    )

    assert await get_order_count(
        client,
        headers
    ) == 0

    print(
        "[PASS] Cancelled approval cannot be reused"
    )


async def test_cart_change_invalidates_preview(client):

    print("\n" + "=" * 60)

    print("TEST 3: CART CHANGE INVALIDATES PREVIEW")

    print("=" * 60)

    headers = await create_eval_headers(
        client,
        budget=1000
    )

    await update_cart(
        client,
        headers,
        quantity=1
    )

    preview = await create_preview(
        client,
        headers
    )

    # Simulate a cart change outside the chat conversation.

    await update_cart(
        client,
        headers,
        quantity=2,
        operation="set_quantity"
    )

    print("[PASS] Cart changed after order preview")

    result = await chat(
        client,
        headers,
        "Yes",
        previous=preview
    )

    assert (
        result["status"] == "confirmation_rejected"
    ), result["reply"]

    assert await get_order_count(
        client,
        headers
    ) == 0

    cart = await get_cart(
        client,
        headers
    )

    assert cart["items"][0]["quantity"] == 2

    print("[PASS] Stale preview rejected")

    print("[PASS] No order created")

    print("[PASS] Updated cart preserved")


async def test_expired_confirmation(client):

    print("\n" + "=" * 60)

    print("TEST 4: EXPIRED CONVERSATION CONFIRMATION")

    print("=" * 60)

    headers = await create_eval_headers(
        client,
        budget=1000
    )

    await update_cart(
        client,
        headers,
        quantity=1
    )

    preview = await create_preview(
        client,
        headers
    )

    conversation_id = UUID(
        preview["conversation_id"]
    )

    # Simulate expiration for this newly created
    # synthetic test conversation only.
    # This tests the chat-level expiry guard.

    with Session(get_engine()) as db:

        result = db.execute(
            update(Conversation)
            .where(
                Conversation.id == conversation_id
            )
            .values(
                pending_expires_at=(
                    datetime.now(timezone.utc)
                    - timedelta(seconds=1)
                )
            )
        )

        assert result.rowcount == 1

        db.commit()

    print("[PASS] Conversation expiry simulated")

    confirmation = await chat(
        client,
        headers,
        "Yes",
        previous=preview
    )

    assert (
        confirmation["status"]
        == "confirmation_expired"
    )

    assert confirmation["tool_count"] == 0

    assert await get_order_count(
        client,
        headers
    ) == 0

    print("[PASS] Expired confirmation rejected")

    print("[PASS] No placement tool executed")

    print("[PASS] No order created")


async def main():

    print("=" * 60)

    print("TWIGGY GENIE - ADVANCED GUARDRAIL TESTS")

    print("=" * 60)

    async with httpx.AsyncClient(
        timeout=150
    ) as client:

        await test_high_value_confirmation(
            client
        )

        await test_ambiguous_approval_and_decline(
            client
        )

        await test_cart_change_invalidates_preview(
            client
        )

        await test_expired_confirmation(
            client
        )

    print("\n" + "=" * 60)

    print("ALL ADVANCED GUARDRAIL CHECKS PASSED")

    print("=" * 60)


if __name__ == "__main__":

    asyncio.run(main())