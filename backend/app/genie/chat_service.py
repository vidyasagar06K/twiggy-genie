import asyncio
import time

from datetime import datetime, timezone
from uuid import UUID

from cryptography.fernet import Fernet, InvalidToken
from starlette.concurrency import run_in_threadpool

from backend.app.genie.settings import get_genie_settings

from backend.app.genie.conversation_store import (
    ConversationError,
    TurnLease,
    begin_turn,
    finish_turn,
    abort_turn
)

from backend.app.genie.mcp_client import connect_genie_mcp

from backend.app.genie.events import instrument_mcp

from backend.app.genie.workflow import (
    AgentTurnResult,
    PendingPreview,
    run_agent_turn
)

from backend.app.schemas.genie import (
    ChatRequest,
    ChatResponse
)

from backend.app.genie.order_commands import (
    parse_order_command,
    execute_order_command
)

from backend.app.genie.checkout_commands import (
    is_checkout_preview_request,
    execute_checkout_preview
)

from backend.app.genie.preference_memory import (
    get_preference_memory
)


APPROVAL_MESSAGES = frozenset({
    "yes",
    "yes please",
    "yes, please",
    "confirm",
    "confirm order",
    "confirm the order",
    "place order",
    "place the order",
    "yes, place the order",
    "go ahead",
    "haan",
    "han"
})


DECLINE_MESSAGES = frozenset({
    "no",
    "no thanks",
    "no, thanks",
    "do not place the order",
    "don't place the order",
    "cancel checkout",
    "cancel preview"
})


def normalize_message(message: str) -> str:

    normalized = " ".join(
        message.casefold().strip().split()
    )

    return normalized.rstrip(".!").strip()


def is_explicit_approval(message: str) -> bool:

    return (
        normalize_message(message)
        in APPROVAL_MESSAGES
    )


def get_cipher() -> Fernet:

    secret = get_genie_settings().genie_state_key

    if secret is None:

        raise ConversationError(
            "Genie encryption is not configured.",
            status_code=503
        )

    try:

        return Fernet(
            secret.get_secret_value().encode()
        )

    except (ValueError, TypeError):

        raise ConversationError(
            "Genie encryption configuration is invalid.",
            status_code=503
        ) from None


def parse_expiry(value: str) -> datetime:

    expires_at = datetime.fromisoformat(
        value.replace("Z", "+00:00")
    )

    if expires_at.tzinfo is None:

        raise ValueError(
            "Confirmation expiry requires a timezone."
        )

    return expires_at


def simple_result(
    reply: str,
    status: str
) -> AgentTurnResult:

    return AgentTurnResult(
        reply=reply,
        status=status,
        trace=[],
        usage={
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "total_tokens": 0
        },
        model_rounds=0,
        tool_count=0
    )


async def handle_approval(
    mcp,
    lease: TurnLease,
    cipher: Fernet
) -> AgentTurnResult:

    now = datetime.now(timezone.utc)

    if not lease.pending_ciphertext:

        return simple_result(
            "There is no active order preview to confirm. "
            "Ask me to preview your cart first.",
            "no_pending_confirmation"
        )

    if (
        lease.pending_expires_at is None
        or lease.pending_expires_at <= now
    ):

        return simple_result(
            "Your order preview has expired. "
            "Please request a fresh preview.",
            "confirmation_expired"
        )

    if lease.pending_stage not in {
        "INITIAL",
        "HIGH_VALUE_SECOND"
    }:

        return simple_result(
            "The confirmation state is invalid. "
            "Please request a fresh preview.",
            "confirmation_rejected"
        )

    try:

        confirmation_id = cipher.decrypt(
            lease.pending_ciphertext.encode()
        ).decode()

    except (InvalidToken, UnicodeError):

        return simple_result(
            "The saved confirmation is no longer valid. "
            "Please request a new preview.",
            "confirmation_rejected"
        )

    started_at = time.perf_counter()

    # This is the only order-placement execution path
    # inside the conversational agent.
    # No LLM decision is involved.

    response = await mcp.place_confirmed_order(
        confirmation_id
    )

    duration_ms = round(
        (time.perf_counter() - started_at) * 1000,
        2
    )

    result = simple_result(
        "The order could not be confirmed. "
        "Please check your cart or order history "
        "before trying again.",
        "confirmation_rejected"
    )

    result.trace = [{
        "tool": "place_order",
        "success": response.success,
        "duration_ms": duration_ms
    }]

    result.tool_count = 1

    if not response.success:

        return result

    if not isinstance(response.data, dict):

        return result

    data = response.data

    outcome = data.get("outcome")

    # High-value order confirmation.

    if outcome == "additional_confirmation_required":

        if lease.pending_stage != "INITIAL":

            return result

        new_confirmation_id = data.get(
            "confirmation_id"
        )

        expires_at = data.get("expires_at")

        if (
            not isinstance(new_confirmation_id, str)
            or not new_confirmation_id
            or not isinstance(expires_at, str)
        ):

            return result

        total = data.get("total")

        preview = dict(
            lease.pending_preview or {}
        )

        preview["expires_at"] = expires_at

        preview["requires_additional_confirmation"] = True

        result.reply = (
            f"Your order total is ₹{total}, which requires "
            "a second confirmation.\n\n"
            "Your first confirmation has been recorded. "
            "Please reply 'Yes' again to confirm this "
            "high-value order."
        )

        result.status = (
            "awaiting_additional_confirmation"
        )

        result.pending = PendingPreview(
            confirmation_id=new_confirmation_id,
            expires_at=expires_at,
            preview=preview
        )

        return result

    # Successfully placed order.

    if outcome == "placed":

        order = data.get("order")

        if not isinstance(order, dict):

            return simple_result(
                "Check your order history to verify "
                "the result of your confirmation.",
                "confirmation_result_unknown"
            )

        order_id = order.get("order_id")

        if not order_id:

            return simple_result(
                "Check your order history to verify "
                "the result of your confirmation.",
                "confirmation_result_unknown"
            )

        total = order.get("total")

        eta = order.get("eta_minutes")

        status = order.get("status")

        result.reply = (
            "Your order has been placed successfully!\n\n"
            f"Order ID: {order_id}\n"
            f"Total: ₹{total}\n"
            f"Estimated delivery: {eta} minutes\n"
            f"Status: {status}"
        )

        result.status = "order_placed"

        return result

    return result


