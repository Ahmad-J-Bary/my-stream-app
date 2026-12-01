"""Structured logging configuration with sensitive data redaction."""

from __future__ import annotations

import contextlib
import json
import logging
import logging.handlers
import re
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from rich.console import Console
from rich.logging import RichHandler

if TYPE_CHECKING:
    from pathlib import Path

_MAX_LOG_BYTES = 10 * 1024 * 1024  # 10 MB
_BACKUP_COUNT = 5

_SENSITIVE_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (
        re.compile(
            r"""((?:password|passwd|pwd|stream_key|streamkey|secret|token|api_key|apikey)"""
            r"""\s*[:=]\s*['"]?)([^\s,'"}]+)""",
            re.IGNORECASE,
        ),
        r"\1***REDACTED***",
    ),
    (
        re.compile(
            r"""(['"](?:password|stream_key|secret|token|key)['"]\s*:\s*['"])([^'"]+)(['"])""",
            re.IGNORECASE,
        ),
        r"\1***REDACTED***\3",
    ),
]


def redact_sensitive(text: str) -> str:
    """Redact passwords, stream keys, secrets, and tokens from *text*."""
    result = text
    for pattern, replacement in _SENSITIVE_PATTERNS:
        result = pattern.sub(replacement, result)
    return result


class SensitiveFilter(logging.Filter):
    """Logging filter that redacts sensitive fields from log records."""

    def filter(self, record: logging.LogRecord) -> bool:
        """Sanitize the formatted message and arguments on *record*."""
        try:
            rendered = record.getMessage()
        except Exception:
            rendered = str(record.msg)

        sanitized = redact_sensitive(rendered)
        if sanitized != rendered:
            record.msg = sanitized
            record.args = None
        elif isinstance(record.msg, str):
            redacted_msg = redact_sensitive(record.msg)
            if redacted_msg != record.msg:
                record.msg = redacted_msg
        return True


class JsonFormatter(logging.Formatter):
    """Formats log records as single-line JSON objects."""

    def format(self, record: logging.LogRecord) -> str:
        """Serialize *record* to a JSON string."""
        message = redact_sensitive(record.getMessage())
        payload: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": message,
        }
        if record.exc_info and record.exc_info[0] is not None:
            payload["exception"] = redact_sensitive(self.formatException(record.exc_info))
        return json.dumps(payload, ensure_ascii=False)


def setup_logging(
    log_level: str = "INFO",
    log_format: str = "json",
    log_dir: Path | None = None,
    console: Console | None = None,
) -> None:
    """Configure application-wide logging.

    Args:
        log_level: Minimum logging level (e.g. ``"INFO"``, ``"DEBUG"``).
        log_format: File log format (``"json"`` or ``"text"``).
        log_dir: Directory for rotating log files. When ``None``, only
            console logging is configured.
        console: Optional Rich ``Console`` instance for terminal output.
    """
    level = getattr(logging, log_level.upper(), logging.INFO)
    root_logger = logging.getLogger()
    root_logger.setLevel(level)

    # Clear previously attached handlers so repeated setup calls stay idempotent.
    for existing in list(root_logger.handlers):
        root_logger.removeHandler(existing)
        with contextlib.suppress(Exception):
            existing.close()

    sensitive_filter = SensitiveFilter()

    rich_handler = RichHandler(
        console=console or Console(stderr=True),
        show_time=True,
        show_path=False,
        rich_tracebacks=True,
        markup=False,
    )
    rich_handler.setLevel(level)
    rich_handler.addFilter(sensitive_filter)
    root_logger.addHandler(rich_handler)

    if log_dir is not None:
        log_dir.mkdir(parents=True, exist_ok=True)
        log_file = log_dir / "stream.log"
        file_handler = logging.handlers.RotatingFileHandler(
            filename=log_file,
            maxBytes=_MAX_LOG_BYTES,
            backupCount=_BACKUP_COUNT,
            encoding="utf-8",
        )
        file_handler.setLevel(level)
        file_handler.addFilter(sensitive_filter)
        if log_format.lower() == "json":
            file_handler.setFormatter(JsonFormatter())
        else:
            file_handler.setFormatter(
                logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")
            )
        root_logger.addHandler(file_handler)

    # Quiet noisy third-party loggers unless root is DEBUG.
    if level > logging.DEBUG:
        logging.getLogger("websockets").setLevel(logging.WARNING)
        logging.getLogger("aiosqlite").setLevel(logging.WARNING)
