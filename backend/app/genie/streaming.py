import asyncio
import json
import logging

from typing import Any
from uuid import UUID

from backend.app.genie.events import event_sink

from backend.app.genie.chat_service import handle_chat

from backend.app.genie.conversation_store import (
    ConversationError
)

from backend.app.schemas.genie import ChatRequest


logger = logging.getLogger(__name__)


ACTIVE_STREAM_TASKS: set[asyncio.Task] = set()


def encode_sse(
    event: str,
    data: dict[str, Any]
) -> str:

    payload = json.dumps(
        data,
        ensure_ascii=False
    )

    return (
        f"event: {event}\n"
        f"data: {payload}\n\n"
    )


async def stream_chat(
    user_id: UUID,
    token: str,
    request: ChatRequest
):

    queue: asyncio.Queue = asyncio.Queue()

    connected = True

    def publish(
        event: str,
        data: dict[str, Any]
    ) -> None:

        if not connected:

            return

        # Prevent slow clients from accumulating
        # unlimited provisional text chunks.

        if (
            event == "reply_delta"
            and queue.qsize() >= 128
        ):

            return

        queue.put_nowait(
            (event, data)
        )

    async def producer():

        context_token = event_sink.set(publish)

        completed = False

        try:

            result = await handle_chat(
                user_id=user_id,
                token=token,
                request=request
            )

            publish(
                "final",
                result.model_dump(mode="json")
            )

            completed = True

        except ConversationError as error:

            publish(
                "error",
                {
                    "status_code": error.status_code,
                    "message": str(error)
                }
            )

        except Exception as error:

            logger.warning(
                "Genie streaming request failed: %s",
                type(error).__name__
            )

            publish(
                "error",
                {
                    "status_code": 503,
                    "message": (
                        "The agent could not complete "
                        "the request. Check your cart "
                        "or order history before retrying."
                    )
                }
            )

        finally:

            event_sink.reset(context_token)

            publish(
                "done",
                {
                    "success": completed
                }
            )

    task = asyncio.create_task(producer())

    ACTIVE_STREAM_TASKS.add(task)

    task.add_done_callback(
        ACTIVE_STREAM_TASKS.discard
    )

    try:

        yield encode_sse(
            "started",
            {
                "message": "Request received."
            }
        )

        while True:

            try:

                event, data = await asyncio.wait_for(
                    queue.get(),
                    timeout=10
                )

            except TimeoutError:

                yield ": heartbeat\n\n"

                continue

            yield encode_sse(
                event,
                data
            )

            if event == "done":

                break

    finally:

        connected = False

        # Do not automatically cancel a processing turn
        # merely because the browser disconnects.
        # It may already have executed a cart mutation
        # or an explicitly authorized placement.