from fastapi import FastAPI, HTTPException
from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from backend.app.database import get_engine


app = FastAPI(
    title="Twiggy Genie API",
    description="AI-powered food ordering platform",
    version="0.1.0"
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