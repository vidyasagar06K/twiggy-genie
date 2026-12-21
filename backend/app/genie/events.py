import time

from contextvars import ContextVar
from typing import Any, Callable


EventSink = Callable[
    [str, dict[str, Any]],
    None
]


event_sink: ContextVar[EventSink | None] = ContextVar(
    "genie_event_sink",
    default=None
)


def streaming_enabled() -> bool:

    return event_sink.get() is not None


def emit_event(
    event: str,
    data: dict[str, Any]
) -> None:

    sink = event_sink.get()

    if sink is not None:

        sink(event, data)


class TracedMCPClient:

    def __init__(self, client):

        self.client = client

    async def list_model_tools(self):

        return await self.client.list_model_tools()

    async def call_model_tool(
        self,
        name: str,
        arguments: dict[str, Any]
    ):

        started_at = time.perf_counter()

        emit_event(
            "tool_started",
            {
                "tool": name
            }
        )

        try:

            result = await self.client.call_model_tool(
                name,
                arguments
            )

        except Exception:

            emit_event(
                "tool_completed",
                {
                    "tool": name,
                    "success": False,
                    "duration_ms": round(
                        (time.perf_counter() - started_at)
                        * 1000,
                        2
                    )
                }
            )

            raise

        emit_event(
            "tool_completed",
            {
                "tool": name,
                "success": result.success,
                "duration_ms": round(
                    (time.perf_counter() - started_at)
                    * 1000,
                    2
                )
            }
        )

        return result

    async def place_confirmed_order(
        self,
        confirmation_id: str
    ):

        started_at = time.perf_counter()

        emit_event(
            "tool_started",
            {
                "tool": "place_order"
            }
        )

        try:

            result = (
                await self.client.place_confirmed_order(
                    confirmation_id
                )
            )

        except Exception:

            emit_event(
                "tool_completed",
                {
                    "tool": "place_order",
                    "success": False,
                    "duration_ms": round(
                        (time.perf_counter() - started_at)
                        * 1000,
                        2
                    )
                }
            )

            raise

        emit_event(
            "tool_completed",
            {
                "tool": "place_order",
                "success": result.success,
                "duration_ms": round(
                    (time.perf_counter() - started_at)
                    * 1000,
                    2
                )
            }
        )

        return result


def instrument_mcp(client):

    if streaming_enabled():

        return TracedMCPClient(client)

    return client