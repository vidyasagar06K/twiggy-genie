import re
import time

from backend.app.genie.workflow import (
    AgentTurnResult,
    PendingPreview,
    format_order_preview
)

from backend.app.genie.sanitizer import sanitize_tool_data


PREVIEW_COMMANDS = frozenset({
    "checkout",
    "check out",
    "preview order",
    "preview my order",
    "preview the order",
    "preview my cart",
    "preview my existing cart",
    "preview my cart for checkout",
    "preview my existing cart for checkout",
    "show order preview",
    "show my order preview",
    "show me my order preview",
    "show me the order preview",
    "generate an order preview",
    "i want to checkout"
})


SAFE_SUFFIXES = frozenset({
    "do not place the order",
    "don't place the order",
    "do not change my cart",
    "do not change the cart",
    "do not change it",
    "do not change the items or quantities",
    "do not change it or place the order",
    "wait for my confirmation",
    "ask for my confirmation"
})


def is_checkout_preview_request(
    message: str
) -> bool:

    normalized = " ".join(
        message.casefold().strip().split()
    )

    clauses = [
        clause.strip()
        for clause in re.split(r"[.!?]+", normalized)
        if clause.strip()
    ]

    if not clauses:

        return False

    if clauses[0] not in PREVIEW_COMMANDS:

        return False

    return all(
        clause in SAFE_SUFFIXES
        for clause in clauses[1:]
    )


async def execute_checkout_preview(
    mcp
) -> AgentTurnResult:

    started_at = time.perf_counter()

    response = await mcp.call_model_tool(
        "preview_order",
        {}
    )

    duration_ms = round(
        (time.perf_counter() - started_at) * 1000,
        2
    )

    result = AgentTurnResult(
        reply=(
            "I could not generate an order preview. "
            "Please check your cart and applicable "
            "ordering restrictions."
        ),
        status="preview_rejected",
        trace=[{
            "tool": "preview_order",
            "success": response.success,
            "duration_ms": duration_ms
        }],
        usage={
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "total_tokens": 0
        },
        model_rounds=0,
        tool_count=1
    )

    if not response.success:

        return result

    if not isinstance(response.data, dict):

        return result

    data = response.data

    confirmation_id = data.get(
        "confirmation_id"
    )

    expires_at = data.get(
        "expires_at"
    )

    if (
        not isinstance(confirmation_id, str)
        or not confirmation_id
        or not isinstance(expires_at, str)
        or not expires_at
    ):

        return result

    safe_preview = sanitize_tool_data(data)

    if not isinstance(
        safe_preview.get("cart"),
        dict
    ):

        return result

    result.reply = format_order_preview(
        safe_preview
    )

    result.status = "awaiting_confirmation"

    result.pending = PendingPreview(
        confirmation_id=confirmation_id,
        expires_at=expires_at,
        preview=safe_preview
    )

    return result