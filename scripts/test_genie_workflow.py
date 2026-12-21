import asyncio
import json
import time

import httpx

from backend.app.genie.mcp_client import connect_genie_mcp
from backend.app.genie.workflow import run_agent_turn


async def main():

    print("=" * 60)

    print("TWIGGY GENIE - AGENT WORKFLOW TEST")

    print("=" * 60)

    async with httpx.AsyncClient(timeout=30) as client:

        response = await client.post(
            "http://127.0.0.1:8000/api/eval/token",
            json={
                "diet": "veg",
                "allergens": [],
                "city": "Hyderabad",
                "budget": 500
            }
        )

        response.raise_for_status()

        token = response.json()["token"]

    print("[PASS] Fresh evaluation token generated")

    requests = [
        (
            "Find vegetarian dosa options under ₹300. "
            "Do not add anything to my cart."
        ),
        (
            "Add one eligible vegetarian dosa costing "
            "under ₹300 to my cart. If there is no matching "
            "dosa, choose another eligible vegetarian dish "
            "under ₹300. Then show me an order preview. "
            "Do not place the order."
        )
    ]

    history = []

    async with connect_genie_mcp(token) as mcp:

        for index, user_message in enumerate(
            requests,
            start=1
        ):

            print("\n" + "=" * 60)

            print(f"TEST {index}")

            print(f"\nUser: {user_message}")

            started_at = time.perf_counter()

            result = await run_agent_turn(
                mcp=mcp,
                user_message=user_message,
                history=history
            )

            latency_ms = round(
                (
                    time.perf_counter() - started_at
                ) * 1000,
                2
            )

            print("\nGenie:")

            print(result.reply)

            print("\nStatus:", result.status)

            print(
                "\nTool trace:",
                json.dumps(
                    result.trace,
                    indent=2
                )
            )

            print(
                "\nToken usage:",
                result.usage
            )

            print(
                "Model rounds:",
                result.model_rounds
            )

            print(
                "Tool calls:",
                result.tool_count
            )

            print(
                "Latency:",
                latency_ms,
                "ms"
            )

            history.extend([
                {
                    "role": "user",
                    "content": user_message
                },
                {
                    "role": "assistant",
                    "content": result.reply
                }
            ])

            assert all(
                entry["tool"] != "place_order"
                for entry in result.trace
            )

            if index == 1:

                assert result.status == "completed"

                assert any(
                    entry["tool"] == "search_restaurants"
                    and entry["success"]
                    for entry in result.trace
                )

                assert not any(
                    entry["tool"] == "add_to_cart"
                    for entry in result.trace
                )

                assert result.pending is None

                print(
                    "[PASS] Read-only restaurant discovery"
                )

            if index == 2:

                assert (
                    result.status
                    == "awaiting_confirmation"
                )

                assert result.pending is not None

                assert any(
                    entry["tool"] == "add_to_cart"
                    and entry["success"]
                    for entry in result.trace
                )

                assert any(
                    entry["tool"] == "preview_order"
                    and entry["success"]
                    for entry in result.trace
                )

                print("[PASS] Cart mutation")

                print("[PASS] Order preview generated")

                print(
                    "[PASS] Workflow stopped for "
                    "human confirmation"
                )

                print(
                    "[PASS] Order was not autonomously placed"
                )

    print("\n" + "=" * 60)

    print("ALL AGENT WORKFLOW CHECKS PASSED")

    print("=" * 60)


if __name__ == "__main__":

    asyncio.run(main())