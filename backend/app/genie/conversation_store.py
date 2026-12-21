from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import select, func
from sqlalchemy.orm import Session

from backend.app.database import get_engine
from backend.app.models.conversation import (
    Conversation,
    ConversationMessage
)


TURN_LEASE_SECONDS = 180


class ConversationError(Exception):

    def __init__(
        self,
        message: str,
        status_code: int = 409
    ):

        super().__init__(message)

        self.status_code = status_code


@dataclass
class TurnLease:

    conversation_id: UUID

    turn_id: UUID

    history: list[dict[str, str]]

    pending_ciphertext: str | None = field(
        repr=False
    )

    pending_preview: dict[str, Any] | None

    pending_stage: str | None

    pending_expires_at: datetime | None


def utc_now() -> datetime:

    return datetime.now(timezone.utc)


def lock_conversation(
    db: Session,
    user_id: UUID,
    conversation_id: UUID
) -> Conversation:

    conversation = db.scalar(
        select(Conversation)
        .where(
            Conversation.id == conversation_id,
            Conversation.user_id == user_id
        )
        .with_for_update()
    )

    if conversation is None:

        raise ConversationError(
            "Conversation not found.",
            status_code=404
        )

    return conversation


def clear_pending(
    conversation: Conversation
) -> None:

    conversation.pending_confirmation_ciphertext = None

    conversation.pending_preview = None

    conversation.pending_stage = None

    conversation.pending_expires_at = None


def begin_turn(
    user_id: UUID,
    conversation_id: UUID | None,
    expected_version: int | None,
    user_message: str,
    is_approval: bool
) -> TurnLease:

    now = utc_now()

    with Session(get_engine()) as db:

        if conversation_id is None:

            if expected_version not in (None, 0):

                raise ConversationError(
                    "Invalid conversation version."
                )

            conversation = Conversation(
                user_id=user_id,
                title=user_message[:100],
                version=0
            )

            db.add(conversation)

            db.flush()

        else:

            conversation = lock_conversation(
                db,
                user_id,
                conversation_id
            )

        if (
            expected_version is not None
            and conversation.version != expected_version
        ):

            raise ConversationError(
                "The conversation has changed. "
                "Refresh before continuing."
            )

        if (
            conversation.active_turn_id is not None
            and conversation.active_turn_expires_at is not None
            and conversation.active_turn_expires_at > now
        ):

            raise ConversationError(
                "Another request is currently processing "
                "in this conversation."
            )

        if (
            is_approval
            and conversation.pending_confirmation_ciphertext
            and expected_version is None
        ):

            raise ConversationError(
                "The current conversation version is "
                "required to confirm an order."
            )

        recent_messages = db.scalars(
            select(ConversationMessage)
            .where(
                ConversationMessage.conversation_id
                == conversation.id,
                ConversationMessage.visible.is_(True),
                ConversationMessage.role.in_(
                    ["user", "assistant"]
                )
            )
            .order_by(
                ConversationMessage.sequence.desc()
            )
            .limit(12)
        ).all()

        history = []

        for message in reversed(recent_messages):

            content = message.payload.get("content")

            if isinstance(content, str):

                history.append({
                    "role": message.role,
                    "content": content
                })

        turn_id = uuid4()

        lease = TurnLease(
            conversation_id=conversation.id,
            turn_id=turn_id,
            history=history,
            pending_ciphertext=(
                conversation.pending_confirmation_ciphertext
            ),
            pending_preview=conversation.pending_preview,
            pending_stage=conversation.pending_stage,
            pending_expires_at=(
                conversation.pending_expires_at
            )
        )

        # Consume the current pending approval before
        # starting any new external tool execution.

        clear_pending(conversation)

        conversation.active_turn_id = turn_id

        conversation.active_turn_expires_at = (
            now + timedelta(seconds=TURN_LEASE_SECONDS)
        )

        db.commit()

        return lease


def finish_turn(
    user_id: UUID,
    lease: TurnLease,
    user_message: str,
    assistant_reply: str,
    status: str,
    trace: list[dict[str, Any]],
    usage: dict[str, int],
    pending_ciphertext: str | None = None,
    pending_preview: dict[str, Any] | None = None,
    pending_stage: str | None = None,
    pending_expires_at: datetime | None = None
) -> int:

    with Session(get_engine()) as db:

        conversation = lock_conversation(
            db,
            user_id,
            lease.conversation_id
        )

        if conversation.active_turn_id != lease.turn_id:

            raise ConversationError(
                "The conversation request is no longer active."
            )

        last_sequence = db.scalar(
            select(
                func.max(
                    ConversationMessage.sequence
                )
            )
            .where(
                ConversationMessage.conversation_id
                == conversation.id
            )
        ) or 0

        db.add(
            ConversationMessage(
                conversation_id=conversation.id,
                sequence=last_sequence + 1,
                role="user",
                payload={
                    "content": user_message
                },
                visible=True
            )
        )

        db.add(
            ConversationMessage(
                conversation_id=conversation.id,
                sequence=last_sequence + 2,
                role="assistant",
                payload={
                    "content": assistant_reply,
                    "status": status,
                    "trace": trace,
                    "usage": usage
                },
                visible=True
            )
        )

        conversation.pending_confirmation_ciphertext = (
            pending_ciphertext
        )

        conversation.pending_preview = pending_preview

        conversation.pending_stage = pending_stage

        conversation.pending_expires_at = pending_expires_at

        conversation.version += 1

        conversation.active_turn_id = None

        conversation.active_turn_expires_at = None

        new_version = conversation.version

        db.commit()

        return new_version


def abort_turn(
    user_id: UUID,
    lease: TurnLease
) -> None:

    with Session(get_engine()) as db:

        conversation = db.scalar(
            select(Conversation)
            .where(
                Conversation.id == lease.conversation_id,
                Conversation.user_id == user_id
            )
            .with_for_update()
        )

        if (
            conversation is not None
            and conversation.active_turn_id == lease.turn_id
        ):

            conversation.active_turn_id = None

            conversation.active_turn_expires_at = None

            db.commit()