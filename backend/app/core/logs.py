"""JSON logs that never contain personal data.

Rules: log IDs, names of things and numbers. Never log request bodies, addresses, headers, or
exception messages, because any of them can hold what a student typed.
"""

import logging
import sys
import traceback
from types import TracebackType
from typing import cast

import structlog
from structlog.typing import EventDict, WrappedLogger

ExcInfo = tuple[type[BaseException], BaseException, TracebackType | None]


def configure_logs() -> None:
    """Send every log line, including those from libraries, to stdout as JSON."""
    structlog.configure(
        processors=[
            structlog.stdlib.filter_by_level,
            *_shared_processors(),
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
    )
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(
        structlog.stdlib.ProcessorFormatter(
            foreign_pre_chain=_shared_processors(),
            processors=[
                structlog.stdlib.ProcessorFormatter.remove_processors_meta,
                _describe_exception_safely,
                structlog.processors.JSONRenderer(),
            ],
        )
    )
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(logging.INFO)

    # If writing a log line fails, Python prints the original error in full. Don't.
    logging.raiseExceptions = False

    # Libraries that install their own plain-text handlers: use ours instead.
    for name in ("uvicorn", "uvicorn.error", "arq"):
        library = logging.getLogger(name)
        library.handlers = []
        library.propagate = True
    # These print full addresses at INFO. RequestMiddleware logs our own requests safely.
    logging.getLogger("uvicorn.access").disabled = True
    logging.getLogger("httpx").setLevel(logging.WARNING)
    # arq prints job arguments and results at INFO, and the full error message when a job fails.
    # app.jobs.runner logs both safely. Keep arq's warnings, such as "function not found".
    arq_worker = logging.getLogger("arq.worker")
    arq_worker.setLevel(logging.WARNING)
    arq_worker.addFilter(_hide_arq_failures)


def _hide_arq_failures(record: logging.LogRecord) -> bool:
    return "failed, %s: %s" not in str(record.msg)


def _shared_processors() -> list[structlog.typing.Processor]:
    return [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_log_level,
        structlog.stdlib.add_logger_name,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
    ]


def _describe_exception_safely(_: WrappedLogger, __: str, event: EventDict) -> EventDict:
    """Replace a traceback with the error's type and where it happened, without its message."""
    exc_info = event.pop("exc_info", None)
    if exc_info is True:
        exc_info = sys.exc_info()
    if isinstance(exc_info, BaseException):
        exc_info = (type(exc_info), exc_info, exc_info.__traceback__)
    if exc_info and exc_info[0] is not None:
        kind, _error, trace = cast(ExcInfo, exc_info)
        event["exception"] = {
            "type": kind.__name__,
            "stack": [
                f"{frame.filename}:{frame.lineno} in {frame.name}"
                for frame in traceback.extract_tb(trace)
            ],
        }
    return event
