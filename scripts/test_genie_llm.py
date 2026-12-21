import asyncio
import json

import httpx

from backend.app.genie.llm import GenieLLM
from backend.app.genie.mcp_client import connect_genie_mcp


async def main():

    print("=" * 60)
    print("TWIGGY GENIE - LLM MCP INTEGRATION TEST")
    print("=" * 60)

    # Generate a fresh evaluation token automatically.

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

        if not token:
            raise RuntimeError(
                "Failed to generate an evaluation token."
            )

    print("[PASS] Fresh evaluation token generated")

    # Initialize the language model.

    llm = GenieLLM()

    print(
        f"[INFO] Model: {llm.settings.genie_llm_model}"
    )

    # Connect to the authenticated MCP server.

    async with connect_genie_mcp(token) as mcp:

        tools = await mcp.list_model_tools()

        tool_names = {
            tool["function"]["name"]
            for tool in tools
        }

        assert "view_cart" in tool_names

        assert "place_order" not in tool_names

        print("[PASS] Authenticated MCP connection")

        print("[PASS] Model-accessible tools discovered")

        print("[PASS] Direct order placement hidden from model")

        # Expose only the read-only cart tool for this test.

        read_only_tools = [
            tool
            for tool in tools
            if tool["function"]["name"] == "view_cart"
        ]

        messages = [
            {
                "role": "system",
                "content": (
                    "You are Twiggy Genie, a food ordering "
                    "assistant. Use the available tool to "
                    "inspect the cart. Never invent cart "
                    "contents or prices."
                )
            },
            {
                "role": "user",
                "content": (
                    "How many different items are in "
                    "my cart and what is the total?"
                )
            }
        ]

        # First LLM request: determine the required tool.

        first_response = await llm.complete(
            messages=messages,
            tools=read_only_tools
        )

        print("[PASS] Gemini response received")

        assert len(first_response.tool_calls) == 1, (
            "Expected exactly one tool call."
        )

        tool_call = first_response.tool_calls[0]

        tool_name = tool_call["function"]["name"]

        arguments = json.loads(
            tool_call["function"]["arguments"]
        )

        assert tool_name == "view_cart"

        assert arguments == {}

        print(
            f"[PASS] LLM selected tool: {tool_name}"
        )

        # Execute the actual MCP tool.

        result = await mcp.call_model_tool(
            tool_name,
            arguments
        )

        assert result.success, "MCP tool execution failed."

        assert result.data is not None

        print("[PASS] Actual MCP tool executed successfully")

        # Send only the cart summary to the LLM.
        # Do not send authentication tokens or private data.

        cart_summary = {
            "distinct_items": len(result.data["items"]),
            "total": result.data["total"],
            "currency": "INR"
        }

        # Preserve the complete assistant message,
        # including provider-specific tool call metadata.

        messages.append(first_response.message)

        messages.append({
            "role": "tool",
            "tool_call_id": tool_call["id"],
            "content": json.dumps(cart_summary)
        })

        # Second LLM request: generate a grounded response.

        final_response = await llm.complete(
            messages=messages,
            tools=read_only_tools
        )

        assert not final_response.tool_calls, (
            "Expected a final natural language response."
        )

        assert final_response.content.strip(), (
            "Model returned an empty response."
        )

        print("[PASS] Tool result returned to Gemini")

        print("[PASS] Natural language response generated")

        print("\nGenie's response:")

        print(final_response.content)

        print("\nActual cart summary:")

        print(json.dumps(cart_summary, indent=2))

        print("\nToken usage:")

        print({
            "first_request": first_response.usage,
            "second_request": final_response.usage
        })

        print("\n" + "=" * 60)

        print("ALL LLM MCP INTEGRATION CHECKS PASSED")

        print("=" * 60)


if __name__ == "__main__":

    asyncio.run(main())