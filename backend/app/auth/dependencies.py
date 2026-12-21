from fastapi import Depends, HTTPException
from fastapi.security import (
    HTTPBearer,
    HTTPAuthorizationCredentials
)
from sqlalchemy.orm import Session

from backend.app.auth.security import (
    AuthenticationError,
    decode_access_token
)
from backend.app.database import get_db
from backend.app.models import User


bearer_scheme = HTTPBearer(auto_error=False)


def authenticate_token(token: str, db: Session) -> User:

    user_id = decode_access_token(token)

    user = db.get(User, user_id)

    if user is None:
        raise AuthenticationError("Invalid user")

    return user


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(
        bearer_scheme
    ),
    db: Session = Depends(get_db)
) -> User:

    try:

        if credentials is None:
            raise AuthenticationError("Missing token")

        return authenticate_token(credentials.credentials, db)

    except AuthenticationError:

        raise HTTPException(
            status_code=401,
            detail="Invalid or expired authentication credentials",
            headers={"WWW-Authenticate": "Bearer"}
        ) from None