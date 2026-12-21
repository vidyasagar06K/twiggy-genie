from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import jwt
from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError

from backend.app.config import get_settings


ALGORITHM = "HS256"

ISSUER = "twiggy-genie"
AUDIENCE = "twiggy-api-mcp"


password_hasher = PasswordHasher(
    time_cost=3,
    memory_cost=65536,
    parallelism=2,
    type=Type.ID
)

DUMMY_HASH = password_hasher.hash(uuid4().hex)


class AuthenticationError(Exception):
    pass


def hash_password(password: str) -> str:

    return password_hasher.hash(password)


def verify_password(
    password: str,
    password_hash: str | None
) -> bool:

    try:

        valid = password_hasher.verify(
            password_hash or DUMMY_HASH,
            password
        )

        return bool(valid and password_hash)

    except (VerificationError, InvalidHashError):
        return False


def get_signing_key() -> str:

    secret = get_settings().jwt_secret.get_secret_value()

    if len(secret) < 32:
        raise RuntimeError("JWT signing secret is too short")

    return secret


def create_access_token(
    user_id: UUID,
    is_eval: bool = False
) -> str:

    settings = get_settings()

    minutes = (
        settings.jwt_eval_token_minutes
        if is_eval
        else settings.jwt_access_token_minutes
    )

    now = datetime.now(timezone.utc)

    payload = {
        "sub": str(user_id),
        "iss": ISSUER,
        "aud": AUDIENCE,
        "iat": now,
        "exp": now + timedelta(minutes=minutes),
        "jti": str(uuid4())
    }

    return jwt.encode(
        payload,
        get_signing_key(),
        algorithm=ALGORITHM
    )


def decode_access_token(token: str) -> UUID:

    try:

        payload = jwt.decode(
            token,
            get_signing_key(),
            algorithms=[ALGORITHM],
            issuer=ISSUER,
            audience=AUDIENCE,
            options={
                "require": [
                    "sub",
                    "iss",
                    "aud",
                    "exp",
                    "iat",
                    "jti"
                ]
            }
        )

        return UUID(payload["sub"])

    except (jwt.InvalidTokenError, ValueError, TypeError):
        raise AuthenticationError(
            "Invalid or expired token"
        ) from None