async def handle_chat(
    user_id: UUID,
    token: str,
    request: ChatRequest
) -> ChatResponse:

    cipher = get_cipher()

    approval = is_explicit_approval(
        request.message
    )

    # Retrieve and lock the conversation state
    # for the current processing turn.

    lease = await run_in_threadpool(
        begin_turn,
        user_id,
        request.conversation_id,
        request.expected_version,
        request.message,
        approval
    )

    finished = False

    try:

        async with asyncio.timeout(120):

            # Handle explicit refusal of a pending preview.

            if (
                normalize_message(request.message)
                in DECLINE_MESSAGES
                and lease.pending_ciphertext
            ):

                result = simple_result(
                    "Order confirmation cancelled. "
                    "Your cart has not been changed.",
                    "confirmation_cancelled"
                )

            else:

                async with connect_genie_mcp(token) as raw_mcp:

                    # Enable live MCP trace events when
                    # processing a streaming request.

                    mcp = instrument_mcp(raw_mcp)

                    # Explicit human order confirmation.

                    if approval:

                        result = await handle_approval(
                            mcp,
                            lease,
                            cipher
                        )

                    # Controlled checkout preview.
                    # This prevents explicit preview requests
                    # from being interpreted as only view_cart.

                    elif is_checkout_preview_request(
                        request.message
                    ):

                        result = await execute_checkout_preview(
                            mcp
                        )

                    else:

                        # Check for controlled tracking
                        # or cancellation commands.

                        command = parse_order_command(
                            request.message
                        )

                        if command is not None:

                            result = (
                                await execute_order_command(
                                    mcp=mcp,
                                    user_id=user_id,
                                    conversation_id=(
                                        lease.conversation_id
                                    ),
                                    command=command,
                                    had_pending_preview=bool(
                                        lease.pending_ciphertext
                                    )
                                )
                            )

                        else:

                            # Process other natural-language
                            # requests using LangGraph.

                            # Retrieve preference memory
                            # belonging to the authenticated user.

                            preferences = await run_in_threadpool(
                                get_preference_memory,
                                user_id
                            )

                            # Provide historical preferences
                            # as context, not authorization.

                            result = await run_agent_turn(
                                mcp=mcp,
                                user_message=request.message,
                                history=lease.history,
                                preference_memory=preferences.model_dump(
                                    mode="json"
                                )
                            )

        # Prepare the persistent confirmation state.

        pending_ciphertext = None

        pending_preview = None

        pending_stage = None

        pending_expires_at = None

        if result.pending is not None:

            try:

                expiry = parse_expiry(
                    result.pending.expires_at
                )

            except (ValueError, TypeError):

                expiry = None

            if (
                expiry is None
                or expiry <= datetime.now(timezone.utc)
            ):

                result.reply = (
                    "The order preview is no longer valid. "
                    "Please request a fresh preview."
                )

                result.status = "confirmation_expired"

            else:

                # Encrypt the confirmation credential
                # before storing it in PostgreSQL.

                pending_ciphertext = cipher.encrypt(
                    result.pending.confirmation_id.encode()
                ).decode()

                pending_preview = result.pending.preview

                pending_expires_at = expiry

                pending_stage = (
                    "HIGH_VALUE_SECOND"
                    if result.status
                    == "awaiting_additional_confirmation"
                    else "INITIAL"
                )

        # Persist the user message, assistant response,
        # trace, token usage and pending approval state.

        version = await run_in_threadpool(
            finish_turn,
            user_id,
            lease,
            request.message,
            result.reply,
            result.status,
            result.trace,
            result.usage,
            pending_ciphertext,
            pending_preview,
            pending_stage,
            pending_expires_at
        )

        finished = True

        return ChatResponse(
            conversation_id=lease.conversation_id,
            version=version,
            reply=result.reply,
            status=result.status,
            pending_preview=pending_preview,
            trace=result.trace,
            usage=result.usage,
            model_rounds=result.model_rounds,
            tool_count=result.tool_count
        )

    finally:

        # Release the processing lease if the turn failed.

        if not finished:

            await run_in_threadpool(
                abort_turn,
                user_id,
                lease
            )