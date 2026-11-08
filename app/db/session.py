import logging
import ssl

from sqlalchemy.ext.asyncio import (
    create_async_engine,
    async_sessionmaker,
)

from app.core.config import settings

logger = logging.getLogger(__name__)

connect_args = {}

if settings.database_ca_cert_path:
    logger.info(
        "Configuring database SSL using CA certificate: %s",
        settings.database_ca_cert_path,
    )

    connect_args["ssl"] = ssl.create_default_context(
        cafile=settings.database_ca_cert_path
    )

else:
    logger.warning(
        "No database CA certificate configured."
    )

engine = create_async_engine(
    settings.database_url,
    pool_size=5,
    max_overflow=5,
    pool_pre_ping=True,
    connect_args=connect_args,
)

SessionLocal = async_sessionmaker(
    engine,
    expire_on_commit=False,
)


async def get_session():
    async with SessionLocal() as session:
        yield session
