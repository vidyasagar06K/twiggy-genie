import asyncio
import time

from typing import Any
from uuid import UUID

from backend.app.genie.mcp_client import connect_genie_mcp
from backend.app.genie.streaming import encode_sse


POLL_INTERVAL_SECONDS = 2

MAX_STREAM_SECONDS = 300


TERMINAL_STATUSES = frozenset({
    "DELIVERED",
    "CANCELLED"
})


class OrderStreamError(Exception):

    def __init__(
        self,
        message: str,
        status_code: int = 503
    ):

        super().__init__(message)

        self.status_code = status_code


async def fetch_tracking_snapshot(
    token: str,
    order_id: UUID
) -> dict[str, Any]:

    try:

        async with connect_genie_mcp(token) as mcp:

            result = await mcp.call_model_tool(
                "track_order",
                {
                    "order_id": str(order_id)
                }
            )

    except Exception:

        raise OrderStreamError(
            "Unable to retrieve the order status."
        ) from None

    if not result.success:

        raise OrderStreamError(
            "Order not found or unavailable.",
            status_code=404
        )

    if not isinstance(result.data, dict):

        raise OrderStreamError(
            "Invalid order tracking response."
        )

    data = result.data.get(
        "order",
        result.data
    )

    if not isinstance(data, dict):

        raise OrderStreamError(
            "Invalid order tracking data."
        )

    if str(data.get("order_id")) != str(order_id):

        raise OrderStreamError(
            "Invalid order identifier returned."
        )

    status = data.get("status")

    if not isinstance(status, str):

        raise OrderStreamError(
            "Order status unavailable."
        )

    events = []

    for event in data.get("events", []):

        if not isinstance(event, dict):

            continue

        events.append({
            key: value
            for key, value in event.items()
            if key in {
                "sequence",
                "status",
                "occurred_at",
                "timestamp",
                "event_at",
                "at",
                "created_at"
            }
        })

    return {
        "order_id": str(order_id),
        "restaurant_name": data.get("restaurant_name"),
        "status": status,
        "eta_minutes": data.get("eta_minutes"),
        "remaining_simulation_seconds": data.get(
            "remaining_simulation_seconds"
        ),
        "simulation_delivery_at": data.get(
            "simulation_delivery_at"
        ),
        "next_status": data.get("next_status"),
        "next_status_at": data.get("next_status_at"),
        "can_cancel": data.get("can_cancel"),
        "events": events
    }


async def stream_order_updates(
    token: str,
    order_id: UUID,
    initial_snapshot: dict[str, Any]
):

    started_at = time.monotonic()

    snapshot = initial_snapshot

    yield encode_sse(
        "order_update",
        snapshot
    )

    while True:

        if snapshot["status"] in TERMINAL_STATUSES:

            yield encode_sse(
                "done",
                {
                    "success": True,
                    "terminal": True,
                    "status": snapshot["status"]
                }
            )

            return

        elapsed = time.monotonic() - started_at

        if elapsed >= MAX_STREAM_SECONDS:

            yield encode_sse(
                "done",
                {
                    "success": True,
                    "terminal": False,
                    "reason": "reconnect_required"
                }
            )

            return

        await asyncio.sleep(
            POLL_INTERVAL_SECONDS
        )

        try:

            updated_snapshot = (
                await fetch_tracking_snapshot(
                    token,
                    order_id
                )
            )

        except OrderStreamError as error:

            yield encode_sse(
                "error",
                {
                    "status_code": error.status_code,
                    "message": str(error)
                }
            )

            yield encode_sse(
                "done",
                {
                    "success": False,
                    "terminal": False
                }
            )

            return

        if updated_snapshot != snapshot:

            snapshot = updated_snapshot

            yield encode_sse(
                "order_update",
                snapshot
            )

        else:

            yield ": heartbeat\n\n"