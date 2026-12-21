from fastapi import FastAPI, HTTPException
from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from backend.app.database import get_engine
from backend.app.api.auth import router as auth_router

from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from backend.app.api.catalogue import router as catalogue_router
from backend.app.api.cart import router as cart_router
from backend.app.api.orders import router as orders_router
from contextlib import asynccontextmanager

from backend.app.api.genie import router as genie_router

from backend.app.mcp_server import (
    mcp,
    mcp_http_app,
)

@asynccontextmanager
async def lifespan(app: FastAPI):

    async with mcp.session_manager.run():

        yield

app = FastAPI(
    title="Twiggy Genie API",
    description="AI-powered food ordering platform",
    version="0.1.0",
    lifespan=lifespan,
)


@app.get("/healthz", tags=["Health"])
def health_check():
    return {
        "status": "healthy",
        "service": "twiggy-genie"
    }


@app.get("/readyz", tags=["Health"])
def readiness_check():
    try:
        with get_engine().connect() as connection:
            connection.execute(text("SELECT 1"))

        return {
            "status": "ready",
            "database": "connected"
        }

    except (SQLAlchemyError, ValidationError):
        raise HTTPException(
            status_code=503,
            detail="Database unavailable"
        )

app.include_router(auth_router)


@app.exception_handler(RequestValidationError)
async def validation_error_handler(request, exc):

    return JSONResponse(
        status_code=422,
        content={
            "detail": [
                {
                    "loc": error["loc"],
                    "msg": error["msg"],
                    "type": error["type"]
                }
                for error in exc.errors()
            ]
        }
    )

app.include_router(catalogue_router)
app.include_router(cart_router)
app.include_router(orders_router)
app.include_router(genie_router)

app.mount("/", mcp_http_app)