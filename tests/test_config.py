"""Tests for ConfigManager and SecretsManager."""

from __future__ import annotations

import os
from typing import TYPE_CHECKING

import pytest
from pydantic import ValidationError

from stream.config.manager import ConfigManager
from stream.config.secrets import SecretsManager
from stream.models import AppConfig

if TYPE_CHECKING:
    from pathlib import Path


class TestConfigManager:
    """Tests for TOML configuration loading, persistence, and validation."""

    def test_load_creates_default_config_when_missing(self, tmp_path: Path) -> None:
        """Loading from an empty directory creates default config.toml and dirs."""
        manager = ConfigManager(tmp_path)
        cfg = manager.load()

        assert isinstance(cfg, AppConfig)
        assert manager.get_config_path().exists()
        assert cfg.obs.host == "127.0.0.1"
        assert cfg.obs.port == 4455
        assert cfg.broadcast.default_delay == 10.0
        assert (tmp_path / "database").is_dir()
        assert (tmp_path / "logs").is_dir()
        assert (tmp_path / "recordings").is_dir()
        assert (tmp_path / "sessions").is_dir()
        assert (tmp_path / "config" / "profiles").is_dir()

    def test_load_existing_toml_file(self, tmp_path: Path) -> None:
        """Loading reads existing values from TOML."""
        cfg_dir = tmp_path / "config"
        cfg_dir.mkdir(parents=True)
        cfg_file = cfg_dir / "config.toml"
        cfg_file.write_text(
            '[obs]\nhost = "10.0.0.5"\nport = 4466\n\n[broadcast]\ndefault_delay = 25.0\n',
            encoding="utf-8",
        )

        manager = ConfigManager(tmp_path)
        cfg = manager.load()

        assert cfg.obs.host == "10.0.0.5"
        assert cfg.obs.port == 4466
        assert cfg.broadcast.default_delay == 25.0

    def test_get_dot_notation(self, tmp_path: Path) -> None:
        """get() navigates nested Pydantic models and dicts via dot-notation."""
        manager = ConfigManager(tmp_path)
        manager.load()

        assert manager.get("obs.host") == "127.0.0.1"
        assert manager.get("obs.port") == 4455
        assert manager.get("capture.profiles.low.resolution") == "854x480"
        assert manager.get("scheduler.max_broadcasts") == 1

    def test_get_invalid_key_raises(self, tmp_path: Path) -> None:
        """get() raises KeyError for nonexistent paths."""
        manager = ConfigManager(tmp_path)
        manager.load()

        with pytest.raises(KeyError):
            manager.get("obs.nonexistent")

        with pytest.raises(KeyError):
            manager.get("capture.profiles.nonexistent.fps")

    def test_set_persists_and_validates(self, tmp_path: Path) -> None:
        """set() updates values, coerces types, and persists to TOML."""
        manager = ConfigManager(tmp_path)
        manager.load()

        manager.set("obs.host", "192.168.1.50")
        manager.set("obs.port", "4488")
        manager.set("broadcast.default_delay", "15")
        manager.set("capture.profiles.low.fps", "20")

        reloaded = ConfigManager(tmp_path)
        reloaded.load()
        assert reloaded.get("obs.host") == "192.168.1.50"
        assert reloaded.get("obs.port") == 4488
        assert reloaded.get("broadcast.default_delay") == 15.0
        assert reloaded.get("capture.profiles.low.fps") == 20

    def test_set_invalid_value_rolls_back(self, tmp_path: Path) -> None:
        """Invalid type assignment rolls back to last valid config."""
        manager = ConfigManager(tmp_path)
        manager.load()

        with pytest.raises(ValidationError):
            manager.set("obs.port", "not_a_number")

        assert manager.get("obs.port") == 4455

    def test_set_invalid_key_raises(self, tmp_path: Path) -> None:
        """set() raises KeyError on unknown config key."""
        manager = ConfigManager(tmp_path)
        manager.load()

        with pytest.raises(KeyError):
            manager.set("unknown.section.key", "val")

    def test_validate_valid_config(self, tmp_path: Path) -> None:
        """validate() returns empty list on valid configuration."""
        manager = ConfigManager(tmp_path)
        manager.load()
        assert manager.validate() == []

    def test_get_config_returns_deep_copy(self, tmp_path: Path) -> None:
        """Mutating returned AppConfig snapshot does not mutate manager state."""
        manager = ConfigManager(tmp_path)
        manager.load()
        snapshot = manager.get_config()
        snapshot.obs.host = "mutated.example"
        assert manager.get("obs.host") == "127.0.0.1"


class TestSecretsManager:
    """Tests for SecretsManager storage, retrieval, deletion, and masking."""

    def test_set_get_has_delete_secret(self, tmp_path: Path) -> None:
        """Full lifecycle of secret CRUD works across instances."""
        secrets = SecretsManager(tmp_path)
        assert not secrets.has_secret("obs_websocket_password")
        assert secrets.get_secret("obs_websocket_password") is None

        secrets.set_secret("obs_websocket_password", "super-secret-pw")
        assert secrets.has_secret("obs_websocket_password")
        assert secrets.get_secret("obs_websocket_password") == "super-secret-pw"

        # Verify persistence via fresh instance
        reloaded = SecretsManager(tmp_path)
        assert reloaded.get_secret("obs_websocket_password") == "super-secret-pw"
        assert reloaded.list_keys() == ["obs_websocket_password"]

        assert reloaded.delete_secret("obs_websocket_password") is True
        assert reloaded.delete_secret("obs_websocket_password") is False
        assert not reloaded.has_secret("obs_websocket_password")

    def test_masking_and_repr_hide_secret_values(self, tmp_path: Path) -> None:
        """Masking preserves only the last 4 characters and repr never exposes values."""
        assert SecretsManager.mask("live_123456_abcd") == "************abcd"
        assert SecretsManager.mask("abcd") == "****"
        assert SecretsManager.mask("xy") == "**"
        assert SecretsManager.mask("") == ""

        secrets = SecretsManager(tmp_path)
        secrets.set_secret("stream_key", "top-secret-token-9999")
        text_repr = repr(secrets)
        assert "top-secret-token-9999" not in text_repr
        assert "stream_key" in text_repr

    @pytest.mark.skipif(os.name == "nt", reason="POSIX permissions not supported on Windows")
    def test_posix_permissions_are_restrictive(self, tmp_path: Path) -> None:
        """Secrets file is 0o600 on POSIX."""
        secrets = SecretsManager(tmp_path)
        secrets.set_secret("k", "value")
        mode = (tmp_path / "config" / ".secrets").stat().st_mode & 0o777
        assert mode == 0o600
