import asyncio
import json

import httpx


BASE_URL = "http://127.0.0.1:8000"


EXPECTED_STATUSES = [
    "PLACED",
    "ACCEPTED",
    "PREPARING",
    "OUT_FOR_DELIVERY",
    "DELIVERED"
]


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


async def create_order(client, headers):

    response = await client.post(
        f"{BASE_URL}/api/cart/items",
        headers=headers,
        json={
            "dish_id": "D0001",
            "quantity": 1,
            "operation": "add"
        }
    )

    response.raise_for_status()

    response = await client.post(
        f"{BASE_URL}/api/genie/chat",
        headers=headers,
        json={
            "message": (
                "Preview my existing cart. "
                "Do not change it or place the order."
            )
        }
    )

    response.raise_for_status()

    preview = response.json()

    assert (
        preview["status"] == "awaiting_confirmation"
    ), preview["reply"]

    response = await client.post(
        f"{BASE_URL}/api/genie/chat",
        headers=headers,
        json={
            "conversation_id": (
                preview["conversation_id"]
            ),
            "expected_version": (
                preview["version"]
            ),
            "message": "Yes"
        }
    )

    response.raise_for_status()

    placed = response.json()

    assert (
        placed["status"] == "order_placed"
    ), placed["reply"]

    response = await client.get(
        f"{BASE_URL}/api/orders",
        headers=headers
    )

    response.raise_for_status()

    orders = response.json()["orders"]

    assert len(orders) == 1

    order_id = orders[0]["order_id"]

    print("[PASS] Synthetic test order placed")

    print("Order ID:", order_id)

    return order_id


async def read_sse(response):

    current_event = None

    data_lines = []

    async for line in response.aiter_lines():

        if line.startswith(":"):

            continue

        if line.startswith("event:"):

            current_event = line[6:].strip()

        elif line.startswith("data:"):

            data_lines.append(
                line[5:].strip()
            )

        elif not line and current_event:

            data = json.loads(
                "\n".join(data_lines)
            )

            yield current_event, data

            current_event = None

            data_lines = []


async def test_delivery_lifecycle(client):

    print("\n" + "=" * 60)

    print("TEST 1: LIVE DELIVERY LIFECYCLE")

    print("=" * 60)

    headers = await evaluation_headers(client)

    order_id = await create_order(
        client,
        headers
    )

    other_headers = await evaluation_headers(
        client
    )

    url = (
        f"{BASE_URL}/api/genie/orders/"
        f"{order_id}/stream"
    )

    async with client.stream(
        "GET",
        url,
        headers=other_headers
    ) as forbidden:

        assert forbidden.status_code == 404

    print(
        "[PASS] Cross-user order stream access blocked"
    )

    async with client.stream(
        "GET",
        url
    ) as unauthorized:

        assert unauthorized.status_code == 401

    print(
        "[PASS] Unauthenticated stream rejected"
    )

    observed_statuses = []

    final_snapshot = None

    terminal_reached = False

    async with asyncio.timeout(330):

        async with client.stream(
            "GET",
            url,
            headers=headers
        ) as response:

            response.raise_for_status()

            assert "text/event-stream" in (
                response.headers.get(
                    "content-type",
                    ""
                )
            )

            print("[PASS] Authenticated SSE stream opened")

            async for event, data in read_sse(
                response
            ):

                if event == "order_update":

                    final_snapshot = data

                    status = data["status"]

                    remaining = data.get(
                        "remaining_simulation_seconds"
                    )

                    if (
                        not observed_statuses
                        or observed_statuses[-1] != status
                    ):

                        observed_statuses.append(
                            status
                        )

                        print(
                            f"[UPDATE] {status}"
                            f" | Remaining: {remaining}s"
                        )

                elif event == "error":

                    raise RuntimeError(
                        data["message"]
                    )

                elif event == "done":

                    assert data["success"] is True

                    assert data["terminal"] is True

                    assert (
                        data["status"] == "DELIVERED"
                    )

                    terminal_reached = True

    assert terminal_reached

    assert final_snapshot is not None

    assert (
        final_snapshot["status"] == "DELIVERED"
    )

    assert len(observed_statuses) >= 2

    event_statuses = [
        event["status"]
        for event in final_snapshot["events"]
    ]

    assert event_statuses == EXPECTED_STATUSES

    print("[PASS] Live status changes received")

    print("[PASS] Complete delivery history preserved")

    print("[PASS] Delivered order stream closed")


async def test_cancelled_order_stream(client):

    print("\n" + "=" * 60)

    print("TEST 2: LIVE CANCELLATION UPDATE")

    print("=" * 60)

    headers = await evaluation_headers(client)

    order_id = await create_order(
        client,
        headers
    )

    url = (
        f"{BASE_URL}/api/genie/orders/"
        f"{order_id}/stream"
    )

    cancellation_requested = False

    cancellation_observed = False

    terminal_reached = False

    async with asyncio.timeout(60):

        async with client.stream(
            "GET",
            url,
            headers=headers
        ) as response:

            response.raise_for_status()

            async for event, data in read_sse(
                response
            ):

                if event == "order_update":

                    status = data["status"]

                    print(f"[UPDATE] {status}")

                    if not cancellation_requested:

                        cancelled = await client.post(
                            f"{BASE_URL}/api/orders/"
                            f"{order_id}/cancel",
                            headers=headers,
                            json={
                                "reason": (
                                    "Synthetic integration test"
                                )
                            }
                        )

                        cancelled.raise_for_status()

                        cancellation_requested = True

                        print(
                            "[PASS] Cancellation requested"
                        )

                    if status == "CANCELLED":

                        cancellation_observed = True

                elif event == "error":

                    raise RuntimeError(
                        data["message"]
                    )

                elif event == "done":

                    assert data["success"] is True

                    assert data["terminal"] is True

                    assert (
                        data["status"] == "CANCELLED"
                    )

                    terminal_reached = True

    assert cancellation_observed

    assert terminal_reached

    print("[PASS] Live cancellation update received")

    print("[PASS] Cancelled order stream closed")


async def main():

    print("=" * 60)

    print("TWIGGY GENIE - LIVE ORDER STREAM TEST")

    print("=" * 60)

    async with httpx.AsyncClient(timeout=40) as client:

        await test_delivery_lifecycle(client)

        await test_cancelled_order_stream(client)

    print("\n" + "=" * 60)

    print("ALL LIVE ORDER TRACKING CHECKS PASSED")

    print("=" * 60)


if __name__ == "__main__":

    asyncio.run(main())