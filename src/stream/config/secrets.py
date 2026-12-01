"""Secrets manager — file-based storage for sensitive credentials."""

from __future__ import annotations

import json
import logging
import os
import stat
import threading
from pathlib import Path

logger = logging.getLogger(__name__)

_MASK_VISIBLE_CHARS = 4


class SecretsManager:
    """Store and retrieve secrets (stream keys, OBS password, etc.).

    **Storage back-end (current):** A JSON file at
    ``{data_dir}/config/.secrets`` with restrictive filesystem permissions
    on Linux.  On Windows (development only) the file is stored as plain
    JSON — production deployments run on Linux with ``0o600`` permissions.

    Secret values are **never** logged.

    Args:
        data_dir: Root application data directory.
        secrets_path: Optional explicit path override for the secrets file.
    """

    def __init__(self, data_dir: str | Path, secrets_path: str | Path | None = None) -> None:
        self._data_dir = Path(data_dir)
        self._secrets_path = (
            Path(secrets_path) if secrets_path else self._data_dir / "config" / ".secrets"
        )
        self._lock = threading.RLock()
        self._secrets: dict[str, str] = {}
        self._load()

    # ── Public API ────────────────────────────────────────────────────────

    def get_secret(self, key: str) -> str | None:
        """Return the secret identified by *key*, or ``None`` if absent.

        The returned value is the raw secret — **do not log it**.
        """
        with self._lock:
            value = self._secrets.get(key)
        if value is None:
            logger.debug("Secret %r not found.", key)
        else:
            logger.debug("Secret %r retrieved (masked: %s).", key, self.mask(value))
        return value

    def set_secret(self, key: str, value: str) -> None:
        """Create or update a secret and persist immediately."""
        with self._lock:
            self._secrets[key] = value
            self._save()
        logger.info("Secret %r stored (masked: %s).", key, self.mask(value))

    def delete_secret(self, key: str) -> bool:
        """Delete a secret.  Returns ``True`` if it existed."""
        with self._lock:
            existed = key in self._secrets
            self._secrets.pop(key, None)
            if existed:
                self._save()
        if existed:
            logger.info("Secret %r deleted.", key)
        else:
            logger.debug("Secret %r not found for deletion.", key)
        return existed

    def has_secret(self, key: str) -> bool:
        """Check whether a secret exists without exposing its value."""
        with self._lock:
            return key in self._secrets

    def list_keys(self) -> list[str]:
        """Return all stored secret keys (values are **not** exposed)."""
        with self._lock:
            return list(self._secrets)

    # ── Masking ───────────────────────────────────────────────────────────

    @staticmethod
    def mask(value: str) -> str:
        """Return a masked representation showing only the last 4 characters.

        Examples:
            >>> SecretsManager.mask("my-super-secret-key")
            '***************-key'
            >>> SecretsManager.mask("ab")
            '**'
        """
        if len(value) <= _MASK_VISIBLE_CHARS:
            return "*" * len(value)
        return "*" * (len(value) - _MASK_VISIBLE_CHARS) + value[-_MASK_VISIBLE_CHARS:]

    def __repr__(self) -> str:
        with self._lock:
            keys = list(self._secrets)
        return f"SecretsManager(path={self._secrets_path!r}, keys={keys})"

    # ── Internal helpers ──────────────────────────────────────────────────

    def _load(self) -> None:
        """Load secrets from the JSON file if it exists."""
        if not self._secrets_path.exists():
            logger.debug("Secrets file not found at %s — starting empty.", self._secrets_path)
            return

        try:
            raw = self._secrets_path.read_text(encoding="utf-8")
            data = json.loads(raw)
            if not isinstance(data, dict):
                raise TypeError("Secrets file root must be a JSON object.")
            self._secrets = {str(k): str(v) for k, v in data.items()}
            logger.debug("Loaded %d secret(s) from %s.", len(self._secrets), self._secrets_path)
        except (json.JSONDecodeError, TypeError) as exc:
            logger.error("Failed to parse secrets file %s: %s", self._secrets_path, exc)
            self._secrets = {}

    def _save(self) -> None:
        """Persist secrets to disk with restrictive permissions (Linux)."""
        self._secrets_path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(self._secrets, indent=2)
        self._secrets_path.write_text(payload, encoding="utf-8")
        self._apply_permissions()

    def _apply_permissions(self) -> None:
        """Set file permissions to owner-only (``0o600``) on POSIX systems."""
        if os.name == "nt":
            # Windows development — no POSIX permission support.
            return
        try:
            self._secrets_path.chmod(stat.S_IRUSR | stat.S_IWUSR)
        except OSError as exc:  # pragma: no cover
            logger.warning("Could not restrict secrets file permissions: %s", exc)
