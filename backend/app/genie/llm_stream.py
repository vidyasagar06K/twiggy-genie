import json

from typing import Any

import httpx

from backend.app.genie.llm import (
    LLMError,
    LLMResponse
)

from backend.app.genie.settings import GenieSettings

from backend.app.genie.events import emit_event


def merge_metadata(
    target: dict[str, Any],
    incoming: dict[str, Any]
) -> None:

    for key, value in incoming.items():

        existing = target.get(key)

        if (
            isinstance(existing, dict)
            and isinstance(value, dict)
        ):

            merge_metadata(existing, value)

        elif (
            isinstance(existing, str)
            and isinstance(value, str)
            and existing != value
        ):

            target[key] = existing + value

        else:

            target[key] = value


async def stream_completion(
    settings: GenieSettings,
    messages: list[dict[str, Any]],
    tools: list[dict[str, Any]] | None = None
) -> LLMResponse:

    url = (
        settings.genie_llm_base_url.rstrip("/")
        + "/chat/completions"
    )

    api_key = (
        settings.genie_llm_api_key.get_secret_value()
    )

    if not api_key.strip():

        raise LLMError(
            "LLM API key is not configured."
        )

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "Accept": "text/event-stream"
    }

    payload = {
        "model": settings.genie_llm_model,
        "messages": messages,
        "stream": True,
        "stream_options": {
            "include_usage": True
        }
    }

    if tools:

        payload["tools"] = tools

        payload["tool_choice"] = "auto"

    assistant_message: dict[str, Any] = {
        "role": "assistant",
        "content": ""
    }

    tool_calls: dict[int, dict[str, Any]] = {}

    usage = {}

    finish_reason = None

    stream_finished = False

    emit_event(
        "model_started",
        {
            "model": settings.genie_llm_model
        }
    )

    emit_event("reply_reset", {})

    try:

        async with httpx.AsyncClient(
            timeout=settings.genie_llm_timeout_seconds
        ) as client:

            async with client.stream(
                "POST",
                url,
                headers=headers,
                json=payload
            ) as response:

                if response.status_code in (401, 403):

                    raise LLMError(
                        "LLM authentication failed."
                    )

                if response.status_code == 429:

                    raise LLMError(
                        "LLM rate limit or quota exceeded."
                    )

                if response.status_code >= 400:

                    raise LLMError(
                        "LLM streaming request failed with "
                        f"HTTP {response.status_code}."
                    )

                async for line in response.aiter_lines():

                    if not line.startswith("data:"):

                        continue

                    raw_data = line[5:].strip()

                    if raw_data == "[DONE]":

                        stream_finished = True

                        break

                    if not raw_data:

                        continue

                    try:

                        chunk = json.loads(raw_data)

                    except ValueError:

                        raise LLMError(
                            "Invalid streaming response."
                        ) from None

                    if not isinstance(chunk, dict):

                        raise LLMError(
                            "Invalid streaming response."
                        )

                    if chunk.get("error"):

                        raise LLMError(
                            "The model stream returned an error."
                        )

                    chunk_usage = chunk.get("usage")

                    if isinstance(chunk_usage, dict):

                        usage = chunk_usage

                    choices = chunk.get("choices") or []

                    if not choices:

                        continue

                    choice = choices[0]

                    if choice.get("finish_reason"):

                        finish_reason = choice[
                            "finish_reason"
                        ]

                    delta = choice.get("delta") or {}

                    content = delta.get("content")

                    incoming_calls = (
                        delta.get("tool_calls") or []
                    )

                    # If this model round produces a tool call,
                    # discard any provisional displayed text.

                    if incoming_calls and not tool_calls:

                        emit_event("reply_reset", {})

                    if isinstance(content, str):

                        assistant_message["content"] += (
                            content
                        )

                        if (
                            not tool_calls
                            and not incoming_calls
                            and content
                        ):

                            emit_event(
                                "reply_delta",
                                {
                                    "text": content
                                }
                            )

                    # Preserve provider-specific metadata
                    # for subsequent model requests.
                    # Do not send it to the frontend.

                    extra_content = delta.get(
                        "extra_content"
                    )

                    if isinstance(extra_content, dict):

                        existing = assistant_message.setdefault(
                            "extra_content",
                            {}
                        )

                        merge_metadata(
                            existing,
                            extra_content
                        )

                    # Reconstruct streamed function calls.

                    for position, incoming in enumerate(
                        incoming_calls
                    ):

                        index = incoming.get(
                            "index",
                            position
                        )

                        if not isinstance(index, int):

                            raise LLMError(
                                "Invalid tool-call index."
                            )

                        call = tool_calls.setdefault(
                            index,
                            {
                                "type": "function",
                                "function": {
                                    "name": "",
                                    "arguments": ""
                                }
                            }
                        )

                        incoming_id = incoming.get("id")

                        if isinstance(incoming_id, str):

                            previous_id = call.get("id")

                            if (
                                previous_id
                                and previous_id != incoming_id
                            ):

                                raise LLMError(
                                    "Conflicting tool-call IDs."
                                )

                            call["id"] = incoming_id

                        function = (
                            incoming.get("function") or {}
                        )

                        name = function.get("name")

                        arguments = function.get(
                            "arguments"
                        )

                        if isinstance(name, str):

                            if (
                                name
                                != call["function"]["name"]
                            ):

                                call["function"][
                                    "name"
                                ] += name

                        if isinstance(arguments, str):

                            call["function"][
                                "arguments"
                            ] += arguments

                        metadata = {
                            key: value
                            for key, value in incoming.items()
                            if key not in {
                                "index",
                                "id",
                                "type",
                                "function"
                            }
                        }

                        merge_metadata(
                            call,
                            metadata
                        )

    except httpx.TimeoutException:

        raise LLMError(
            "The model response stream timed out."
        ) from None

    except httpx.RequestError:

        raise LLMError(
            "The model response stream was interrupted."
        ) from None

    if not stream_finished and not finish_reason:

        raise LLMError(
            "The model stream ended unexpectedly."
        )

    if finish_reason not in (None, "stop", "tool_calls"):

        raise LLMError(
            "The model did not complete its response."
        )

    if tool_calls:

        reconstructed_calls = [
            tool_calls[index]
            for index in sorted(tool_calls)
        ]

        for call in reconstructed_calls:

            if (
                not call.get("id")
                or not call["function"]["name"]
            ):

                raise LLMError(
                    "Incomplete streamed tool call."
                )

            try:

                arguments = json.loads(
                    call["function"]["arguments"]
                )

                if not isinstance(arguments, dict):

                    raise ValueError(
                        "Invalid tool arguments."
                    )

            except (ValueError, TypeError):

                raise LLMError(
                    "Incomplete streamed tool arguments."
                ) from None

        assistant_message["tool_calls"] = (
            reconstructed_calls
        )

        if not assistant_message["content"]:

            assistant_message["content"] = None

    emit_event(
        "model_completed",
        {
            "finish_reason": finish_reason,
            "tool_calls": len(tool_calls)
        }
    )

    return LLMResponse(
        message=assistant_message,
        usage=usage,
        finish_reason=finish_reason
    )