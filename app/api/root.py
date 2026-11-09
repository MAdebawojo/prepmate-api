from app.core.logging import setup_logging

setup_logging()

import logging

from fastapi import APIRouter, Depends
from sqlalchemy import text

from app.db.session import get_session

logger = logging.getLogger(__name__)

router = APIRouter(tags=["root"])

@router.get("/")
async def root():
    logger.info("Root endpoint accessed")
    return {"message": "Prepmate API is running"}

@router.get("/items/{item_id}")
def read_item(item_id: int, q: str | None = None):
    return {"item_id": item_id, "q": q}

@router.get("/health")
async def health(session=Depends(get_session)):
    try:
        await session.execute(text("SELECT 1"))

        logger.info("Database health check successful")

        return {"status": "ok", "database": "connected"}

    except Exception:
        logger.exception("Database health check failed")
        raise