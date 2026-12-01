"""OBS Studio WebSocket v5 controller.

Wraps `simpleobsws` to provide a high-level, asyncio-native interface for
controlling OBS Studio — managing scenes, profiles, scene collections,
sources, streaming, and recording.
"""

from __future__ import annotations

import asyncio
import configparser
import contextlib
import json
import logging
import os
import re
import secrets
import shutil
import string
import sys
from pathlib import Path
from typing import Any

import simpleobsws

from stream.models import OBSConnectionStatus, OBSStats, OBSStreamStatus
from stream.obs.exceptions import (
    OBSAuthenticationError,
    OBSConnectionError,
    OBSError,
    OBSRequestError,
)

logger = logging.getLogger(__name__)

# Patterns used to redact secrets from log messages.
_SECRET_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"(password\s*[:=]\s*)([^\s,}\"']+)", re.IGNORECASE),
    re.compile(r"(key\s*[:=]\s*)([^\s,}\"']+)", re.IGNORECASE),
]


def _mask(value: str) -> str:
    """Return a masked version of a secret string.

    Args:
        value: The secret value to mask.

    Returns:
        A masked string showing only the first and last character if length >= 4,
        otherwise all asterisks.
    """
    if not value:
        return "***"
    if len(value) < 4:
        return "***"
    return f"{value[0]}{'*' * (len(value) - 2)}{value[-1]}"


def _mask_secrets(text: str) -> str:
    """Redact passwords and stream keys from a log string.

    Args:
        text: The string potentially containing secrets.

    Returns:
        The string with secrets replaced by masked versions.
    """
    result = text
    for pattern in _SECRET_PATTERNS:
        result = pattern.sub(lambda m: f"{m.group(1)}{_mask(m.group(2))}", result)
    return result


