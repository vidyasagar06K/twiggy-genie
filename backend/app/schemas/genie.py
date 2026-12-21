from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field, field_validator


class ChatRequest(BaseModel):

    conversation_id: UUID | None = None

    expected_version: int | None = Field(
        default=None,
        ge=0
    )

    message: str = Field(
        min_length=1,
        max_length=2000
    )

    @field_validator("message")
    @classmethod
    def validate_message(cls, value: str) -> str:

        value = value.strip()

        if not value:

            raise ValueError("Message cannot be empty.")

        return value


class ChatResponse(BaseModel):

    conversation_id: UUID

    version: int

    reply: str

    status: str

    pending_preview: dict[str, Any] | None = None

    trace: list[dict[str, Any]] = Field(
        default_factory=list
    )

    usage: dict[str, int] = Field(
        default_factory=dict
    )

    model_rounds: int = 0

    tool_count: int = 0