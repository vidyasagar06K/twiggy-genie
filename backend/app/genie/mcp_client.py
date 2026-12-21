import os

from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any, AsyncIterator

import httpx

from mcp import ClientSession

from mcp.client.streamable_http import (
    streamable_http_client,
)


MODEL_ALLOWED_TOOLS = frozenset({
    "search_restaurants",
    "get_menu",
    "add_to_cart",
    "view_cart",
    "preview_order",
    "track_order",
    "cancel_order",
})


@dataclass
class MCPToolResult:

    name: str
    success: bool

    data: dict[str, Any] | None = None
    error: str | None = None


class GenieMCPClient:

    def __init__(
        self,
        session: ClientSession,
    ):

        self.session = session

    async def list_model_tools(
        self,
    ) -> list[dict[str, Any]]:
        """
        Convert MCP tool schemas into
        LLM-compatible function tool definitions.

        place_order is intentionally excluded.
        """

        response = await self.session.list_tools()

        definitions = []

        for tool in response.tools:

            if tool.name not in MODEL_ALLOWED_TOOLS:

                continue

            definitions.append({
                "type": "function",
                "function": {
                    "name": tool.name,
                    "description": (
                        tool.description or ""
                    ),
                    "parameters": tool.inputSchema,
                },
            })

        return definitions

    async def _invoke(
        self,
        name: str,
        arguments: dict[str, Any] | None = None,
    ) -> MCPToolResult:

        result = await self.session.call_tool(
            name,
            arguments=arguments or {},
        )

        if result.isError:

            messages = [
                block.text
                for block in result.content
                if getattr(
                    block,
                    "type",
                    None,
                ) == "text"
            ]

            return MCPToolResult(
                name=name,
                success=False,
                error=(
                    "; ".join(messages)[:1500]
                    or "Tool execution failed."
                ),
            )

        if not isinstance(
            result.structuredContent,
            dict,
        ):

            return MCPToolResult(
                name=name,
                success=False,
                error=(
                    "Tool returned an invalid "
                    "structured response."
                ),
            )

        return MCPToolResult(
            name=name,
            success=True,
            data=result.structuredContent,
        )

    async def call_model_tool(
        self,
        name: str,
        arguments: dict[str, Any] | None = None,
    ) -> MCPToolResult:
        """
        Invoke only tools that the LLM
        is authorized to request.
        """

        if name not in MODEL_ALLOWED_TOOLS:

            return MCPToolResult(
                name=name,
                success=False,
                error=(
                    "Tool is not permitted for "
                    "direct model execution."
                ),
            )

        return await self._invoke(
            name,
            arguments,
        )

    async def place_confirmed_order(
        self,
        confirmation_id: str,
    ) -> MCPToolResult:
        """
        Reserved for the server-side confirmation handler.

        The caller must first verify explicit user approval.
        This adapter does not itself verify human intent.
        """

        return await self._invoke(
            "place_order",
            {
                "confirmation_id": confirmation_id,
            },
        )


@asynccontextmanager
async def connect_genie_mcp(
    token: str,
) -> AsyncIterator[GenieMCPClient]:

    mcp_url = os.getenv(
        "GENIE_MCP_URL",
        "http://127.0.0.1:8000/mcp",
    )

    async with httpx.AsyncClient(
        headers={
            "Authorization": f"Bearer {token}",
        },
        timeout=30.0,
    ) as http_client:

        async with streamable_http_client(
            mcp_url,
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

                yield GenieMCPClient(
                    session
                )