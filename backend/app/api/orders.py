from uuid import UUID

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query,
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
    OrderTrackingResponse,
    OrderHistoryResponse,
    CancelOrderRequest,
)

from backend.app.services.checkout import (
    preview_order,
    place_order,
)

from backend.app.services.orders import (
    track_order,
    list_orders,
    cancel_order,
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


@router.get(
    "/orders",
    response_model=OrderHistoryResponse,
)
def list_orders_endpoint(
    limit: int = Query(
        default=20,
        ge=1,
        le=100,
    ),
    offset: int = Query(
        default=0,
        ge=0,
    ),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):

    try:

        return list_orders(
            db=db,
            user=user,
            limit=limit,
            offset=offset,
        )

    except CartError as exc:

        handle_checkout_error(exc)


@router.get(
    "/orders/{order_id}",
    response_model=OrderTrackingResponse,
)
def track_order_endpoint(
    order_id: UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):

    try:

        return track_order(
            db,
            user,
            order_id,
        )

    except CartError as exc:

        handle_checkout_error(exc)


@router.post(
    "/orders/{order_id}/cancel",
    response_model=OrderTrackingResponse,
)
def cancel_order_endpoint(
    order_id: UUID,
    request: CancelOrderRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):

    try:

        return cancel_order(
            db,
            user,
            order_id,
            request,
        )

    except CartError as exc:

        handle_checkout_error(exc)