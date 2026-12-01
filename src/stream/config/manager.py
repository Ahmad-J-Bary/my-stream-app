"""Configuration manager — TOML-based config loading, validation, and dot-notation access."""

from __future__ import annotations

import logging
import threading
import tomllib
from pathlib import Path
from typing import Any

import tomli_w
from pydantic import ValidationError

from stream.models import AppConfig

logger = logging.getLogger(__name__)

_DEFAULT_CONFIG_SUBPATH = Path("config") / "config.toml"


class ConfigManager:
    """Manages loading, saving, and accessing TOML-based application configuration.

    Configuration is loaded from a TOML file and validated against the
    ``AppConfig`` Pydantic model.  Values can be read and written using
    dot-notation keys (e.g. ``"obs.host"``).

    Thread-safety: reads are protected by a reentrant lock so that
    concurrent callers always see a consistent snapshot.

    Args:
        data_dir: Root data directory for the application.
        config_path: Optional explicit path to the TOML file.  When *None*
            the default ``{data_dir}/config/config.toml`` is used.
    """

    def __init__(self, data_dir: str | Path, config_path: str | Path | None = None) -> None:
        self._data_dir = Path(data_dir)
        self._config_path = (
            Path(config_path) if config_path else self._data_dir / _DEFAULT_CONFIG_SUBPATH
        )
        self._lock = threading.RLock()
        self._config: AppConfig = AppConfig()

    # ── Public API ────────────────────────────────────────────────────────

    def load(self) -> AppConfig:
        """Load configuration from the TOML file.

        If the file does not exist a default configuration is created and
        persisted first.

        Returns:
            The validated ``AppConfig`` instance.
        """
        with self._lock:
            if not self._config_path.exists():
                logger.info("Config file not found at %s — creating defaults.", self._config_path)
                self._config = AppConfig()
                self.ensure_directories()
                self.save()
                return self._config

            logger.debug("Loading config from %s", self._config_path)
            raw = self._config_path.read_bytes()
            data = tomllib.loads(raw.decode("utf-8"))
            self._config = AppConfig.model_validate(data)
            logger.info("Configuration loaded successfully from %s", self._config_path)
            return self._config

    def save(self) -> None:
        """Persist the current configuration to the TOML file."""
        with self._lock:
            self.ensure_directories()
            data = self._config.model_dump(mode="json")
            payload = tomli_w.dumps(data)
            self._config_path.write_text(payload, encoding="utf-8")
            logger.debug("Configuration saved to %s", self._config_path)

    def get(self, key: str) -> Any:
        """Retrieve a configuration value via dot-notation key.

        Args:
            key: Dot-separated path, e.g. ``"obs.host"`` or
                ``"broadcast.default_delay"``.

        Returns:
            The resolved value.

        Raises:
            KeyError: If *key* does not resolve to a valid field.
        """
        with self._lock:
            return self._resolve_key(self._config, key)

    def set(self, key: str, value: Any) -> None:
        """Set a configuration value via dot-notation key and persist.

        The value is validated by rebuilding the ``AppConfig`` model after
        mutation.

        Args:
            key: Dot-separated path.
            value: New value to assign.

        Raises:
            KeyError: If the key path is invalid.
            ValidationError: If the resulting model is invalid.
        """
        with self._lock:
            parts = key.split(".")
            if not parts or key == "":
                raise KeyError("Empty key")

            # Mutate a serialized copy so live Pydantic models never hold unvalidated types.
            data: dict[str, Any] = self._config.model_dump()
            cursor: Any = data
            for part in parts[:-1]:
                if not isinstance(cursor, dict) or part not in cursor:
                    raise KeyError(f"Invalid config key segment: {part!r} in {key!r}")
                cursor = cursor[part]

            final = parts[-1]
            if not isinstance(cursor, dict) or final not in cursor:
                raise KeyError(f"Invalid config key segment: {final!r} in {key!r}")

            cursor[final] = value

            # Re-validate the whole tree atomically.
            self._config = AppConfig.model_validate(data)
            self.save()
            logger.debug("Config key %s set to %r", key, value)

    def get_config(self) -> AppConfig:
        """Return the current validated ``AppConfig`` snapshot."""
        with self._lock:
            return self._config.model_copy(deep=True)

    def get_config_path(self) -> Path:
        """Return the resolved path to the TOML configuration file."""
        return self._config_path

    def ensure_directories(self) -> None:
        """Create all directories required by the application."""
        dirs = [
            self._data_dir,
            self._config_path.parent,
            self._config_path.parent / "profiles",
            self._config_path.parent / "targets",
            self._config_path.parent / "policies",
            self._data_dir / "sessions",
            self._data_dir / "recordings",
            self._data_dir / "moderation" / "events",
            self._data_dir / "logs",
            self._data_dir / "runtime",
            self._data_dir / "database",
        ]
        for d in dirs:
            d.mkdir(parents=True, exist_ok=True)

    def validate(self) -> list[str]:
        """Validate the current configuration and return any error messages.

        Returns:
            A list of human-readable error strings.  Empty when valid.
        """
        errors: list[str] = []
        try:
            AppConfig.model_validate(self._config.model_dump())
        except ValidationError as exc:
            for err in exc.errors():
                loc = " -> ".join(str(part) for part in err["loc"])
                errors.append(f"{loc}: {err['msg']}")
        return errors

    # ── Internal helpers ──────────────────────────────────────────────────

    @staticmethod
    def _resolve_key(obj: Any, key: str) -> Any:
        """Walk *obj* following dot-separated *key* segments."""
        parts = key.split(".")
        current = obj
        for part in parts:
            if hasattr(current, part):
                current = getattr(current, part)
            elif isinstance(current, dict):
                try:
                    current = current[part]
                except KeyError:
                    raise KeyError(f"Invalid config key segment: {part!r} in {key!r}") from None
            else:
                raise KeyError(f"Invalid config key segment: {part!r} in {key!r}")
        return current
