"""Tests for OBS CEF Chrome DevTools Protocol (CDP) bridge and launcher."""

from __future__ import annotations

import json
import subprocess
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
import websockets

from stream.obs.cdp import OBSCDPClient, find_obs_executable, launch_obs_process
from stream.obs.exceptions import OBSConnectionError, OBSError


class TestCDPTargetMatching:
    """Verify URL matching against OBS CEF /json/list entries."""

    def test_match_exact_and_redirected_urls(self) -> None:
        targets = [
            {
                "type": "page",
                "url": "https://ar.stripchat.com/meral21",
                "webSocketDebuggerUrl": "ws://127.0.0.1:9222/devtools/page/1",
            },
            {
                "type": "page",
                "url": "https://www.tango.me/stream/Ey_DPAJ6t7g2piZ5SjRTIQ?ref=abc",
                "webSocketDebuggerUrl": "ws://127.0.0.1:9222/devtools/page/2",
            },
        ]

        m1 = OBSCDPClient.match_target(targets, "https://stripchat.com/meral21")
        assert m1 is not None
        assert m1["webSocketDebuggerUrl"].endswith("/1")

        m2 = OBSCDPClient.match_target(
            targets, "https://tango.me/stream/Ey_DPAJ6t7g2piZ5SjRTIQ"
        )
        assert m2 is not None
        assert m2["webSocketDebuggerUrl"].endswith("/2")

        assert OBSCDPClient.match_target(targets, "https://example.com/other") is None


class TestCDPEvaluation:
    """Verify live WebSocket Runtime.evaluate communication."""

    async def test_evaluate_returns_value_over_websocket(self) -> None:
        async def _cdp_handler(ws: Any) -> None:
            req = json.loads(await ws.recv())
            assert req["method"] == "Runtime.evaluate"
            await ws.send(
                json.dumps(
                    {
                        "id": req["id"],
                        "result": {"result": {"type": "object", "value": {"ok": True, "w": 720}}},
                    }
                )
            )

        srv = await websockets.serve(_cdp_handler, "127.0.0.1", 0)
        port = srv.sockets[0].getsockname()[1]
        try:
            client = OBSCDPClient(host="127.0.0.1", port=9222)
            res = await client.evaluate(f"ws://127.0.0.1:{port}", "({ok: true, w: 720})")
            assert res == {"ok": True, "w": 720}
        finally:
            srv.close()
            await srv.wait_closed()

    async def test_evaluate_raises_on_js_exception(self) -> None:
        async def _cdp_handler(ws: Any) -> None:
            req = json.loads(await ws.recv())
            await ws.send(
                json.dumps(
                    {
                        "id": req["id"],
                        "result": {
                            "exceptionDetails": {"text": "ReferenceError: x is not defined"}
                        },
                    }
                )
            )

        srv = await websockets.serve(_cdp_handler, "127.0.0.1", 0)
        port = srv.sockets[0].getsockname()[1]
        try:
            client = OBSCDPClient()
            with pytest.raises(OBSError, match="Browser JS error"):
                await client.evaluate(f"ws://127.0.0.1:{port}", "x")
        finally:
            srv.close()
            await srv.wait_closed()

    async def test_list_targets_connection_error_guides_user(self) -> None:
        client = OBSCDPClient(host="127.0.0.1", port=1)
        with pytest.raises(OBSConnectionError, match="--remote-debugging-port=1"):
            await client.list_targets(timeout=0.3)


class TestOBSLauncher:
    """Verify OBS executable detection and CLI launcher arguments."""

    def test_launch_obs_process_builds_expected_args(self, tmp_path: Any) -> None:
        fake_obs = tmp_path / "obs64.exe"
        fake_obs.write_text("binary", encoding="utf-8")

        fake_proc = MagicMock(pid=43210)
        with patch.object(subprocess, "Popen", return_value=fake_proc) as popen_mock:
            proc, cmd = launch_obs_process(
                obs_path=fake_obs,
                cdp_port=9222,
                headless=True,
                minimize_to_tray=True,
                profile="TangoProfile",
                scene="carmela",
            )

        assert proc.pid == 43210
        assert cmd[0] == str(fake_obs)
        assert "--remote-debugging-port=9222" in cmd
        assert "--headless" in cmd
        assert "--minimize-to-tray" in cmd
        assert "--profile" in cmd and "TangoProfile" in cmd
        assert "--scene" in cmd and "carmela" in cmd
        popen_mock.assert_called_once()

    def test_launch_missing_executable_raises(self, tmp_path: Any) -> None:
        missing = tmp_path / "nonexistent_obs.exe"
        with pytest.raises(FileNotFoundError):
            launch_obs_process(obs_path=missing)

    def test_find_obs_executable_uses_which(self) -> None:
        with patch("stream.obs.cdp.shutil.which", return_value="/usr/bin/obs"):
            assert str(find_obs_executable()).endswith("obs")
