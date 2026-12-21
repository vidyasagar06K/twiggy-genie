from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
)

from sqlalchemy.orm import Session

from backend.app.auth.dependencies import get_current_user
from backend.app.database import get_db
from backend.app.models import User

from backend.app.schemas.order import (
    PreviewOrderRequest,
    PreviewOrderResponse,
    PlaceOrderRequest,
    PlaceOrderResponse,
)

from backend.app.services.checkout import (
    preview_order,
    place_order,
)

from backend.app.services.cart import CartError


router = APIRouter(
    prefix="/api",
    tags=["Orders"],
)


def handle_checkout_error(
    error: CartError,
) -> None:

    raise HTTPException(
        status_code=error.status_code,
        detail={
            "code": error.code,
            "message": error.message,
            "violations": [
                violation.model_dump()
                for violation in error.violations
            ],
        },
    ) from None


@router.post(
    "/cart/preview",
    response_model=PreviewOrderResponse,
)
def preview_order_endpoint(
    request: PreviewOrderRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):

    try:

        return preview_order(
            db,
            user,
            request,
        )

    except CartError as exc:

        handle_checkout_error(exc)


@router.post(
    "/orders",
    response_model=PlaceOrderResponse,
)
def place_order_endpoint(
    request: PlaceOrderRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):

    try:

        return place_order(
            db,
            user,
            request,
        )

    except CartError as exc:

        handle_checkout_error(exc)