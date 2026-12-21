import logging

from uuid import UUID

from fastapi import (
    APIRouter,
    Depends,
    Header,
    HTTPException,
    Query,
    Response
)

from fastapi.responses import StreamingResponse

from backend.app.auth.dependencies import get_current_user
from backend.app.models import User

from backend.app.genie.chat_service import handle_chat

from backend.app.genie.streaming import stream_chat

from backend.app.genie.conversation_store import (
    ConversationError
)

from backend.app.genie.conversation_reader import (
    list_conversations,
    get_conversation
)

from backend.app.schemas.genie import (
    ChatRequest,
    ChatResponse,
    ConversationListResponse,
    ConversationDetailResponse
)

from backend.app.genie.order_stream import (
    OrderStreamError,
    fetch_tracking_snapshot,
    stream_order_updates
)

from backend.app.genie.preference_memory import (
    get_preference_memory
)

from backend.app.schemas.preferences import (
    PreferenceMemoryResponse
)


logger = logging.getLogger(__name__)


router = APIRouter(
    prefix="/api/genie",
    tags=["Genie"]
)


# Existing non-streaming chat endpoint.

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


# Existing conversation list endpoint.

@router.get(
    "/conversations",
    response_model=ConversationListResponse
)
def conversations_endpoint(
    response: Response,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(get_current_user)
) -> ConversationListResponse:

    response.headers["Cache-Control"] = "no-store"

    return list_conversations(
        user_id=user.id,
        limit=limit,
        offset=offset
    )


# Existing conversation detail endpoint.

@router.get(
    "/conversations/{conversation_id}",
    response_model=ConversationDetailResponse
)
def conversation_detail_endpoint(
    conversation_id: UUID,
    response: Response,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(get_current_user)
) -> ConversationDetailResponse:

    response.headers["Cache-Control"] = "no-store"

    try:

        return get_conversation(
            user_id=user.id,
            conversation_id=conversation_id,
            limit=limit,
            offset=offset
        )

    except ConversationError as error:

        raise HTTPException(
            status_code=error.status_code,
            detail=str(error)
        ) from None


# Existing streaming chat endpoint.

@router.post("/chat/stream")
async def chat_stream_endpoint(
    request: ChatRequest,
    user: User = Depends(get_current_user),
    authorization: str | None = Header(default=None)
):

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

    return StreamingResponse(
        stream_chat(
            user_id=user.id,
            token=token.strip(),
            request=request
        ),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-store",
            "X-Accel-Buffering": "no"
        }
    )


# Existing live order tracking endpoint.

@router.get("/orders/{order_id}/stream")
async def order_tracking_stream_endpoint(
    order_id: UUID,
    user: User = Depends(get_current_user),
    authorization: str | None = Header(default=None)
):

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

    token = token.strip()

    # Validate access before opening the stream.

    try:

        initial_snapshot = await fetch_tracking_snapshot(
            token,
            order_id
        )

    except OrderStreamError as error:

        raise HTTPException(
            status_code=error.status_code,
            detail=str(error)
        ) from None

    return StreamingResponse(
        stream_order_updates(
            token=token,
            order_id=order_id,
            initial_snapshot=initial_snapshot
        ),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-store",
            "X-Accel-Buffering": "no"
        }
    )


# New preference memory endpoint.

@router.get(
    "/preferences",
    response_model=PreferenceMemoryResponse
)
def preferences_endpoint(
    response: Response,
    user: User = Depends(get_current_user)
) -> PreferenceMemoryResponse:

    response.headers["Cache-Control"] = "no-store"

    # Retrieve preferences only for the
    # currently authenticated user.

    return get_preference_memory(
        user_id=user.id
    )