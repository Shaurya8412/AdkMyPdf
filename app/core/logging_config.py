import logging
import uuid
from contextvars import ContextVar



request_id_ctx: ContextVar[str] = ContextVar("request_id", default="-")


def new_request_id() -> str:
    """Make a fresh request id and remember it for this request."""
    request_id = uuid.uuid4().hex[:12]
    request_id_ctx.set(request_id)
    return request_id


def get_request_id() -> str:
    return request_id_ctx.get()


class RequestIdFilter(logging.Filter):
    """Add the current request id to every diary line."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = get_request_id()
        return True


def setup_logging(level: str = "INFO") -> None:
    """Set up the "app" diary. Safe to call more than once."""
    logger = logging.getLogger("app")
    logger.setLevel(level)
    if not any(isinstance(h, logging.StreamHandler) for h in logger.handlers):
        handler = logging.StreamHandler()
        handler.setFormatter(
            logging.Formatter(
                "%(asctime)s %(levelname)s %(name)s [%(request_id)s] %(message)s"
            )
        )
        handler.addFilter(RequestIdFilter())
        logger.addHandler(handler)


def get_logger(name: str) -> logging.Logger:
    """Diary for one part of the app, e.g. get_logger("app.chat")."""
    return logging.getLogger(name)