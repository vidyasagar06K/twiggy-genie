import asyncio

from contextlib import asynccontextmanager

import httpx

from mcp import ClientSession

from mcp.client.streamable_http import (
    streamable_http_client,
)


BASE_URL = "http://127.0.0.1:8000"

MCP_URL = f"{BASE_URL}/mcp"


EXPECTED_TOOLS = {
    "search_restaurants",
    "get_menu",
    "add_to_cart",
    "view_cart",
    "preview_order",
    "place_order",
    "track_order",
    "cancel_order",
}


async def create_eval_token() -> str:

    async with httpx.AsyncClient() as client:

        response = await client.post(
            f"{BASE_URL}/api/eval/token",
            json={
                "diet": "veg",
                "allergens": ["peanut"],
                "city": "Bengaluru",
                "budget": 1000,
            },
        )

        response.raise_for_status()

        return response.json()["token"]


@asynccontextmanager
async def connect_mcp(token: str):

    async with httpx.AsyncClient(
        headers={
            "Authorization": f"Bearer {token}"
        },
        timeout=30.0,
    ) as http_client:

        async with streamable_http_client(
            MCP_URL,
            http_client=http_client,
        ) as (
            read_stream,
            write_stream,
            _,
        ):

            async with ClientSession(
                read_stream,
                write_stream,
            ) as session:

                await session.initialize()

                yield session


async def invoke(
    session,
    name,
    arguments=None,
):

    result = await session.call_tool(
        name,
        arguments=arguments or {},
    )

    if result.isError:

        raise RuntimeError(
            f"MCP tool {name} failed: {result.content}"
        )

    assert result.structuredContent is not None

    print(
        f"[PASS] {name}"
    )

    return result.structuredContent


async def main():

    # Verify the MCP endpoint rejects unauthenticated calls.
    async with httpx.AsyncClient() as client:

        response = await client.post(
            MCP_URL,
            json={},
        )

        assert response.status_code == 401

        print(
            "[PASS] Missing bearer token rejected"
        )

        response = await client.post(
            MCP_URL,
            headers={
                "Authorization": "Bearer invalid-token"
            },
            json={},
        )

        assert response.status_code == 401

        print(
            "[PASS] Invalid bearer token rejected"
        )

    token = await create_eval_token()

    async with connect_mcp(token) as session:

        # Discover all tools.
        result = await session.list_tools()

        names = {
            tool.name
            for tool in result.tools
        }

        assert names == EXPECTED_TOOLS

        for tool in result.tools:

            assert tool.inputSchema is not None
            assert tool.outputSchema is not None

        print(
            "[PASS] All 8 tools discovered with schemas"
        )

        # Tool 1: Search restaurants.
        search = await invoke(
            session,
            "search_restaurants",
            {
                "query": "Mysore Masala Dosa",
                "diet": "veg",
                "max_total": 1000,
                "limit": 20,
            },
        )

        assert any(
            dish["dish_id"] == "D0001"
            for item in search["results"]
            for dish in item["matching_dishes"]
        )

        # Tool 2: Get menu.
        menu = await invoke(
            session,
            "get_menu",
            {
                "restaurant_id": "R001",
                "query": "Mysore Masala Dosa",
            },
        )

        assert any(
            item["dish"]["dish_id"] == "D0001"
            for item in menu["dishes"]
        )

        # Tool 3: Add to cart.
        cart = await invoke(
            session,
            "add_to_cart",
            {
                "dish_id": "D0001",
                "quantity": 1,
            },
        )

        assert cart["total"] == 343

        # Tool 4: View cart.
        cart = await invoke(
            session,
            "view_cart",
        )

        assert len(cart["items"]) == 1

        # Tool 5: Preview.
        preview = await invoke(
            session,
            "preview_order",
        )

        confirmation_id = preview[
            "confirmation_id"
        ]

        # Explicit simulated approval for integration testing.
        # No real purchase or payment is involved.

        # Tool 6: Place order.
        placed = await invoke(
            session,
            "place_order",
            {
                "confirmation_id": confirmation_id
            },
        )

        assert placed["outcome"] == "placed"

        order_id = placed["order"]["order_id"]

        # Verify confirmation replay is rejected.
        replay = await session.call_tool(
            "place_order",
            arguments={
                "confirmation_id": confirmation_id
            },
        )

        assert replay.isError

        print(
            "[PASS] Confirmation replay rejected"
        )

        # Tool 7: Track order.
        tracked = await invoke(
            session,
            "track_order",
            {
                "order_id": order_id
            },
        )

        assert tracked["order_id"] == order_id

        # Tool 8: Cancel order.
        cancelled = await invoke(
            session,
            "cancel_order",
            {
                "order_id": order_id,
                "reason": "MCP integration test",
            },
        )

        assert cancelled["status"] == "CANCELLED"

        cart = await invoke(
            session,
            "view_cart",
        )

        assert cart["items"] == []

    # Verify a second user cannot access the first user's order.
    second_token = await create_eval_token()

    async with connect_mcp(second_token) as session:

        result = await session.call_tool(
            "track_order",
            arguments={
                "order_id": order_id
            },
        )

        assert result.isError

        print(
            "[PASS] Cross-user order access rejected"
        )

        cart = await invoke(
            session,
            "view_cart",
        )

        assert cart["items"] == []

    print()
    print("=" * 50)
    print("ALL MCP INTEGRATION CHECKS PASSED")
    print("=" * 50)


if __name__ == "__main__":

    asyncio.run(main())