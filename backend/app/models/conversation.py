import uuid

from datetime import datetime
from typing import Any

from sqlalchemy import (
    String,
    Text,
    Integer,
    Boolean,
    DateTime,
    ForeignKey,
    CheckConstraint,
    UniqueConstraint,
    Uuid,
    func,
)

from sqlalchemy.dialects.postgresql import JSONB

from sqlalchemy.orm import (
    Mapped,
    mapped_column,
)

from backend.app.database import Base


class Conversation(Base):

    __tablename__ = "conversations"

    __table_args__ = (
        CheckConstraint(
            """
            (active_turn_id IS NULL)
            =
            (active_turn_expires_at IS NULL)
            """,
            name="ck_conversation_active_turn",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "users.id",
            ondelete="CASCADE",
        ),
        nullable=False,
        index=True,
    )

    title: Mapped[str] = mapped_column(
        String(150),
        default="New conversation",
        nullable=False,
    )

    version: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
    )

    # Encrypted checkout confirmation.
    # Never expose this field to the LLM or frontend.
    pending_confirmation_ciphertext: Mapped[
        str | None
    ] = mapped_column(
        Text,
        nullable=True,
    )

    pending_preview: Mapped[
        dict[str, Any] | None
    ] = mapped_column(
        JSONB(none_as_null=True),
        nullable=True,
    )

    pending_stage: Mapped[str | None] = mapped_column(
        String(25),
        nullable=True,
    )

    pending_expires_at: Mapped[
        datetime | None
    ] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    # Used to prevent simultaneous processing
    # of multiple turns in the same conversation.
    active_turn_id: Mapped[
        uuid.UUID | None
    ] = mapped_column(
        Uuid(as_uuid=True),
        nullable=True,
    )

    active_turn_expires_at: Mapped[
        datetime | None
    ] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


class ConversationMessage(Base):

    __tablename__ = "conversation_messages"

    __table_args__ = (
        UniqueConstraint(
            "conversation_id",
            "sequence",
            name="uq_conversation_message_sequence",
        ),
        CheckConstraint(
            "role IN ('user', 'assistant', 'tool')",
            name="ck_conversation_message_role",
        ),
        CheckConstraint(
            "sequence > 0",
            name="ck_conversation_message_sequence",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    conversation_id: Mapped[
        uuid.UUID
    ] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "conversations.id",
            ondelete="CASCADE",
        ),
        nullable=False,
    )

    sequence: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    role: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
    )

    payload: Mapped[
        dict[str, Any]
    ] = mapped_column(
        JSONB,
        nullable=False,
    )

    visible: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        nullable=False,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )