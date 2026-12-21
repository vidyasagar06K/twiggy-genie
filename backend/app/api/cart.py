from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from backend.app.auth.dependencies import get_current_user
from backend.app.database import get_db
from backend.app.models import User

from backend.app.schemas.cart import (
    CartMutation,
    CartResponse
)

from backend.app.services.cart import (
    view_cart,
    mutate_cart,
    CartError
)


router = APIRouter(
    prefix="/api/cart",
    tags=["Cart"]
)


def handle_cart_error(error: CartError):

    raise HTTPException(
        status_code=error.status_code,
        detail={
            "code": error.code,
            "message": error.message,
            "violations": [
                item.model_dump()
                for item in error.violations
            ]
        }
    ) from None


@router.get("", response_model=CartResponse)
def view_cart_endpoint(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):

    try:

        return view_cart(db, user)

    except CartError as error:

        handle_cart_error(error)


@router.post("/items", response_model=CartResponse)
def modify_cart_endpoint(
    request: CartMutation,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):

    try:

        return mutate_cart(db, user, request)

    except CartError as error:

        handle_cart_error(error)