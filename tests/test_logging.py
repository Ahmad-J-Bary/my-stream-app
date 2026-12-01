"""Tests for structured logging and sensitive data filtering."""

from __future__ import annotations

import json
import logging
from typing import TYPE_CHECKING

from stream.logging_config import SensitiveFilter, redact_sensitive, setup_logging

if TYPE_CHECKING:
    from pathlib import Path


def test_redact_sensitive_patterns() -> None:
    """Passwords, stream keys, and tokens are redacted."""
    assert "mysecret123" not in redact_sensitive("connecting with password=mysecret123")
    assert "sk_live_999" not in redact_sensitive("stream_key: sk_live_999 server=rtmp://x")
    assert "***REDACTED***" in redact_sensitive("token=abc123xyz")


def test_sensitive_filter_redacts_args() -> None:
    """SensitiveFilter redacts values interpolated via logging format args."""
    flt = SensitiveFilter()
    record = logging.LogRecord(
        name="stream.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="Using password=%s and stream_key=%s",
        args=("secret_pw_1", "secret_key_2"),
        exc_info=None,
    )
    assert flt.filter(record) is True
    assert "secret_pw_1" not in record.getMessage()
    assert "secret_key_2" not in record.getMessage()


def test_setup_logging_writes_json_file(tmp_path: Path) -> None:
    """setup_logging writes JSON-structured entries with secrets redacted."""
    log_dir = tmp_path / "logs"
    setup_logging(log_level="INFO", log_format="json", log_dir=log_dir)

    test_logger = logging.getLogger("stream.test_json")
    test_logger.info("Connected to target with stream_key=my_secret_key_val")

    # Flush handlers cleanly
    for handler in logging.getLogger().handlers:
        handler.flush()

    log_file = log_dir / "stream.log"
    assert log_file.exists()
    lines = [line for line in log_file.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(lines) >= 1

    payload = json.loads(lines[-1])
    assert payload["level"] == "INFO"
    assert payload["logger"] == "stream.test_json"
    assert "my_secret_key_val" not in payload["message"]
    assert "***REDACTED***" in payload["message"]
