from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator
)

from backend.app.schemas.auth import Diet
from backend.app.guardrails.preferences import normalize_allergens


class Constraints(BaseModel):

    model_config = ConfigDict(extra="forbid")

    diet: Diet | None = None

    exclude_allergens: list[str] = Field(
        default_factory=list,
        max_length=20
    )

    max_total: int | None = Field(default=None, ge=0)

    max_eta_minutes: int | None = Field(
        default=None,
        gt=0
    )

    min_spice_level: int | None = Field(
        default=None,
        ge=0,
        le=5
    )

    max_spice_level: int | None = Field(
        default=None,
        ge=0,
        le=5
    )

    @field_validator("exclude_allergens")
    @classmethod
    def validate_allergens(cls, values):

        return normalize_allergens(values)

    @model_validator(mode="after")
    def validate_spice_range(self):

        if (
            self.min_spice_level is not None
            and self.max_spice_level is not None
            and self.min_spice_level > self.max_spice_level
        ):
            raise ValueError("Invalid spice level range")

        return self


class EffectiveConstraints(Constraints):

    diet: Diet
    max_total: int = Field(ge=0)


class SearchRequest(Constraints):

    query: str | None = Field(default=None, max_length=150)

    cuisine: str | None = Field(default=None, max_length=50)

    max_price: int | None = Field(default=None, ge=0)

    min_rating: float | None = Field(
        default=None,
        ge=0,
        le=5
    )

    min_dish_rating: float | None = Field(
        default=None,
        ge=0,
        le=5
    )

    quantity: int = Field(default=1, ge=1, le=99)

    limit: int = Field(default=10, ge=1, le=30)
    offset: int = Field(default=0, ge=0)

    replace_dish_id: str | None = Field(
        default=None,
        pattern=r"^D\d{4}$"
    )


class MenuRequest(Constraints):

    query: str | None = Field(default=None, max_length=150)

    include_incompatible: bool = False

    limit: int = Field(default=25, ge=1, le=100)
    offset: int = Field(default=0, ge=0)

    replace_dish_id: str | None = Field(
        default=None,
        pattern=r"^D\d{4}$"
    )


class ErrorInfo(BaseModel):

    code: str
    message: str


class RestaurantSummary(BaseModel):

    restaurant_id: str
    name: str
    city: str
    cuisine: str
    rating: float
    price_band: int
    is_open: bool
    open_hours: str
    distance_km: float


class DishSummary(BaseModel):

    dish_id: str
    restaurant_id: str
    name: str
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    price: int
    prep_minutes: int
    rating: float
    eta_minutes: int


class RestaurantMatch(BaseModel):

    restaurant: RestaurantSummary
    matching_dishes: list[DishSummary]
    matching_dish_count: int
    requires_cart_clear: bool = False


class SearchResponse(BaseModel):

    results: list[RestaurantMatch]
    total_matches: int
    applied_constraints: EffectiveConstraints
    reserved_cart_total: int = 0


class MenuDish(BaseModel):

    dish: DishSummary
    eligible: bool
    reasons: list[ErrorInfo]


class MenuResponse(BaseModel):

    restaurant: RestaurantSummary
    dishes: list[MenuDish]
    total_matches: int
    requires_cart_clear: bool = False