from __future__ import annotations

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.app.database import Base


class Restaurant(Base):

    __tablename__ = "restaurants"

    id: Mapped[str] = mapped_column(String(4), primary_key=True)

    name: Mapped[str] = mapped_column(Text, nullable=False)
    city: Mapped[str] = mapped_column(String(50), nullable=False)
    cuisine: Mapped[str] = mapped_column(String(50), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)

    lat: Mapped[float] = mapped_column(Float, nullable=False)
    lng: Mapped[float] = mapped_column(Float, nullable=False)
    rating: Mapped[float] = mapped_column(Float, nullable=False)

    open_hours: Mapped[str] = mapped_column(String(30), nullable=False)
    is_open: Mapped[bool] = mapped_column(Boolean, nullable=False)
    price_band: Mapped[int] = mapped_column(Integer, nullable=False)

    dishes: Mapped[list[Dish]] = relationship(
        back_populates="restaurant"
    )

    __table_args__ = (
        CheckConstraint(
            "rating BETWEEN 0 AND 5",
            name="ck_restaurant_rating"
        ),
        CheckConstraint(
            "price_band BETWEEN 1 AND 4",
            name="ck_restaurant_price_band"
        ),
        CheckConstraint(
            "lat BETWEEN -90 AND 90",
            name="ck_restaurant_latitude"
        ),
        CheckConstraint(
            "lng BETWEEN -180 AND 180",
            name="ck_restaurant_longitude"
        ),
        Index(
            "ix_restaurants_city_cuisine_open",
            "city",
            "cuisine",
            "is_open"
        ),
    )


class Dish(Base):

    __tablename__ = "dishes"

    id: Mapped[str] = mapped_column(String(5), primary_key=True)

    restaurant_id: Mapped[str] = mapped_column(
        ForeignKey("restaurants.id", ondelete="RESTRICT"),
        nullable=False,
        index=True
    )

    name: Mapped[str] = mapped_column(Text, nullable=False)
    veg_type: Mapped[str] = mapped_column(String(10), nullable=False)
    jain_friendly: Mapped[bool] = mapped_column(Boolean, nullable=False)
    spice_level: Mapped[int] = mapped_column(Integer, nullable=False)

    allergens: Mapped[list[str]] = mapped_column(
        ARRAY(String(30)),
        nullable=False
    )

    price: Mapped[int] = mapped_column(Integer, nullable=False)
    prep_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    rating: Mapped[float] = mapped_column(Float, nullable=False)

    restaurant: Mapped[Restaurant] = relationship(
        back_populates="dishes"
    )

    __table_args__ = (
        CheckConstraint(
            "veg_type IN ('veg', 'egg', 'nonveg')",
            name="ck_dish_veg_type"
        ),
        CheckConstraint(
            "NOT jain_friendly OR veg_type = 'veg'",
            name="ck_dish_jain_compatibility"
        ),
        CheckConstraint(
            "spice_level BETWEEN 0 AND 5",
            name="ck_dish_spice_level"
        ),
        CheckConstraint(
            "price > 0",
            name="ck_dish_price"
        ),
        CheckConstraint(
            "prep_minutes > 0",
            name="ck_dish_prep_minutes"
        ),
        CheckConstraint(
            "rating BETWEEN 0 AND 5",
            name="ck_dish_rating"
        ),
        Index(
            "ix_dishes_veg_type_price",
            "veg_type",
            "price"
        ),
    )