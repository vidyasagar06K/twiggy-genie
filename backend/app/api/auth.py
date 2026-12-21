from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.auth.dependencies import get_current_user

from backend.app.auth.security import (
    create_access_token,
    hash_password,
    verify_password
)

from backend.app.database import get_db
from backend.app.guardrails.preferences import CITY_COORDINATES
from backend.app.models import User

from backend.app.schemas.auth import (
    SignupRequest,
    LoginRequest,
    EvalTokenRequest,
    EvalTokenResponse,
    ProfileDetails,
    ProfilePatch,
    ProfileResponse,
    AuthResponse
)


router = APIRouter(prefix="/api", tags=["Authentication"])


def profile_values(profile: ProfileDetails) -> dict:

    if profile.lat is not None and profile.lng is not None:

        lat, lng = profile.lat, profile.lng
        source = "provided"

    else:

        lat, lng = CITY_COORDINATES[profile.city]
        source = "city_default"

    return {
        "diet": profile.diet,
        "allergens": profile.allergens,
        "budget": profile.budget,
        "city": profile.city,
        "address": profile.address,
        "lat": lat,
        "lng": lng,
        "location_source": source
    }


def auth_response(user: User) -> AuthResponse:

    return AuthResponse(
        token=create_access_token(
            user.id,
            is_eval=user.is_eval
        ),
        user=ProfileResponse.model_validate(user)
    )


@router.post(
    "/auth/signup",
    response_model=AuthResponse,
    status_code=201
)
def signup(
    request: SignupRequest,
    db: Session = Depends(get_db)
):

    user = User(
        email=str(request.email).lower(),
        password_hash=hash_password(
            request.password.get_secret_value()
        ),
        is_eval=False,
        **profile_values(request)
    )

    db.add(user)

    try:

        db.commit()

    except IntegrityError as exc:

        db.rollback()

        if getattr(exc.orig, "sqlstate", None) == "23505":
            raise HTTPException(
                status_code=409,
                detail="Email is already registered"
            ) from None

        raise

    db.refresh(user)

    return auth_response(user)


@router.post("/auth/login", response_model=AuthResponse)
def login(
    request: LoginRequest,
    db: Session = Depends(get_db)
):

    user = db.scalar(
        select(User).where(
            User.email == str(request.email).lower()
        )
    )

    password_valid = verify_password(
        request.password.get_secret_value(),
        user.password_hash if user is not None else None
    )

    if user is None or user.is_eval or not password_valid:

        raise HTTPException(
            status_code=401,
            detail="Invalid email or password"
        )

    return auth_response(user)


@router.get("/profile", response_model=ProfileResponse)
def get_profile(
    user: User = Depends(get_current_user)
):

    return ProfileResponse.model_validate(user)


@router.patch("/profile", response_model=ProfileResponse)
def update_profile(
    request: ProfilePatch,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):

    user = db.scalar(
        select(User)
        .where(User.id == current_user.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )

    if user is None:
        raise HTTPException(status_code=404, detail="User not found")

    if (
        request.expected_version is not None
        and request.expected_version != user.profile_version
    ):
        raise HTTPException(
            status_code=409,
            detail="Profile has changed"
        )

    changes = request.model_dump(
        exclude_unset=True,
        exclude={"expected_version"}
    )

    if not changes:
        return ProfileResponse.model_validate(user)

    base = {
        "diet": user.diet,
        "allergens": user.allergens,
        "budget": user.budget,
        "city": user.city,
        "address": user.address,
        "lat": (
            user.lat
            if user.location_source == "provided"
            else None
        ),
        "lng": (
            user.lng
            if user.location_source == "provided"
            else None
        )
    }

    if "city" in changes or "address" in changes:

        base["lat"] = None
        base["lng"] = None

    if ("lat" in changes) != ("lng" in changes):
        raise HTTPException(
            status_code=422,
            detail="Latitude and longitude must be updated together"
        )

    base.update(changes)

    try:

        profile = ProfileDetails.model_validate(base)

    except ValidationError:

        raise HTTPException(
            status_code=422,
            detail="Invalid profile details"
        ) from None

    for key, value in profile_values(profile).items():
        setattr(user, key, value)

    user.profile_version += 1

    db.commit()
    db.refresh(user)

    return ProfileResponse.model_validate(user)


@router.post(
    "/eval/token",
    response_model=EvalTokenResponse
)
def create_eval_token(
    request: EvalTokenRequest,
    db: Session = Depends(get_db)
):

    profile = ProfileDetails(
        **request.model_dump(),
        address=f"Evaluation address, {request.city}"
    )

    user = User(
        email=f"eval-{uuid4().hex}@example.invalid",
        password_hash=None,
        is_eval=True,
        **profile_values(profile)
    )

    db.add(user)
    db.commit()
    db.refresh(user)

    return EvalTokenResponse(
        token=create_access_token(
            user.id,
            is_eval=True
        )
    )