from typing import Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    SecretStr,
    field_validator,
    model_validator
)

from backend.app.guardrails.preferences import normalize_allergens


Diet = Literal["veg", "jain", "eggetarian", "nonveg"]

City = Literal[
    "Bengaluru",
    "Mumbai",
    "Delhi",
    "Hyderabad",
    "Chennai",
    "Pune"
]


class Preferences(BaseModel):

    model_config = ConfigDict(extra="forbid")

    diet: Diet
    city: City

    allergens: list[str] = Field(
        default_factory=list,
        max_length=20
    )

    budget: int = Field(
        default=500,
        ge=0,
        le=1_000_000,
        strict=True
    )

    @field_validator("allergens")
    @classmethod
    def validate_allergens(cls, values):
        return normalize_allergens(values)


class ProfileDetails(Preferences):

    address: str = Field(min_length=5, max_length=500)

    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)

    @model_validator(mode="after")
    def validate_coordinates(self):

        if (self.lat is None) != (self.lng is None):
            raise ValueError(
                "Latitude and longitude must be provided together"
            )

        return self

    @field_validator("address")
    @classmethod
    def validate_address(cls, value):

        value = value.strip()

        if len(value) < 5:
            raise ValueError("Address is too short")

        return value


class SignupRequest(ProfileDetails):

    email: EmailStr
    password: SecretStr = Field(min_length=12, max_length=128)


class LoginRequest(BaseModel):

    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    password: SecretStr = Field(min_length=1, max_length=128)


class EvalTokenRequest(Preferences):
    pass


class ProfilePatch(BaseModel):

    model_config = ConfigDict(extra="forbid")

    diet: Diet | None = None
    city: City | None = None
    allergens: list[str] | None = None
    budget: int | None = Field(default=None, ge=0, le=1_000_000)
    address: str | None = Field(default=None, max_length=500)
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)
    expected_version: int | None = Field(default=None, ge=1)


class ProfileResponse(BaseModel):

    model_config = ConfigDict(from_attributes=True)

    user_id: UUID = Field(validation_alias="id")
    email: str
    diet: Diet
    allergens: list[str]
    budget: int
    city: City
    address: str
    lat: float
    lng: float
    location_source: str
    profile_version: int


class AuthResponse(BaseModel):

    token: str
    token_type: str = "bearer"
    user: ProfileResponse


class EvalTokenResponse(BaseModel):

    token: str