import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    Integer,
    String,
    Text,
    Uuid,
    func
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.database import Base


class User(Base):

    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        primary_key=True,
        default=uuid.uuid4
    )

    email: Mapped[str] = mapped_column(
        String(254),
        unique=True,
        nullable=False
    )

    password_hash: Mapped[str | None] = mapped_column(
        Text,
        nullable=True
    )

    is_eval: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False
    )

    diet: Mapped[str] = mapped_column(
        String(20),
        nullable=False
    )

    allergens: Mapped[list[str]] = mapped_column(
        ARRAY(String(30)),
        nullable=False,
        default=list
    )

    budget: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=500
    )

    city: Mapped[str] = mapped_column(
        String(50),
        nullable=False
    )

    address: Mapped[str] = mapped_column(
        Text,
        nullable=False
    )

    lat: Mapped[float] = mapped_column(Float, nullable=False)
    lng: Mapped[float] = mapped_column(Float, nullable=False)

    location_source: Mapped[str] = mapped_column(
        String(20),
        nullable=False
    )

    profile_version: Mapped[int] = mapped_column(
        Integer,
        default=1,
        nullable=False
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now()
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now()
    )

    __table_args__ = (
        CheckConstraint(
            "diet IN ('veg', 'jain', 'eggetarian', 'nonveg')",
            name="ck_user_diet"
        ),
        CheckConstraint(
            "budget >= 0",
            name="ck_user_budget"
        ),
        CheckConstraint(
            "lat BETWEEN -90 AND 90",
            name="ck_user_lat"
        ),
        CheckConstraint(
            "lng BETWEEN -180 AND 180",
            name="ck_user_lng"
        ),
        CheckConstraint(
            "profile_version >= 1",
            name="ck_user_profile_version"
        ),
        CheckConstraint(
            "(is_eval AND password_hash IS NULL) OR "
            "(NOT is_eval AND password_hash IS NOT NULL)",
            name="ck_user_auth_type"
        ),
    )