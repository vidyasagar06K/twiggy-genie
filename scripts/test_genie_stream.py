import asyncio
import json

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


async def collect_stream(
    client,
    headers,
    payload
):

    events = []

    final_response = None

    current_event = None

    data_lines = []

    async with client.stream(
        "POST",
        f"{BASE_URL}/api/genie/chat/stream",
        headers=headers,
        json=payload
    ) as response:

        response.raise_for_status()

        assert "text/event-stream" in (
            response.headers.get("content-type", "")
        )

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

                events.append({
                    "event": current_event,
                    "data": data
                })

                if current_event == "reply_delta":

                    print(
                        data.get("text", ""),
                        end="",
                        flush=True
                    )

                elif current_event == "reply_reset":

                    print(
                        "\n[STREAM] New response round"
                    )

                elif current_event == "tool_started":

                    print(
                        "\n[TOOL STARTED]",
                        data["tool"]
                    )

                elif current_event == "tool_completed":

                    print(
                        "\n[TOOL COMPLETED]",
                        data
                    )

                elif current_event == "final":

                    final_response = data

                    print("\n\n[FINAL RESPONSE]")

                    print(data["reply"])

                elif current_event == "error":

                    raise RuntimeError(
                        data.get(
                            "message",
                            "Streaming request failed."
                        )
                    )

                elif current_event == "done":

                    assert data["success"] is True

                current_event = None

                data_lines = []

    assert final_response is not None

    assert any(
        entry["event"] == "done"
        for entry in events
    )

    return events, final_response


async def main():

    print("=" * 60)

    print("TWIGGY GENIE - LIVE STREAMING TEST")

    print("=" * 60)

    async with httpx.AsyncClient(timeout=150) as client:

        headers = await evaluation_headers(client)

        print("[PASS] Fresh evaluation user created")

        print("\nTEST 1: LIVE RESTAURANT DISCOVERY")

        events, discovery = await collect_stream(
            client,
            headers,
            {
                "message": (
                    "Find vegetarian dosa options "
                    "under ₹300. Do not add anything "
                    "to my cart."
                )
            }
        )

        assert discovery["status"] == "completed"

        assert any(
            event["event"] == "reply_delta"
            for event in events
        )

        assert any(
            event["event"] == "tool_started"
            and event["data"]["tool"]
            == "search_restaurants"
            for event in events
        )

        assert any(
            event["event"] == "tool_completed"
            and event["data"]["tool"]
            == "search_restaurants"
            and event["data"]["success"]
            for event in events
        )

        assert discovery["pending_preview"] is None

        print("[PASS] Genuine LLM response chunks received")

        print("[PASS] Live MCP tool trace received")

        print("[PASS] Read-only discovery preserved")

        print(
            "[INFO] Streaming token usage:",
            discovery["usage"]
        )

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

        print("\nTEST 2: STREAMING ORDER PREVIEW")

        events, preview = await collect_stream(
            client,
            headers,
            {
                "conversation_id": (
                    discovery["conversation_id"]
                ),
                "expected_version": (
                    discovery["version"]
                ),
                "message": (
                    "Preview my existing cart. "
                    "Do not change it or place the order."
                )
            }
        )

        assert (
            preview["status"]
            == "awaiting_confirmation"
        )

        assert preview["pending_preview"] is not None

        assert preview["model_rounds"] == 0

        assert any(
            event["event"] == "tool_completed"
            and event["data"]["tool"] == "preview_order"
            and event["data"]["success"]
            for event in events
        )

        print("[PASS] Order preview streamed")

        print("[PASS] Human approval required")

        print("\nTEST 3: STREAMING HUMAN CONFIRMATION")

        events, order = await collect_stream(
            client,
            headers,
            {
                "conversation_id": (
                    preview["conversation_id"]
                ),
                "expected_version": (
                    preview["version"]
                ),
                "message": "Yes"
            }
        )

        assert order["status"] == "order_placed"

        assert order["model_rounds"] == 0

        assert any(
            event["event"] == "tool_completed"
            and event["data"]["tool"] == "place_order"
            and event["data"]["success"]
            for event in events
        )

        assert order["pending_preview"] is None

        print("[PASS] Human-confirmed order placement")

        print("[PASS] Streaming preserves approval controls")

    print("\n" + "=" * 60)

    print("ALL LIVE STREAMING CHECKS PASSED")

    print("=" * 60)


if __name__ == "__main__":

    asyncio.run(main())