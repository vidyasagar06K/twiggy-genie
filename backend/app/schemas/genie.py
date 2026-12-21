from datetime import datetime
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


class ConversationSummary(BaseModel):

    conversation_id: UUID

    title: str

    version: int

    created_at: datetime

    updated_at: datetime

    has_pending_confirmation: bool

    is_processing: bool


class ConversationListResponse(BaseModel):

    conversations: list[ConversationSummary]

    total_count: int

    limit: int

    offset: int


class ConversationMessageResponse(BaseModel):

    message_id: UUID

    sequence: int

    role: str

    content: str

    created_at: datetime

    status: str | None = None

    trace: list[dict[str, Any]] = Field(
        default_factory=list
    )

    usage: dict[str, int] = Field(
        default_factory=dict
    )


class ConversationDetailResponse(BaseModel):

    conversation: ConversationSummary

    messages: list[ConversationMessageResponse]

    total_messages: int

    limit: int

    offset: int

    pending_preview: dict[str, Any] | None = None

    pending_stage: str | None = None

    pending_expires_at: datetime | None = None