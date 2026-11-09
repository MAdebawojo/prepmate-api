import logging
import logging.config
from .config import settings

def setup_logging(log_level: str = settings.log_level) -> None:
    logging_config = {
        "version": 1,
        "disable_existing_loggers": False,
        "formatters": {
            "standard": {
                "format": (
                    "%(asctime)s | %(levelname)s | "
                    "%(name)s | %(message)s"
                ),
            },
        },
        # "handlers": {
        #     "console": {
        #         "class": "logging.StreamHandler",
        #         "formatter": "standard",
        #         "level": settings.log_level.upper(),
        #     },
        # },
        # "root": {
        #     "handlers": ["console"],
        #     "level": settings.log_level.upper(),
        # },
        "handlers": {
            "console": {
                "class": "logging.StreamHandler",
                "formatter": "standard",
                "level": log_level.upper(),
                "stream": "ext://sys.stdout",
                },
            },
        "root": {
            "handlers": ["console"],
            "level": log_level.upper(),
        },
        "loggers": {
            "httpx": {"level": "WARNING"},
            "httpcore": {"level": "WARNING"},
            "sqlalchemy.engine": {"level": "WARNING"},
        },
    }

    logging.config.dictConfig(logging_config)

def mask_email(email: str) -> str:
    name, _, domain = email.partition("@")
    return f"{name[:1]}***@{domain}" if domain else "***"