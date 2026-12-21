import re
import time

from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from starlette.concurrency import run_in_threadpool

from backend.app.database import get_engine

from backend.app.models.conversation import (
    Conversation,
    ConversationMessage
)

from backend.app.genie.workflow import AgentTurnResult


UUID_PATTERN = (
    r"[0-9a-fA-F]{8}-"
    r"[0-9a-fA-F]{4}-"
    r"[0-9a-fA-F]{4}-"
    r"[0-9a-fA-F]{4}-"
    r"[0-9a-fA-F]{12}"
)


@dataclass
class OrderCommand:

    action: Literal["track", "cancel"]

    order_id: str | None = None


TRACK_COMMANDS = frozenset({
    "track order",
    "track my order",
    "track my last order",
    "track my latest order",
    "track it",
    "where is my order",
    "where is my food",
    "what is my order status",
    "what is the status of my order",
    "check my order status"
})


CANCEL_COMMANDS = frozenset({
    "cancel order",
    "cancel my order",
    "cancel my last order",
    "cancel my latest order",
    "cancel it"
})


def parse_order_command(
    message: str
) -> OrderCommand | None:

    normalized = " ".join(
        message.casefold().strip().split()
    ).rstrip(".!?")

    for prefix in (
        "could you please ",
        "can you please ",
        "could you ",
        "can you ",
        "please "
    ):

        if normalized.startswith(prefix):

            normalized = normalized[len(prefix):]

            break

    normalized = normalized.removesuffix(" please")

    if normalized in TRACK_COMMANDS:

        return OrderCommand(
            action="track"
        )

    if normalized in CANCEL_COMMANDS:

        return OrderCommand(
            action="cancel"
        )

    match = re.fullmatch(
        rf"(track|cancel)\s+(?:order\s+)?"
        rf"({UUID_PATTERN})",
        normalized
    )

    if match:

        action = match.group(1)

        order_id = str(
            UUID(match.group(2))
        )

        return OrderCommand(
            action=action,
            order_id=order_id
        )

    return None


def find_last_placed_order(
    user_id: UUID,
    conversation_id: UUID
) -> str | None:

    with Session(get_engine()) as db:

        payload = db.scalar(
            select(ConversationMessage.payload)
            .join(
                Conversation,
                Conversation.id
                == ConversationMessage.conversation_id
            )
            .where(
                Conversation.user_id == user_id,
                Conversation.id == conversation_id,
                ConversationMessage.role == "assistant",
                ConversationMessage.visible.is_(True),
                ConversationMessage.payload[
                    "status"
                ].as_string() == "order_placed"
            )
            .order_by(
                ConversationMessage.sequence.desc()
            )
            .limit(1)
        )

        if not payload:

            return None

        # Accept an order ID only from a stored response
        # produced by our deterministic placement handler.

        content = payload.get("content", "")

        match = re.search(
            rf"^Order ID:\s*({UUID_PATTERN})\s*$",
            content,
            flags=re.MULTILINE
        )

        if not match:

            return None

        return str(
            UUID(match.group(1))
        )


def build_result(
    reply: str,
    status: str,
    trace: list[dict] | None = None
) -> AgentTurnResult:

    trace = trace or []

    return AgentTurnResult(
        reply=reply,
        status=status,
        trace=trace,
        usage={
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "total_tokens": 0
        },
        model_rounds=0,
        tool_count=len(trace)
    )


async def execute_order_command(
    mcp,
    user_id: UUID,
    conversation_id: UUID,
    command: OrderCommand,
    had_pending_preview: bool = False
) -> AgentTurnResult:

    if (
        had_pending_preview
        and command.action == "cancel"
        and command.order_id is None
    ):

        return build_result(
            "Your pending checkout has been cancelled. "
            "No previously placed order was cancelled. "
            "Your cart has not been changed.",
            "confirmation_cancelled"
        )

    if (
        had_pending_preview
        and command.action == "track"
        and command.order_id is None
    ):

        return build_result(
            "This checkout has not been placed yet. "
            "Provide an existing order ID to track "
            "an earlier order, or request a fresh preview.",
            "order_id_required"
        )

    order_id = command.order_id

    if order_id is None:

        order_id = await run_in_threadpool(
            find_last_placed_order,
            user_id,
            conversation_id
        )

    if order_id is None:

        return build_result(
            "Please provide your order ID so I can "
            f"{command.action} the correct order.",
            "order_id_required"
        )

    tool_name = (
        "track_order"
        if command.action == "track"
        else "cancel_order"
    )

    started_at = time.perf_counter()

    result = await mcp.call_model_tool(
        tool_name,
        {
            "order_id": order_id
        }
    )

    duration_ms = round(
        (time.perf_counter() - started_at) * 1000,
        2
    )

    trace = [{
        "tool": tool_name,
        "success": result.success,
        "duration_ms": duration_ms
    }]

    if (
        not result.success
        or not isinstance(result.data, dict)
    ):

        return build_result(
            "I could not complete this order request. "
            "The order may be unavailable, or the "
            "requested action may no longer be permitted.",
            "order_action_rejected",
            trace
        )

    order = result.data.get(
        "order",
        result.data
    )

    if not isinstance(order, dict):

        return build_result(
            "The server returned an invalid order response.",
            "order_action_rejected",
            trace
        )

    status = order.get("status")

    if command.action == "cancel":

        if status != "CANCELLED":

            return build_result(
                "I could not confirm that the order "
                "was cancelled.",
                "order_action_rejected",
                trace
            )

        return build_result(
            "Your order has been cancelled successfully."
            f"\n\nOrder ID: {order_id}"
            f"\nStatus: {status}",
            "order_cancelled",
            trace
        )

    if not isinstance(status, str):

        return build_result(
            "The order status is currently unavailable.",
            "order_action_rejected",
            trace
        )

    restaurant_name = order.get(
        "restaurant_name",
        "Your selected restaurant"
    )

    lines = [
        "Here is your current order status:",
        "",
        f"Order ID: {order_id}",
        f"Restaurant: {restaurant_name}",
        f"Status: {status}"
    ]

    remaining = order.get(
        "remaining_simulation_seconds"
    )

    if (
        status not in {"DELIVERED", "CANCELLED"}
        and remaining is not None
    ):

        lines.append(
            f"Demo countdown: {remaining} seconds"
        )

    if order.get("can_cancel") is True:

        lines.append(
            "This order is currently eligible for cancellation."
        )

    return build_result(
        "\n".join(lines),
        "order_tracked",
        trace
    )