class OBSController:
    """High-level async controller for OBS Studio via WebSocket v5.

    Provides methods for managing profiles, scene collections, scenes,
    sources/inputs, streaming, recording, and monitoring.  All network
    I/O is async and errors are translated into the ``OBSError`` hierarchy.

    Args:
        host: OBS WebSocket host address.
        port: OBS WebSocket port.
        password: OBS WebSocket authentication password.
        reconnect_interval: Seconds between automatic reconnection attempts.
        max_reconnect_attempts: Maximum consecutive reconnect attempts (0 = unlimited).
    """

    def __init__(
        self,
        host: str = "127.0.0.1",
        port: int = 4455,
        password: str = "",
        reconnect_interval: int = 5,
        max_reconnect_attempts: int = 0,
    ) -> None:
        self._host = host
        self._port = port
        self._password = password
        self._reconnect_interval = reconnect_interval
        self._max_reconnect_attempts = max_reconnect_attempts

        self._ws: simpleobsws.WebSocketClient | None = None
        self._connected = False
        self._reconnect_task: asyncio.Task[None] | None = None
        self._shutting_down = False

        logger.debug(
            "OBSController initialised for ws://%s:%s (password=%s)",
            host,
            port,
            _mask(password),
        )

    # ── Connection ────────────────────────────────────────────────────────

    async def connect(self) -> None:
        """Establish a WebSocket connection to OBS Studio.

        Raises:
            OBSAuthenticationError: If the password is wrong.
            OBSConnectionError: If the connection cannot be established.
        """
        self._shutting_down = False
        url = f"ws://{self._host}:{self._port}"
        logger.info("Connecting to OBS at %s …", url)

        try:
            self._ws = simpleobsws.WebSocketClient(
                url=url,
                password=self._password,
            )
            await self._ws.connect()
            identified = await self._await_identification(timeout=5)
            if not identified:
                close_code = getattr(getattr(self._ws, "ws", None), "close_code", None)
                with contextlib.suppress(Exception):
                    await self._ws.disconnect()
                self._ws = None
                self._connected = False
                if close_code == 4009:
                    raise OBSAuthenticationError(
                        f"OBS authentication failed at {url}. "
                        "Verify the password in OBS Tools -> WebSocket Server Settings."
                    )
                raise OBSConnectionError(
                    f"OBS WebSocket handshake did not complete at {url}"
                )
            self._connected = True
            logger.info("Connected to OBS at %s", url)
        except OBSError:
            raise
        except Exception as exc:
            self._connected = False
            self._ws = None
            msg = str(exc)
            if "authentication" in msg.lower() or "identify" in msg.lower():
                raise OBSAuthenticationError(
                    f"OBS authentication failed at {url}: {_mask_secrets(msg)}"
                ) from exc
            if isinstance(exc, ConnectionRefusedError) or "1225" in msg or "refused" in msg.lower():
                hint = self._build_connection_refused_hint()
                raise OBSConnectionError(
                    f"Failed to connect to OBS at {url}: {_mask_secrets(msg)}. {hint}"
                ) from exc
            raise OBSConnectionError(
                f"Failed to connect to OBS at {url}: {_mask_secrets(msg)}"
            ) from exc

    @staticmethod
    def get_obs_config_dir() -> Path:
        """Return the base OBS Studio configuration directory for the host OS."""
        if os.name == "nt":
            appdata = os.environ.get("APPDATA")
            base = Path(appdata) if appdata else Path.home() / "AppData" / "Roaming"
            return base / "obs-studio"
        if sys.platform == "darwin":
            return Path.home() / "Library" / "Application Support" / "obs-studio"
        return Path.home() / ".config" / "obs-studio"

    @staticmethod
    def get_obs_profiles_dir() -> Path:
        """Return the OBS Studio basic profiles directory."""
        return OBSController.get_obs_config_dir() / "basic" / "profiles"

    @staticmethod
    def _default_obs_websocket_config_path() -> Path:
        """Return standard OBS WebSocket v5 plugin config path for the current OS."""
        return (
            OBSController.get_obs_config_dir()
            / "plugin_config"
            / "obs-websocket"
            / "config.json"
        )

    @staticmethod
    def generate_password(length: int = 16) -> str:
        """Generate a strong random alphanumeric password for OBS WebSocket."""
        alphabet = string.ascii_letters + string.digits
        return "".join(secrets.choice(alphabet) for _ in range(length))

    @staticmethod
    def read_websocket_config(config_path: Path | None = None) -> tuple[Path, dict[str, Any]]:
        """Read the local OBS WebSocket v5 ``config.json`` directly from disk.

        Args:
            config_path: Optional override path to ``config.json``.

        Returns:
            Tuple of ``(config_path, parsed_dict)``. Returns an empty dict if the
            file does not exist or cannot be parsed.
        """
        cfg_path = config_path or OBSController._default_obs_websocket_config_path()
        if not cfg_path.is_file():
            return cfg_path, {}
        try:
            data = json.loads(cfg_path.read_text(encoding="utf-8"))
            return cfg_path, dict(data) if isinstance(data, dict) else {}
        except (OSError, json.JSONDecodeError):
            logger.warning("Could not parse OBS WebSocket config at %s", cfg_path)
            return cfg_path, {}

    @staticmethod
    def enable_websocket_server(
        port: int | None = None,
        password: str | None = None,
        auth_required: bool | None = None,
        auto_generate_password: bool = True,
        config_path: Path | None = None,
    ) -> tuple[Path, dict[str, Any]]:
        """Enable and configure OBS WebSocket v5 server in ``config.json``.

        Preserves existing ``server_port`` and ``server_password`` when omitted, or
        auto-generates a strong password if none exists and authentication is active.

        Args:
            port: Target WebSocket port (defaults to existing port or 4455).
            password: Target password (defaults to existing password, or generated).
            auth_required: Require authentication (defaults to existing or True).
            auto_generate_password: Generate a password if auth is enabled and none exists.
            config_path: Optional custom path to ``config.json``.

        Returns:
            A tuple of ``(path_to_config_json, written_config_dict)``.
        """
        cfg_path, existing = OBSController.read_websocket_config(config_path)
        cfg_path.parent.mkdir(parents=True, exist_ok=True)

        resolved_port = port if port is not None else int(existing.get("server_port") or 4455)
        resolved_auth = (
            bool(auth_required)
            if auth_required is not None
            else bool(existing.get("auth_required", True))
        )

        existing_pw = str(existing.get("server_password") or "")
        if password is not None and password != "":
            resolved_pw = password
        elif existing_pw:
            resolved_pw = existing_pw
        elif resolved_auth and auto_generate_password:
            resolved_pw = OBSController.generate_password()
        else:
            resolved_pw = ""

        config_data: dict[str, Any] = {
            "alerts_enabled": bool(existing.get("alerts_enabled", False)),
            "auth_required": resolved_auth,
            "first_load": False,
            "server_enabled": True,
            "server_password": resolved_pw,
            "server_port": resolved_port,
        }

        cfg_path.write_text(json.dumps(config_data, indent=2), encoding="utf-8")
        logger.info("OBS WebSocket server configured and enabled at %s", cfg_path)
        return cfg_path, config_data

    @staticmethod
    def _sync_profile_ini_name(profile_dir: Path, profile_name: str) -> None:
        """Ensure ``basic.ini`` ``[General] Name`` matches ``profile_name``."""
        ini_path = profile_dir / "basic.ini"
        if not ini_path.is_file():
            ini_path.write_text(f"[General]\nName={profile_name}\n", encoding="utf-8")
            return

        parser = configparser.RawConfigParser()
        parser.optionxform = lambda optionstr: optionstr  # type: ignore[method-assign]  # preserve exact INI key casing
        parser.read(ini_path, encoding="utf-8")
        if not parser.has_section("General"):
            parser.add_section("General")
        parser.set("General", "Name", profile_name)
        with ini_path.open("w", encoding="utf-8") as fh:
            parser.write(fh, space_around_delimiters=False)

    @staticmethod
    def import_profile_directory(
        source_path: Path,
        name: str = "",
        overwrite: bool = False,
        profiles_dir: Path | None = None,
    ) -> Path:
        """Import an existing OBS profile folder into the OBS profiles directory.

        Args:
            source_path: Directory containing OBS profile files (e.g. ``basic.ini``).
            name: Optional custom profile name (defaults to folder name).
            overwrite: If True, replaces any existing profile with the same name.
            profiles_dir: Optional custom OBS profiles base directory.

        Returns:
            Path to the imported profile directory.
        """
        source = Path(source_path).resolve()
        if not source.exists():
            raise FileNotFoundError(f"Source profile directory does not exist: {source}")
        if not source.is_dir():
            raise NotADirectoryError(f"Source path is not a directory: {source}")

        profile_name = name.strip() if name.strip() else source.name
        if not profile_name:
            raise ValueError("Profile name cannot be empty.")

        target_base = profiles_dir or OBSController.get_obs_profiles_dir()
        target_base.mkdir(parents=True, exist_ok=True)
        target_path = target_base / profile_name

        if target_path.exists():
            if not overwrite:
                raise FileExistsError(
                    f"OBS Profile '{profile_name}' already exists at {target_path}. "
                    "Use overwrite=True to replace it."
                )
            # Overwrite file-by-file (robust against locked files from OBS)
            OBSController._copy_tree_with_retry(source, target_path)
        else:
            shutil.copytree(source, target_path)

        OBSController._sync_profile_ini_name(target_path, profile_name)
        logger.info("Imported OBS profile '%s' into %s", profile_name, target_path)
        return target_path

    @staticmethod
    def _copy_tree_with_retry(
        source: Path,
        dest: Path,
        max_retries: int = 5,
        base_delay: float = 0.3,
    ) -> None:
        """Copy files from *source* into *dest*, retrying on ``PermissionError``.

        This handles the common situation where OBS Studio still holds
        a lock on one of the profile files for a short time after a
        profile switch.
        """
        import time  # local import — only needed in this retry path

        dest.mkdir(parents=True, exist_ok=True)
        for src_file in source.iterdir():
            dst_file = dest / src_file.name
            if src_file.is_dir():
                OBSController._copy_tree_with_retry(
                    src_file, dst_file, max_retries=max_retries, base_delay=base_delay
                )
                continue
            for attempt in range(max_retries):
                try:
                    shutil.copy2(src_file, dst_file)
                    break
                except PermissionError:
                    if attempt == max_retries - 1:
                        raise
                    delay = base_delay * (2 ** attempt)
                    logger.debug(
                        "File locked, retrying in %.1fs: %s", delay, dst_file
                    )
                    time.sleep(delay)

    @staticmethod
    def create_profile_offline(
        name: str,
        overwrite: bool = False,
        width: int = 1920,
        height: int = 1080,
        fps: int = 30,
        profiles_dir: Path | None = None,
    ) -> Path:
        """Create a minimal OBS Studio profile directory directly on disk when offline."""
        profile_name = name.strip()
        if not profile_name:
            raise ValueError("Profile name cannot be empty.")

        target_base = profiles_dir or OBSController.get_obs_profiles_dir()
        target_path = target_base / profile_name
        if target_path.exists() and not overwrite:
            raise FileExistsError(
                f"OBS Profile '{profile_name}' already exists at {target_path}."
            )

        target_path.mkdir(parents=True, exist_ok=True)
        ini_content = (
            f"[General]\n"
            f"Name={profile_name}\n\n"
            f"[Video]\n"
            f"BaseCX={width}\n"
            f"BaseCY={height}\n"
            f"OutputCX={width}\n"
            f"OutputCY={height}\n"
            f"FPSType=0\n"
            f"FPSCommon={fps}\n"
            f"FPSInt={fps}\n"
            f"FPSNum={fps}\n"
            f"FPSDen=1\n"
        )
        (target_path / "basic.ini").write_text(ini_content, encoding="utf-8")
        logger.info("Created offline OBS profile '%s' at %s", profile_name, target_path)
        return target_path

    def _build_connection_refused_hint(self, config_path: Path | None = None) -> str:
        """Inspect local OBS WebSocket config (read-only) to produce an actionable hint."""
        base_hint = (
            "Verify OBS Studio is running, WebSocket server is enabled "
            "(Tools -> WebSocket Server Settings -> Enable WebSocket server), "
            f"port {self._port} matches, and use 127.0.0.1 if OBS runs locally."
        )
        if self._host not in {"127.0.0.1", "localhost", "::1"}:
            return base_hint

        cfg_path = config_path or self._default_obs_websocket_config_path()
        if not cfg_path.is_file():
            return base_hint

        try:
            obs_cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return base_hint

        if not isinstance(obs_cfg, dict):
            return base_hint

        findings: list[str] = []
        if obs_cfg.get("server_enabled") is False:
            findings.append(
                "Local OBS config shows WebSocket server is DISABLED (server_enabled=false). "
                "In OBS Studio open Tools -> WebSocket Server Settings, check "
                "'Enable WebSocket server', and click OK."
            )
        obs_port = obs_cfg.get("server_port")
        if isinstance(obs_port, int) and obs_port != self._port:
            findings.append(
                f"Local OBS config uses port {obs_port}, "
                f"while Stream CLI is configured for port {self._port}."
            )

        return " ".join(findings) if findings else base_hint

    async def _await_identification(self, timeout: int = 5) -> bool:
        """Wait for OBS WebSocket Identify handshake, failing fast if socket closes."""
        assert self._ws is not None
        recv_task = getattr(self._ws, "recv_task", None)
        if not isinstance(recv_task, asyncio.Task):
            return bool(await self._ws.wait_until_identified(timeout=timeout))

        identify_task = asyncio.create_task(self._ws.wait_until_identified(timeout=timeout))
        try:
            done, _ = await asyncio.wait(
                {identify_task, recv_task},
                return_when=asyncio.FIRST_COMPLETED,
            )
            if identify_task in done:
                return bool(identify_task.result())
            return bool(getattr(self._ws, "identified", False))
        finally:
            if not identify_task.done():
                identify_task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await identify_task

    async def disconnect(self) -> None:
        """Gracefully close the OBS WebSocket connection."""
        self._shutting_down = True

        if self._reconnect_task and not self._reconnect_task.done():
            self._reconnect_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._reconnect_task
            self._reconnect_task = None

        if self._ws is not None:
            try:
                await self._ws.disconnect()
                logger.info("Disconnected from OBS")
            except Exception:
                logger.debug("Exception during OBS disconnect (ignored)", exc_info=True)
            finally:
                self._connected = False
                self._ws = None

    async def test_connection(self) -> OBSConnectionStatus:
        """Test the connection and return OBS version info.

        Returns:
            An ``OBSConnectionStatus`` populated with version details when
            connected, or a default (``connected=False``) instance on failure.
        """
        try:
            data = await self.get_version()
            return OBSConnectionStatus(
                connected=True,
                obs_version=data.get("obsVersion", ""),
                websocket_version=data.get("obsWebSocketVersion", ""),
                platform=data.get("platform", ""),
                available_requests=len(data.get("availableRequests", [])),
            )
        except OBSError:
            return OBSConnectionStatus(connected=False)

    @property
    def is_connected(self) -> bool:
        """Whether the controller currently has an active OBS connection."""
        return self._connected

    # ── Automatic Reconnection ────────────────────────────────────────────

    async def _reconnect_loop(self) -> None:
        """Background task that attempts to re-establish the connection."""
        attempt = 0
        while not self._shutting_down:
            attempt += 1
            if self._max_reconnect_attempts and attempt > self._max_reconnect_attempts:
                logger.error(
                    "Max reconnect attempts (%d) reached — giving up",
                    self._max_reconnect_attempts,
                )
                return
            logger.info("Reconnect attempt %d …", attempt)
            try:
                await self.connect()
                logger.info("Reconnected to OBS after %d attempt(s)", attempt)
                return
            except OBSError:
                logger.warning(
                    "Reconnect attempt %d failed, retrying in %ds",
                    attempt,
                    self._reconnect_interval,
                )
            await asyncio.sleep(self._reconnect_interval)

    def start_reconnect(self) -> None:
        """Kick off the background reconnection loop (if not already running)."""
        if self._reconnect_task and not self._reconnect_task.done():
            return
        self._reconnect_task = asyncio.create_task(
            self._reconnect_loop(), name="obs-reconnect"
        )

    # ── Low-level Request Helper ──────────────────────────────────────────

    async def _call(
        self,
        request_type: str,
        data: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Send a single OBS WebSocket request and return the response data.

        Args:
            request_type: OBS WebSocket request name (e.g. ``"GetVersion"``).
            data: Optional request payload.

        Returns:
            The ``responseData`` dict from OBS.

        Raises:
            OBSConnectionError: If the connection is not established.
            OBSRequestError: If OBS returns an error response.
        """
        if not self._connected or self._ws is None:
            raise OBSConnectionError(
                f"Not connected to OBS — cannot send '{request_type}'"
            )

        request = simpleobsws.Request(request_type, data)
        try:
            response = await self._ws.call(request)
        except Exception as exc:
            self._connected = False
            raise OBSConnectionError(
                f"Connection lost while sending '{request_type}': {_mask_secrets(str(exc))}"
            ) from exc

        if not response.ok():
            status = getattr(response, "requestStatus", None)
            if isinstance(status, dict):
                comment = status.get("comment") or "Unknown error"
                code = status.get("code")
            elif status is not None:
                comment = getattr(status, "comment", None) or "Unknown error"
                code = getattr(status, "code", None)
            else:
                comment = "Unknown error"
                code = None
            raise OBSRequestError(
                request_type=request_type,
                message=str(comment),
                code=code,
            )

        raw = getattr(response, "responseData", None)
        return dict(raw) if isinstance(raw, dict) else {}

    # ── Profiles ──────────────────────────────────────────────────────────

    async def list_profiles(self) -> list[str]:
        """Return a list of available OBS profile names."""
        data = await self._call("GetProfileList")
        return [str(p) for p in data.get("profiles", [])]

    async def get_current_profile(self) -> str:
        """Return the name of the currently active OBS profile."""
        data = await self._call("GetProfileList")
        return str(data.get("currentProfileName", ""))

    async def switch_profile(self, name: str) -> None:
        """Switch the active OBS profile.

        Args:
            name: Target profile name.
        """
        logger.info("Switching OBS profile to '%s'", name)
        await self._call("SetCurrentProfile", {"profileName": name})

    async def create_profile(self, name: str) -> None:
        """Create a new OBS profile via WebSocket (also switches to it in OBS)."""
        logger.info("Creating OBS profile '%s'", name)
        await self._call("CreateProfile", {"profileName": name})

    async def remove_profile(self, name: str) -> None:
        """Remove an existing OBS profile."""
        logger.info("Removing OBS profile '%s'", name)
        await self._call("RemoveProfile", {"profileName": name})

    async def get_profile_parameter(self, category: str, name: str) -> str | None:
        """Get a parameter value from the currently active OBS profile."""
        data = await self._call(
            "GetProfileParameter",
            {"parameterCategory": category, "parameterName": name},
        )
        val = data.get("parameterValue")
        return str(val) if val is not None else None

    async def set_profile_parameter(
        self, category: str, name: str, value: str | None
    ) -> None:
        """Set a parameter value in the currently active OBS profile."""
        logger.info("Setting profile parameter %s.%s=%s", category, name, value)
        await self._call(
            "SetProfileParameter",
            {
                "parameterCategory": category,
                "parameterName": name,
                "parameterValue": value,
            },
        )

    async def get_video_settings(self) -> dict[str, Any]:
        """Return OBS canvas/output video settings."""
        return await self._call("GetVideoSettings")

    async def set_video_settings(
        self,
        base_width: int,
        base_height: int,
        output_width: int | None = None,
        output_height: int | None = None,
        fps_numerator: int = 30,
        fps_denominator: int = 1,
    ) -> None:
        """Configure OBS canvas and output resolution/FPS."""
        payload = {
            "baseWidth": base_width,
            "baseHeight": base_height,
            "outputWidth": output_width or base_width,
            "outputHeight": output_height or base_height,
            "fpsNumerator": fps_numerator,
            "fpsDenominator": fps_denominator,
        }
        logger.info("Setting video settings: %s", payload)
        await self._call("SetVideoSettings", payload)

    # ── Scene Collections ─────────────────────────────────────────────────

    async def list_scene_collections(self) -> list[str]:
        """Return a list of available scene collection names."""
        data = await self._call("GetSceneCollectionList")
        return [str(sc) for sc in data.get("sceneCollections", [])]

    async def get_current_scene_collection(self) -> str:
        """Return the name of the currently active scene collection."""
        data = await self._call("GetSceneCollectionList")
        return str(data.get("currentSceneCollectionName", ""))

    async def switch_scene_collection(self, name: str) -> None:
        """Switch the active scene collection.

        Args:
            name: Target scene collection name.
        """
        logger.info("Switching scene collection to '%s'", name)
        await self._call("SetCurrentSceneCollection", {"sceneCollectionName": name})

    # ── Scenes ────────────────────────────────────────────────────────────

    async def list_scenes(self) -> list[dict[str, Any]]:
        """Return a list of scene dicts (each with at least ``sceneName``).

        Returns:
            A list of dicts describing each scene.
        """
        data = await self._call("GetSceneList")
        return [dict(scene) for scene in data.get("scenes", [])]

    async def get_current_scene(self) -> str:
        """Return the name of the current program scene."""
        data = await self._call("GetCurrentProgramScene")
        return str(data.get("currentProgramSceneName", ""))

    async def switch_scene(self, name: str) -> None:
        """Switch the program scene.

        Args:
            name: Target scene name.
        """
        logger.info("Switching scene to '%s'", name)
        await self._call("SetCurrentProgramScene", {"sceneName": name})

    async def create_scene(self, name: str) -> None:
        """Create a new scene.

        Args:
            name: Name for the new scene.
        """
        logger.info("Creating scene '%s'", name)
        await self._call("CreateScene", {"sceneName": name})

    async def scene_exists(self, name: str) -> bool:
        """Return True if a scene with ``name`` exists in the current collection."""
        scenes = await self.list_scenes()
        return any(str(s.get("sceneName", "")) == name for s in scenes)

    async def ensure_scene(self, name: str) -> bool:
        """Create scene ``name`` if it does not already exist.

        Returns:
            True if a new scene was created, False if it already existed.
        """
        if await self.scene_exists(name):
            return False
        await self.create_scene(name)
        return True

    async def remove_scene(self, name: str) -> None:
        """Remove an existing scene.

        Args:
            name: Name of the scene to remove.
        """
        logger.info("Removing scene '%s'", name)
        await self._call("RemoveScene", {"sceneName": name})

    # ── Sources / Inputs ──────────────────────────────────────────────────

    async def list_inputs(self) -> list[dict[str, Any]]:
        """Return a list of input dicts.

        Returns:
            A list of dicts describing each input.
        """
        data = await self._call("GetInputList")
        return [dict(inp) for inp in data.get("inputs", [])]

    async def input_exists(self, name: str) -> bool:
        """Return True if an input named ``name`` exists in OBS."""
        inputs = await self.list_inputs()
        return any(str(inp.get("inputName", "")) == name for inp in inputs)

    async def get_scene_item_id(self, scene: str, source_name: str) -> int | None:
        """Return the ``sceneItemId`` for ``source_name`` inside ``scene``, or None."""
        data = await self._call("GetSceneItemList", {"sceneName": scene})
        for item in data.get("sceneItems", []):
            if str(item.get("sourceName", "")) == source_name:
                item_id = item.get("sceneItemId")
                return int(item_id) if item_id is not None else None
        return None

    async def ensure_scene_item(self, scene: str, source_name: str) -> int:
        """Ensure an existing input is present in ``scene`` and return its item ID."""
        existing_id = await self.get_scene_item_id(scene, source_name)
        if existing_id is not None:
            return existing_id
        data = await self._call(
            "CreateSceneItem",
            {"sceneName": scene, "sourceName": source_name, "sceneItemEnabled": True},
        )
        return int(data["sceneItemId"])

    async def fit_source_to_canvas(
        self,
        scene: str,
        source_name: str,
        scale_mode: str = "outer",
    ) -> None:
        """Resize and center a scene item to fit or fill the active OBS base canvas.

        Args:
            scene: Scene containing the source.
            source_name: Name of the source/input in the scene.
            scale_mode: Scaling behavior: ``outer``/``cover``/``zoom`` (default —
                zoom preserving aspect ratio so both width and height fill the
                canvas without black bars), ``inner``/``contain`` (preserve
                aspect inside canvas), ``stretch``, ``width``, or ``height``.
        """
        bounds_map = {
            "outer": "OBS_BOUNDS_SCALE_OUTER",
            "cover": "OBS_BOUNDS_SCALE_OUTER",
            "zoom": "OBS_BOUNDS_SCALE_OUTER",
            "fill": "OBS_BOUNDS_SCALE_OUTER",
            "inner": "OBS_BOUNDS_SCALE_INNER",
            "contain": "OBS_BOUNDS_SCALE_INNER",
            "fit": "OBS_BOUNDS_SCALE_INNER",
            "stretch": "OBS_BOUNDS_STRETCH",
            "width": "OBS_BOUNDS_SCALE_TO_WIDTH",
            "height": "OBS_BOUNDS_SCALE_TO_HEIGHT",
        }
        bounds_type = bounds_map.get(scale_mode.lower().strip(), "OBS_BOUNDS_SCALE_OUTER")

        video = await self.get_video_settings()
        base_w = float(video.get("baseWidth") or 1920)
        base_h = float(video.get("baseHeight") or 1080)
        item_id = await self.ensure_scene_item(scene, source_name)

        transform = {
            "alignment": 5,  # Top-Left (1 | 4) anchored at canvas (0, 0)
            "positionX": 0.0,
            "positionY": 0.0,
            "boundsType": bounds_type,
            "boundsAlignment": 0,  # Centered within the canvas bounds box
            "boundsWidth": base_w,
            "boundsHeight": base_h,
        }
        logger.info(
            "Fitting source '%s' in scene '%s' to canvas %.0fx%.0f (%s)",
            source_name,
            scene,
            base_w,
            base_h,
            bounds_type,
        )
        await self._call(
            "SetSceneItemTransform",
            {
                "sceneName": scene,
                "sceneItemId": item_id,
                "sceneItemTransform": transform,
            },
        )

    async def create_browser_source(
        self,
        scene: str,
        name: str,
        url: str,
        width: int = 1280,
        height: int = 720,
        css: str = "",
        fps: int = 30,
        reroute_audio: bool = True,
        shutdown: bool = False,
        restart_when_active: bool = False,
    ) -> None:
        """Create a browser source and add it to the specified scene.

        Args:
            scene: Scene name to add the source to.
            name: Name for the new browser source.
            url: URL the browser source should load.
            width: Viewport width in pixels.
            height: Viewport height in pixels.
            css: Optional custom CSS to inject.
            fps: Browser render framerate.
            reroute_audio: Capture browser audio through OBS Audio Mixer.
            shutdown: Unload browser when source is not visible.
            restart_when_active: Refresh browser when scene becomes active.
        """
        logger.info("Creating browser source '%s' in scene '%s' (url=%s)", name, scene, url)

        input_settings: dict[str, Any] = {
            "url": url,
            "width": width,
            "height": height,
            "fps": fps,
            "reroute_audio": reroute_audio,
            "shutdown": shutdown,
            "restart_when_active": restart_when_active,
        }
        if css:
            input_settings["css"] = css

        await self._call(
            "CreateInput",
            {
                "sceneName": scene,
                "inputName": name,
                "inputKind": "browser_source",
                "inputSettings": input_settings,
            },
        )

    async def create_media_source(
        self,
        scene: str,
        name: str,
        file_path: str,
        looping: bool = True,
        restart_on_activate: bool = True,
        close_when_inactive: bool = False,
        hw_decode: bool = True,
    ) -> None:
        """Create a local media file source (``ffmpeg_source``) in ``scene``.

        Args:
            scene: Scene name to add the source to.
            name: Name for the new media source.
            file_path: Path to the local video/audio file.
            looping: Whether playback loops continuously.
            restart_on_activate: Restart playback when the scene becomes active.
            close_when_inactive: Close media handle when inactive.
            hw_decode: Enable hardware video decoding when available.
        """
        resolved_path = str(Path(file_path).resolve())
        logger.info(
            "Creating media source '%s' in scene '%s' (file=%s, loop=%s)",
            name,
            scene,
            resolved_path,
            looping,
        )

        input_settings: dict[str, Any] = {
            "local_file": resolved_path,
            "looping": looping,
            "restart_on_activate": restart_on_activate,
            "close_when_inactive": close_when_inactive,
            "hw_decode": hw_decode,
        }

        await self._call(
            "CreateInput",
            {
                "sceneName": scene,
                "inputName": name,
                "inputKind": "ffmpeg_source",
                "inputSettings": input_settings,
            },
        )

    @staticmethod
    async def _wait_profile_settled(
        profile_dir: Path,
        min_wait: float = 0.4,
        timeout: float = 2.5,
    ) -> None:
        """Wait for OBS to finish writing temporary profile files after a switch."""
        await asyncio.sleep(min_wait)
        elapsed = min_wait
        step = 0.2
        while elapsed < timeout:
            if not profile_dir.exists() or not any(profile_dir.glob("*.tmp")):
                return
            await asyncio.sleep(step)
            elapsed += step

    async def resolve_input_name(self, name: str) -> str:
        """Return an input name that does not collide with any existing OBS scene.

        OBS Studio shares a single global source namespace between scenes and
        inputs; creating an input with the same name as an existing scene fails
        with ``A source already exists by that input name``.
        """
        scene_names = {str(s.get("sceneName", "")) for s in await self.list_scenes()}
        if name not in scene_names:
            return name

        candidate = f"{name}_source"
        idx = 2
        while candidate in scene_names:
            candidate = f"{name}_source_{idx}"
            idx += 1
        logger.warning(
            "OBS reserves '%s' for a scene name; using input name '%s'",
            name,
            candidate,
        )
        return candidate

    async def upsert_source(
        self,
        scene: str,
        name: str,
        kind: str,
        settings: dict[str, Any],
        *,
        create_scene: bool = True,
        replace: bool = True,
        fit: bool = True,
        scale_mode: str = "outer",
    ) -> str:
        """Create or update an OBS input/source in ``scene`` with optional canvas fitting.

        When ``replace`` is True and an input with the same name already exists:
        - Same kind → update settings in-place and ensure a scene item in ``scene``.
        - Different kind → delete the old input, then create a new one.

        When ``replace`` is False and the input already exists, add a reference to
        the existing source as a scene item in ``scene`` (no creation / deletion).

        If an existing scene already occupies ``name`` in OBS's global source
        registry, the input name is disambiguated via :meth:`resolve_input_name`.

        Returns:
            ``"created"``, ``"updated"``, ``"replaced"``, or ``"reused"``.
        """
        if create_scene:
            await self.ensure_scene(scene)
        elif not await self.scene_exists(scene):
            raise OBSError(
                f"Scene '{scene}' does not exist in OBS. Pass --create-scene to create it."
            )

        effective_name = await self.resolve_input_name(name)

        existing = next(
            (
                inp
                for inp in await self.list_inputs()
                if str(inp.get("inputName", "")) == effective_name
            ),
            None,
        )

        if existing is not None:
            if replace:
                existing_kind = str(
                    existing.get("unversionedInputKind") or existing.get("inputKind") or ""
                )
                if existing_kind == kind:
                    await self.update_input_settings(effective_name, settings)
                    await self.ensure_scene_item(scene, effective_name)
                    action = "updated"
                else:
                    await self.remove_input(effective_name)
                    await asyncio.sleep(0.1)
                    await self._call(
                        "CreateInput",
                        {
                            "sceneName": scene,
                            "inputName": effective_name,
                            "inputKind": kind,
                            "inputSettings": settings,
                        },
                    )
                    action = "replaced"
            else:
                # Input already exists; just reference it in this scene.
                await self.ensure_scene_item(scene, effective_name)
                action = "reused"
        else:
            await self._call(
                "CreateInput",
                {
                    "sceneName": scene,
                    "inputName": effective_name,
                    "inputKind": kind,
                    "inputSettings": settings,
                },
            )
            action = "created"

        if fit:
            await self.fit_source_to_canvas(scene, effective_name, scale_mode=scale_mode)

        return action

    async def import_and_activate_profile(
        self,
        source_path: Path,
        name: str = "",
        overwrite: bool = False,
        switch: bool = True,
        profiles_dir: Path | None = None,
    ) -> tuple[Path, str]:
        """Import a profile directory and synchronize it live with a running OBS instance.

        Works around OBS's startup-only profile scanning by registering missing
        profiles via ``CreateProfile`` while switching safely away to prevent OBS
        from overwriting the imported ``basic.ini`` / ``service.json`` / encoder configs.
        """
        source = Path(source_path).resolve()
        if not source.exists():
            raise FileNotFoundError(f"Source profile directory does not exist: {source}")
        if not source.is_dir():
            raise NotADirectoryError(f"Source path is not a directory: {source}")

        profile_name = name.strip() if name.strip() else source.name
        if not profile_name:
            raise ValueError("Profile name cannot be empty.")

        target_base = profiles_dir or self.get_obs_profiles_dir()
        target_path = target_base / profile_name
        profiles = await self.list_profiles()
        prev_profile = await self.get_current_profile()

        if profile_name in profiles:
            if not overwrite:
                raise FileExistsError(
                    f"OBS Profile '{profile_name}' already exists in OBS. "
                    "Use overwrite=True to replace it."
                )
            # Switch away from the target profile so OBS releases its files.
            other = next((p for p in profiles if p != profile_name), None)
            temp_profile: str | None = None
            if prev_profile == profile_name:
                if other is None:
                    temp_profile = "__stream_cli_tmp_profile"
                    await self.create_profile(temp_profile)
                    await self.switch_profile(temp_profile)
                else:
                    await self.switch_profile(other)
                await self._wait_profile_settled(target_path)

            dest = self.import_profile_directory(
                source, name=profile_name, overwrite=True, profiles_dir=profiles_dir
            )
            if switch or prev_profile == profile_name:
                await self.switch_profile(profile_name)
            elif prev_profile and prev_profile != profile_name:
                await self.switch_profile(prev_profile)
            if temp_profile:
                await self.remove_profile(temp_profile)
            return dest, profile_name

        # Profile does not exist in OBS yet.
        if target_path.exists() and not overwrite:
            raise FileExistsError(
                f"OBS Profile directory already exists on disk at {target_path}. "
                "Use overwrite=True to replace it."
            )

        # Create the profile via WebSocket so OBS registers it, then switch away.
        await self.create_profile(profile_name)
        if prev_profile and prev_profile != profile_name:
            await self.switch_profile(prev_profile)
        await self._wait_profile_settled(target_path)

        dest = self.import_profile_directory(
            source, name=profile_name, overwrite=True, profiles_dir=profiles_dir
        )
        if switch:
            await self.switch_profile(profile_name)
        return dest, profile_name

    async def get_input_settings(self, name: str) -> dict[str, Any]:
        """Return kind and settings for an existing OBS input."""
        return await self._call("GetInputSettings", {"inputName": name})

    async def update_input_settings(self, name: str, settings: dict[str, Any]) -> None:
        """Update settings on an existing input.

        Args:
            name: Input name.
            settings: Dict of settings to merge into the input.
        """
        safe_settings = _mask_secrets(str(settings))
        logger.debug("Updating input '%s' settings: %s", name, safe_settings)
        await self._call(
            "SetInputSettings",
            {"inputName": name, "inputSettings": settings},
        )

    async def remove_input(self, name: str) -> None:
        """Remove an input.

        Args:
            name: Input name to remove.
        """
        logger.info("Removing input '%s'", name)
        await self._call("RemoveInput", {"inputName": name})

    # ── Stream Control ────────────────────────────────────────────────────

    async def get_stream_settings(self) -> dict[str, Any]:
        """Return the current OBS stream service type and settings."""
        return await self._call("GetStreamServiceSettings")

    async def set_stream_settings(
        self,
        server: str,
        key: str,
        *,
        service_type: str = "rtmp_custom",
    ) -> None:
        """Configure RTMP/RTMPS stream settings.

        Args:
            server: RTMP server URL (e.g. ``rtmp://live.example.com/app``).
            key: Stream key (**never logged in plain text**).
            service_type: OBS stream service type (defaults to ``rtmp_custom``).
        """
        logger.info(
            "Setting stream service=%s server=%s key=%s",
            service_type,
            server,
            _mask(key),
        )
        await self._call(
            "SetStreamServiceSettings",
            {
                "streamServiceType": service_type,
                "streamServiceSettings": {
                    "server": server,
                    "key": key,
                },
            },
        )

    async def start_streaming(self) -> None:
        """Start streaming in OBS."""
        logger.info("Starting OBS stream")
        await self._call("StartStream")

    async def stop_streaming(self) -> None:
        """Stop streaming in OBS."""
        logger.info("Stopping OBS stream")
        await self._call("StopStream")

    async def get_stream_status(self) -> OBSStreamStatus:
        """Return the current streaming status.

        Returns:
            An ``OBSStreamStatus`` model with live statistics.
        """
        data = await self._call("GetStreamStatus")
        return OBSStreamStatus(
            active=data.get("outputActive", False),
            reconnecting=data.get("outputReconnecting", False),
            time_code=data.get("outputTimecode", ""),
            bytes_sent=data.get("outputBytes", 0),
            total_frames=data.get("outputTotalFrames", 0),
            dropped_frames=data.get("outputSkippedFrames", 0),
            congestion=data.get("outputCongestion", 0.0),
        )

    # ── Recording Control ─────────────────────────────────────────────────

    async def start_recording(self) -> None:
        """Start recording in OBS."""
        logger.info("Starting OBS recording")
        await self._call("StartRecord")

    async def stop_recording(self) -> None:
        """Stop recording in OBS."""
        logger.info("Stopping OBS recording")
        await self._call("StopRecord")

    async def get_record_status(self) -> dict[str, Any]:
        """Return the current recording status as a raw dict.

        Returns:
            Dict with keys like ``outputActive``, ``outputTimecode``, etc.
        """
        return await self._call("GetRecordStatus")

    # ── Monitoring ────────────────────────────────────────────────────────

    async def get_stats(self) -> OBSStats:
        """Return OBS runtime statistics.

        Returns:
            An ``OBSStats`` model with CPU/memory/frame counters.
        """
        data = await self._call("GetStats")
        return OBSStats(
            cpu_usage=data.get("cpuUsage", 0.0),
            memory_usage=data.get("memoryUsage", 0.0),
            active_fps=data.get("activeFps", 0.0),
            render_total_frames=data.get("renderTotalFrames", 0),
            render_skipped_frames=data.get("renderSkippedFrames", 0),
            output_total_frames=data.get("outputTotalFrames", 0),
            output_skipped_frames=data.get("outputSkippedFrames", 0),
        )

    async def get_version(self) -> dict[str, Any]:
        """Return OBS version information.

        Returns:
            Dict with ``obsVersion``, ``obsWebSocketVersion``, ``platform``,
            ``availableRequests``, etc.
        """
        return await self._call("GetVersion")
