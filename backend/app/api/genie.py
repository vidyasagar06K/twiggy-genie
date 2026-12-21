import logging

from fastapi import (
    APIRouter,
    Depends,
    Header,
    HTTPException
)

from backend.app.auth.dependencies import get_current_user
from backend.app.models import User

from backend.app.genie.chat_service import handle_chat
from backend.app.genie.conversation_store import (
    ConversationError
)

from backend.app.schemas.genie import (
    ChatRequest,
    ChatResponse
)


logger = logging.getLogger(__name__)


router = APIRouter(
    prefix="/api/genie",
    tags=["Genie"]
)


@router.post(
    "/chat",
    response_model=ChatResponse
)
async def chat_endpoint(
    request: ChatRequest,
    user: User = Depends(get_current_user),
    authorization: str | None = Header(default=None)
) -> ChatResponse:

    if not authorization:

        raise HTTPException(
            status_code=401,
            detail="Authentication required."
        )

    scheme, separator, token = authorization.partition(" ")

    if (
        scheme.lower() != "bearer"
        or not separator
        or not token.strip()
    ):

        raise HTTPException(
            status_code=401,
            detail="Invalid authentication credentials."
        )

    try:

        return await handle_chat(
            user_id=user.id,
            token=token.strip(),
            request=request
        )

    except ConversationError as error:

        raise HTTPException(
            status_code=error.status_code,
            detail=str(error)
        ) from None

    except Exception as error:

        logger.warning(
            "Genie request failed: %s",
            type(error).__name__
        )

        raise HTTPException(
            status_code=503,
            detail=(
                "Genie could not complete the request. "
                "Check your cart and order history "
                "before retrying."
            )
        ) from None