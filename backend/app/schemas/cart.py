from typing import Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    model_validator
)

from backend.app.schemas.catalogue import (
    Constraints,
    EffectiveConstraints,
    DishSummary,
    ErrorInfo
)


class CartMutation(BaseModel):

    model_config = ConfigDict(extra="forbid")

    dish_id: str = Field(pattern=r"^D\d{4}$")

    quantity: int = Field(
        default=1,
        ge=1,
        le=99,
        strict=True
    )

    operation: Literal[
        "add",
        "set_quantity",
        "remove",
        "replace"
    ] = "add"

    replace_dish_id: str | None = Field(
        default=None,
        pattern=r"^D\d{4}$"
    )

    constraints: Constraints | None = None

    expected_cart_version: int | None = Field(
        default=None,
        ge=0
    )

    @model_validator(mode="after")
    def validate_operation(self):

        if self.operation == "replace":
            if self.replace_dish_id is None:
                raise ValueError(
                    "replace_dish_id is required for replacement"
                )

        elif self.replace_dish_id is not None:
            raise ValueError(
                "replace_dish_id is only accepted for replacement"
            )

        return self


class CartItemResponse(BaseModel):

    dish: DishSummary
    quantity: int
    line_total: int


class CartResponse(BaseModel):

    cart_id: UUID
    version: int
    profile_version: int

    restaurant_id: str | None

    items: list[CartItemResponse]

    total: int
    budget: int

    eta_minutes: int | None

    constraints: EffectiveConstraints

    valid: bool
    violations: list[ErrorInfo]