from dataclasses import dataclass
from typing import Any

import httpx

from backend.app.genie.events import streaming_enabled

from backend.app.genie.settings import (
    GenieSettings,
    get_genie_settings
)


class LLMError(Exception):
    pass


@dataclass
class LLMResponse:

    message: dict[str, Any]
    usage: dict[str, Any]
    finish_reason: str | None

    @property
    def content(self) -> str:

        content = self.message.get("content")

        return content if isinstance(content, str) else ""

    @property
    def tool_calls(self) -> list[dict[str, Any]]:

        return self.message.get("tool_calls") or []


class GenieLLM:

    def __init__(
        self,
        settings: GenieSettings | None = None
    ):

        self.settings = settings or get_genie_settings()

    async def complete(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None
    ) -> LLMResponse:

        # Use the streaming adapter when an active
        # streaming event context is available.

        if streaming_enabled():

            from backend.app.genie.llm_stream import (
                stream_completion
            )

            return await stream_completion(
                settings=self.settings,
                messages=messages,
                tools=tools
            )

        # Existing non-streaming LLM implementation.

        url = (
            self.settings.genie_llm_base_url.rstrip("/")
            + "/chat/completions"
        )

        api_key = (
            self.settings.genie_llm_api_key.get_secret_value()
        )

        if not api_key.strip():

            raise LLMError(
                "LLM API key is not configured."
            )

        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json"
        }

        payload = {
            "model": self.settings.genie_llm_model,
            "messages": messages,
            "stream": False
        }

        if tools:

            payload["tools"] = tools

            payload["tool_choice"] = "auto"

        try:

            async with httpx.AsyncClient(
                timeout=self.settings.genie_llm_timeout_seconds
            ) as client:

                response = await client.post(
                    url,
                    headers=headers,
                    json=payload
                )

        except httpx.TimeoutException:

            raise LLMError(
                "The language model request timed out."
            ) from None

        except httpx.RequestError:

            raise LLMError(
                "Unable to connect to the language model."
            ) from None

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
                f"LLM provider returned HTTP {response.status_code}."
            )

        try:

            data = response.json()

            choice = data["choices"][0]

            message = choice["message"]

            if not isinstance(message, dict):

                raise TypeError(
                    "Invalid assistant message"
                )

            if message.get("role") != "assistant":

                raise ValueError(
                    "Invalid assistant role"
                )

            return LLMResponse(
                message=message,
                usage=data.get("usage") or {},
                finish_reason=choice.get("finish_reason")
            )

        except (
            ValueError,
            KeyError,
            IndexError,
            TypeError
        ):

            raise LLMError(
                "The language model returned an invalid response."
            ) from None