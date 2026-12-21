from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import select, func
from sqlalchemy.orm import Session

from backend.app.database import get_engine

from backend.app.models.conversation import (
    Conversation,
    ConversationMessage
)

from backend.app.genie.conversation_store import (
    ConversationError
)

from backend.app.genie.sanitizer import sanitize_tool_data

from backend.app.schemas.genie import (
    ConversationSummary,
    ConversationListResponse,
    ConversationMessageResponse,
    ConversationDetailResponse
)


def build_conversation_summary(
    conversation: Conversation
) -> ConversationSummary:

    now = datetime.now(timezone.utc)

    has_pending = bool(
        conversation.pending_confirmation_ciphertext
        and conversation.pending_expires_at
        and conversation.pending_expires_at > now
    )

    is_processing = bool(
        conversation.active_turn_id
        and conversation.active_turn_expires_at
        and conversation.active_turn_expires_at > now
    )

    return ConversationSummary(
        conversation_id=conversation.id,
        title=conversation.title,
        version=conversation.version,
        created_at=conversation.created_at,
        updated_at=conversation.updated_at,
        has_pending_confirmation=has_pending,
        is_processing=is_processing
    )


def list_conversations(
    user_id: UUID,
    limit: int = 20,
    offset: int = 0
) -> ConversationListResponse:

    with Session(get_engine()) as db:

        total_count = db.scalar(
            select(func.count())
            .select_from(Conversation)
            .where(
                Conversation.user_id == user_id
            )
        ) or 0

        conversations = db.scalars(
            select(Conversation)
            .where(
                Conversation.user_id == user_id
            )
            .order_by(
                Conversation.updated_at.desc(),
                Conversation.id.desc()
            )
            .limit(limit)
            .offset(offset)
        ).all()

        return ConversationListResponse(
            conversations=[
                build_conversation_summary(conversation)
                for conversation in conversations
            ],
            total_count=total_count,
            limit=limit,
            offset=offset
        )


def get_conversation(
    user_id: UUID,
    conversation_id: UUID,
    limit: int = 50,
    offset: int = 0
) -> ConversationDetailResponse:

    with Session(get_engine()) as db:

        conversation = db.scalar(
            select(Conversation)
            .where(
                Conversation.id == conversation_id,
                Conversation.user_id == user_id
            )
            .with_for_update(read=True)
        )

        if conversation is None:

            raise ConversationError(
                "Conversation not found.",
                status_code=404
            )

        summary = build_conversation_summary(
            conversation
        )

        filters = (
            ConversationMessage.conversation_id
            == conversation_id,
            ConversationMessage.visible.is_(True),
            ConversationMessage.role.in_(
                ["user", "assistant"]
            )
        )

        total_messages = db.scalar(
            select(func.count())
            .select_from(ConversationMessage)
            .where(*filters)
        ) or 0

        messages = db.scalars(
            select(ConversationMessage)
            .where(*filters)
            .order_by(
                ConversationMessage.sequence.desc()
            )
            .limit(limit)
            .offset(offset)
        ).all()

        visible_messages = []

        for message in reversed(messages):

            payload = message.payload

            visible_messages.append(
                ConversationMessageResponse(
                    message_id=message.id,
                    sequence=message.sequence,
                    role=message.role,
                    content=payload.get("content", ""),
                    created_at=message.created_at,
                    status=payload.get("status"),
                    trace=payload.get("trace") or [],
                    usage=payload.get("usage") or {}
                )
            )

        return ConversationDetailResponse(
            conversation=summary,
            messages=visible_messages,
            total_messages=total_messages,
            limit=limit,
            offset=offset,
            pending_preview=(
                sanitize_tool_data(
                    conversation.pending_preview
                )
                if summary.has_pending_confirmation
                else None
            ),
            pending_stage=(
                conversation.pending_stage
                if summary.has_pending_confirmation
                else None
            ),
            pending_expires_at=(
                conversation.pending_expires_at
                if summary.has_pending_confirmation
                else None
            )
        )