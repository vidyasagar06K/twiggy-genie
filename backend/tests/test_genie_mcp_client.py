import asyncio

from types import SimpleNamespace

from backend.app.genie.mcp_client import (
    GenieMCPClient,
)


class FakeMCPSession:

    def __init__(self):

        self.calls = []

        self.should_fail = False

    async def list_tools(self):

        return SimpleNamespace(
            tools=[
                SimpleNamespace(
                    name="view_cart",
                    description="View cart",
                    inputSchema={
                        "type": "object",
                        "properties": {},
                    },
                ),
                SimpleNamespace(
                    name="place_order",
                    description="Place order",
                    inputSchema={
                        "type": "object",
                        "properties": {},
                    },
                ),
            ]
        )

    async def call_tool(
        self,
        name,
        arguments=None,
    ):

        self.calls.append(
            (name, arguments)
        )

        if self.should_fail:

            return SimpleNamespace(
                isError=True,
                content=[
                    SimpleNamespace(
                        type="text",
                        text="Operation rejected.",
                    )
                ],
                structuredContent=None,
            )

        return SimpleNamespace(
            isError=False,
            structuredContent={
                "items": [],
                "total": 0,
            },
        )


def test_model_cannot_discover_place_order():

    session = FakeMCPSession()

    client = GenieMCPClient(
        session
    )

    tools = asyncio.run(
        client.list_model_tools()
    )

    names = {
        tool["function"]["name"]
        for tool in tools
    }

    assert "view_cart" in names
    assert "place_order" not in names


def test_model_cannot_directly_place_order():

    session = FakeMCPSession()

    client = GenieMCPClient(
        session
    )

    result = asyncio.run(
        client.call_model_tool(
            "place_order",
            {
                "confirmation_id": "untrusted-id"
            },
        )
    )

    assert result.success is False

    assert session.calls == []


def test_allowed_model_tool_is_forwarded():

    session = FakeMCPSession()

    client = GenieMCPClient(
        session
    )

    result = asyncio.run(
        client.call_model_tool(
            "view_cart"
        )
    )

    assert result.success is True

    assert result.data["total"] == 0

    assert len(session.calls) == 1


def test_mcp_tool_errors_are_detected():

    session = FakeMCPSession()

    session.should_fail = True

    client = GenieMCPClient(
        session
    )

    result = asyncio.run(
        client.call_model_tool(
            "view_cart"
        )
    )

    assert result.success is False

    assert result.error == "Operation rejected."