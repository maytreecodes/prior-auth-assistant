"""Structured JSON logging. Every line has `case_id`; PHI-like fields are redacted (design §14).

Redaction rules:
- any key (at any depth) whose lower-cased name contains a PHI marker is replaced with "[redacted]"
- exceptions are logged as type + frames only, never the message (it may quote chart text)
- event names must be constants like "case_created", never formatted with patient data
"""

import logging
import sys
import traceback
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

import structlog
from structlog.typing import EventDict, Processor, WrappedLogger

PHI_MARKERS = (
    "name",
    "given",
    "family",
    "birth",
    "dob",
    "address",
    "phone",
    "email",
    "mrn",
    "ssn",
    "note",
    "chart_text",
)
REDACTED = "[redacted]"
_LOGGER_NAME = "prior_auth"
_STRUCTURAL_KEYS = frozenset({"event", "level", "timestamp", "case_id", "logger"})


def _is_phi_key(key: str) -> bool:
    lowered = key.lower()
    return any(marker in lowered for marker in PHI_MARKERS)


def _redact(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: REDACTED if _is_phi_key(str(k)) else _redact(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_redact(v) for v in value]
    return value


def _ensure_case_id(_: WrappedLogger, __: str, event_dict: EventDict) -> EventDict:
    event_dict.setdefault("case_id", None)
    return event_dict


def _redact_phi(_: WrappedLogger, __: str, event_dict: EventDict) -> EventDict:
    for key in list(event_dict):
        if key in _STRUCTURAL_KEYS:
            continue
        event_dict[key] = REDACTED if _is_phi_key(key) else _redact(event_dict[key])
    return event_dict


def _safe_exception(_: WrappedLogger, __: str, event_dict: EventDict) -> EventDict:
    exc_info = event_dict.pop("exc_info", None)
    if not exc_info:
        return event_dict
    exc = sys.exc_info()[1] if exc_info is True else exc_info
    if isinstance(exc, tuple):
        exc = exc[1]
    if isinstance(exc, BaseException):
        frames = traceback.extract_tb(exc.__traceback__)
        event_dict["exception"] = {
            "type": type(exc).__name__,
            "frames": [f"{Path(f.filename).name}:{f.lineno} {f.name}" for f in frames],
        }
    return event_dict


def _processors() -> list[Processor]:
    return [
        structlog.stdlib.filter_by_level,
        structlog.stdlib.add_log_level,
        _ensure_case_id,
        _safe_exception,
        _redact_phi,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        structlog.processors.JSONRenderer(default=str),
    ]


def _configure_structlog() -> None:
    structlog.configure(
        processors=_processors(),
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=False,
    )


class _MessageOnlyFormatter(logging.Formatter):
    """Emit only the rendered JSON line. The stdlib default would append the raw traceback,
    including the exception message, after redaction has already run."""

    def format(self, record: logging.LogRecord) -> str:
        return record.getMessage()


def configure_logging(log_file: Path, *, console: bool = True, level: int = logging.INFO) -> None:
    """Send JSON lines to a rotating file (read by `GET /logs`) and optionally the console."""
    log_file.parent.mkdir(parents=True, exist_ok=True)
    stdlib_logger = logging.getLogger(_LOGGER_NAME)
    for handler in list(stdlib_logger.handlers):
        stdlib_logger.removeHandler(handler)
        handler.close()
    handlers: list[logging.Handler] = [
        RotatingFileHandler(log_file, maxBytes=5_000_000, backupCount=3, encoding="utf-8")
    ]
    if console:
        handlers.append(logging.StreamHandler(sys.stdout))
    for handler in handlers:
        handler.setFormatter(_MessageOnlyFormatter())
        stdlib_logger.addHandler(handler)
    stdlib_logger.setLevel(level)
    stdlib_logger.propagate = False
    _configure_structlog()


def get_logger(**initial: Any) -> structlog.stdlib.BoundLogger:
    logger: structlog.stdlib.BoundLogger = structlog.get_logger(_LOGGER_NAME, **initial)
    return logger


# Redaction applies even to anything logged before configure_logging() runs.
_configure_structlog()


def log_recorded_llm_mode(recordings: Path | None) -> None:
    """Task 33: one WARNING at startup when model calls are answered from a recordings file
    (test-only mode), so a run in that mode is never mistaken for a real one."""
    if recordings is not None:
        get_logger().warning("recorded_llm_mode_on", recordings_file=recordings.name)
