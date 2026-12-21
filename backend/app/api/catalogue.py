from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from backend.app.auth.dependencies import get_current_user
from backend.app.database import get_db
from backend.app.models import User

from backend.app.schemas.catalogue import (
    SearchRequest,
    SearchResponse,
    MenuRequest,
    MenuResponse,
)

from backend.app.services.catalogue import (
    search_restaurants,
    get_menu,
    CatalogueNotFoundError,
)


router = APIRouter(
    prefix="/api/restaurants",
    tags=["Catalogue"],
)


@router.get(
    "",
    response_model=SearchResponse,
)
def search_endpoint(
    filters: Annotated[SearchRequest, Query()],
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):

    try:

        return search_restaurants(
            db,
            user,
            filters,
        )

    except CatalogueNotFoundError as exc:

        raise HTTPException(
            status_code=404,
            detail=str(exc),
        ) from None


@router.get(
    "/{restaurant_id}/menu",
    response_model=MenuResponse,
)
def menu_endpoint(
    restaurant_id: str,
    filters: Annotated[MenuRequest, Query()],
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):

    try:

        return get_menu(
            db,
            user,
            restaurant_id,
            filters,
        )

    except CatalogueNotFoundError as exc:

        raise HTTPException(
            status_code=404,
            detail=str(exc),
        ) from None