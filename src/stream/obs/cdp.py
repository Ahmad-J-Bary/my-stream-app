"""Chrome DevTools Protocol (CDP) bridge for OBS Browser Sources.

When OBS Studio is started with ``--remote-debugging-port=<port>``, its
embedded Chromium (CEF) browser sources expose standard CDP endpoints on
``http://<host>:<port>/json``.  This module connects over WebSocket to locate
specific browser-source pages, inject platform cleanup/age-gate JavaScript,
and run DOM video/canvas measurement probes — without requiring GUI clicks or
heavy external browser automation libraries.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import websockets

from stream.obs.exceptions import OBSConnectionError, OBSError

logger = logging.getLogger(__name__)


class OBSCDPClient:
    """Async Chrome DevTools Protocol helper for OBS CEF browser sources."""

    def __init__(self, host: str = "127.0.0.1", port: int = 9222) -> None:
        self.host = host
        self.port = port

    @property
    def base_url(self) -> str:
        """Return the HTTP base URL of the CEF DevTools endpoint."""
        return f"http://{self.host}:{self.port}"

    async def list_targets(self, timeout: float = 3.0) -> list[dict[str, Any]]:
        """Fetch available DevTools page targets from OBS CEF."""
        url = f"{self.base_url}/json/list"

        def _fetch() -> list[dict[str, Any]]:
            req = urllib.request.Request(url, method="GET")
            with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310
                raw = resp.read().decode("utf-8", errors="replace")
            data = json.loads(raw)
            return [dict(item) for item in data] if isinstance(data, list) else []

        try:
            return await asyncio.to_thread(_fetch)
        except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
            raise OBSConnectionError(
                f"Cannot reach OBS CEF remote debugging at {self.base_url}: {exc}. "
                f"Start OBS with '--remote-debugging-port={self.port}' "
                f"(or run 'stream obs launch --cdp-port {self.port}')."
            ) from exc

    @staticmethod
    def _normalize_url(url: str) -> tuple[str, str, str]:
        """Return ``(netloc_without_www, stripped_path, full_lower)`` for matching."""
        parsed = urlparse(url.strip())
        host = (parsed.hostname or "").lower()
        if host.startswith("www."):
            host = host[4:]
        path = parsed.path.rstrip("/").lower()
        return host, path, url.strip().rstrip("/").lower()

    @classmethod
    def match_target(
        cls, targets: list[dict[str, Any]], target_url: str
    ) -> dict[str, Any] | None:
        """Return the best matching page target for *target_url*, or ``None``."""
        page_targets = [
            t
            for t in targets
            if t.get("webSocketDebuggerUrl") and t.get("type", "page") in {"page", "webview"}
        ]
        if not page_targets:
            return None

        req_host, req_path, req_full = cls._normalize_url(target_url)

        # Pass 1: exact URL match (ignoring trailing slash).
        for target in page_targets:
            _, _, t_full = cls._normalize_url(str(target.get("url", "")))
            if t_full == req_full:
                return target

        # Pass 2: same host and path prefix (handles query strings or redirects).
        for target in page_targets:
            t_host, t_path, _ = cls._normalize_url(str(target.get("url", "")))
            if t_host == req_host and (not req_path or t_path.startswith(req_path)):
                return target

        # Pass 3: subdomain redirect on same base domain + matching path
        # (e.g. stripchat.com/model -> ar.stripchat.com/model).
        req_base = ".".join(req_host.split(".")[-2:]) if "." in req_host else req_host
        for target in page_targets:
            t_host, t_path, _ = cls._normalize_url(str(target.get("url", "")))
            t_base = ".".join(t_host.split(".")[-2:]) if "." in t_host else t_host
            if req_base and t_base == req_base and req_path and t_path == req_path:
                return target

        return None

    async def wait_for_target(
        self,
        target_url: str,
        timeout: float = 8.0,
        poll_interval: float = 0.4,
    ) -> dict[str, Any]:
        """Poll OBS CEF until a page target matching *target_url* appears."""
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout
        last_error: Exception | None = None

        while True:
            try:
                targets = await self.list_targets(timeout=min(3.0, timeout))
                matched = self.match_target(targets, target_url)
                if matched is not None:
                    return matched
            except OBSConnectionError as exc:
                last_error = exc

            if loop.time() >= deadline:
                if last_error is not None:
                    raise last_error
                raise OBSError(
                    f"No active OBS Browser Source target matched URL '{target_url}' "
                    f"on CDP port {self.port}. Ensure the scene/source is loaded."
                )
            await asyncio.sleep(poll_interval)

    async def evaluate(
        self,
        ws_url: str,
        expression: str,
        *,
        await_promise: bool = True,
        timeout: float = 10.0,
    ) -> Any:
        """Evaluate JavaScript inside the CDP page target and return its JSON value."""
        payload = {
            "id": 1,
            "method": "Runtime.evaluate",
            "params": {
                "expression": expression,
                "returnByValue": True,
                "awaitPromise": await_promise,
                "userGesture": True,
            },
        }
        try:
            async with websockets.connect(
                ws_url,
                open_timeout=timeout,
                close_timeout=2.0,
                max_size=8 * 1024 * 1024,
            ) as ws:
                await ws.send(json.dumps(payload))
                while True:
                    raw_msg = await asyncio.wait_for(ws.recv(), timeout=timeout)
                    msg = json.loads(raw_msg)
                    if msg.get("id") != 1:
                        continue
                    if "error" in msg:
                        err = msg["error"]
                        raise OBSError(
                            f"CDP Runtime.evaluate failed: {err.get('message', err)}"
                        )
                    result_wrap = msg.get("result", {})
                    if "exceptionDetails" in result_wrap:
                        details = result_wrap["exceptionDetails"]
                        text = details.get("text") or "JavaScript exception"
                        raise OBSError(f"Browser JS error: {text}")
                    remote_obj = result_wrap.get("result", {})
                    return remote_obj.get("value")
        except OBSError:
            raise
        except Exception as exc:
            raise OBSConnectionError(f"CDP evaluation error on {ws_url}: {exc}") from exc

    async def inject_on_url(
        self,
        target_url: str,
        expression: str,
        *,
        timeout: float = 8.0,
    ) -> Any:
        """Wait for the matching OBS browser target and execute *expression*."""
        target = await self.wait_for_target(target_url, timeout=timeout)
        ws_url = str(target["webSocketDebuggerUrl"])
        logger.info("Executing CDP script on target %s (%s)", target.get("url"), ws_url)
        return await self.evaluate(ws_url, expression, timeout=timeout)


def find_obs_executable() -> Path | None:
    """Locate the OBS Studio binary across Windows, Linux, and macOS."""
    for name in ("obs64", "obs64.exe", "obs"):
        found = shutil.which(name)
        if found:
            return Path(found)

    if sys.platform == "win32":
        candidates = [
            Path(r"C:\Program Files\obs-studio\bin\64bit\obs64.exe"),
            Path(r"D:\Program Files\obs-studio\bin\64bit\obs64.exe"),
            Path(r"C:\Program Files (x86)\obs-studio\bin\64bit\obs64.exe"),
            Path(os.environ.get("PROGRAMFILES", r"C:\Program Files"))
            / "obs-studio"
            / "bin"
            / "64bit"
            / "obs64.exe",
        ]
    elif sys.platform == "darwin":
        candidates = [
            Path("/Applications/OBS.app/Contents/MacOS/OBS"),
        ]
    else:
        candidates = [
            Path("/usr/bin/obs"),
            Path("/usr/local/bin/obs"),
            Path("/snap/bin/obs"),
        ]

    for path in candidates:
        if path.is_file():
            return path
    return None


def launch_obs_process(
    *,
    obs_path: Path | None = None,
    cdp_port: int = 9222,
    headless: bool = False,
    minimize_to_tray: bool = False,
    profile: str = "",
    scene: str = "",
) -> tuple[subprocess.Popen[bytes], list[str]]:
    """Launch OBS Studio with ``--remote-debugging-port`` enabled.

    Returns:
        Tuple of ``(Popen process, command argument list)``.
    """
    exe = obs_path or find_obs_executable()
    if exe is None or not exe.is_file():
        raise FileNotFoundError(
            "Could not find OBS Studio executable automatically. "
            "Pass --obs-path explicitly."
        )

    cmd = [str(exe)]
    if cdp_port > 0:
        cmd.append(f"--remote-debugging-port={cdp_port}")
    if headless:
        cmd.append("--headless")
    if minimize_to_tray:
        cmd.append("--minimize-to-tray")
    if profile:
        cmd.extend(["--profile", profile])
    if scene:
        cmd.extend(["--scene", scene])

    kwargs: dict[str, Any] = {
        "cwd": str(exe.parent),
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
    }
    if sys.platform == "win32":
        flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(
            subprocess, "CREATE_NEW_PROCESS_GROUP", 0
        )
        if flags:
            kwargs["creationflags"] = flags
    else:
        kwargs["start_new_session"] = True

    logger.info("Launching OBS Studio: %s", " ".join(cmd))
    proc = subprocess.Popen(cmd, **kwargs)
    return proc, cmd
