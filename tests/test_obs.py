"""Tests for OBSController with mocked simpleobsws."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from stream.obs.controller import OBSController
from stream.obs.exceptions import (
    OBSAuthenticationError,
    OBSConnectionError,
    OBSRequestError,
)

if TYPE_CHECKING:
    from pathlib import Path


@dataclass
class FakeRequestStatus:
    """Mimics simpleobsws.RequestStatus."""

    result: bool = True
    code: int = 100
    comment: str | None = None


@dataclass
class FakeResponse:
    """Mimics simpleobsws.RequestResponse."""

    requestType: str = ""  # noqa: N815
    requestStatus: FakeRequestStatus | None = None  # noqa: N815
    responseData: dict[str, Any] | None = None  # noqa: N815

    def ok(self) -> bool:
        return bool(self.requestStatus and self.requestStatus.result)


def _ok_response(data: dict[str, Any] | None = None) -> FakeResponse:
    return FakeResponse(requestStatus=FakeRequestStatus(result=True), responseData=data or {})


def _err_response(comment: str = "Not found", code: int = 600) -> FakeResponse:
    return FakeResponse(
        requestStatus=FakeRequestStatus(result=False, code=code, comment=comment),
        responseData=None,
    )


@pytest.fixture
def mock_ws_client() -> MagicMock:
    """Create a mocked simpleobsws.WebSocketClient instance."""
    client = MagicMock()
    client.connect = AsyncMock(return_value=True)
    client.wait_until_identified = AsyncMock(return_value=True)
    client.disconnect = AsyncMock()
    client.call = AsyncMock()
    client.ws = MagicMock(close_code=None)
    return client


_WS_CLIENT_PATH = "stream.obs.controller.simpleobsws.WebSocketClient"


class TestOBSController:
    """Tests for OBS WebSocket v5 controller."""

    async def test_connect_and_disconnect(self, mock_ws_client: MagicMock) -> None:
        """Controller connects, authenticates, and disconnects cleanly."""
        with patch(_WS_CLIENT_PATH, return_value=mock_ws_client):
            ctrl = OBSController(host="127.0.0.1", port=4455, password="secret_password")
            await ctrl.connect()
            assert ctrl.is_connected is True

            await ctrl.disconnect()
            assert ctrl.is_connected is False
            mock_ws_client.disconnect.assert_awaited_once()

    async def test_connect_auth_failure_4009(self, mock_ws_client: MagicMock) -> None:
        """Close code 4009 during identification raises OBSAuthenticationError."""
        mock_ws_client.wait_until_identified = AsyncMock(return_value=False)
        mock_ws_client.ws.close_code = 4009

        with patch(_WS_CLIENT_PATH, return_value=mock_ws_client):
            ctrl = OBSController(password="wrong_pw")
            with pytest.raises(OBSAuthenticationError):
                await ctrl.connect()
            assert ctrl.is_connected is False

    async def test_connect_network_error(
        self, mock_ws_client: MagicMock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Connection refusal raises OBSConnectionError with setup guidance."""
        mock_ws_client.connect = AsyncMock(side_effect=ConnectionRefusedError("Connection refused"))
        monkeypatch.setattr(
            OBSController,
            "_default_obs_websocket_config_path",
            staticmethod(lambda: tmp_path / "missing.json"),
        )

        with patch(_WS_CLIENT_PATH, return_value=mock_ws_client):
            ctrl = OBSController(host="127.0.0.1", port=4455)
            with pytest.raises(OBSConnectionError) as exc_info:
                await ctrl.connect()
            assert ctrl.is_connected is False
            assert "WebSocket Server Settings" in str(exc_info.value)

    async def test_connect_refused_detects_disabled_local_obs_server(
        self, mock_ws_client: MagicMock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Connection refusal inspects local OBS config and reports server_enabled=false."""
        cfg_file = tmp_path / "config.json"
        cfg_file.write_text(
            '{"server_enabled": false, "server_port": 4466, "server_password": "secret"}',
            encoding="utf-8",
        )
        mock_ws_client.connect = AsyncMock(side_effect=ConnectionRefusedError("Connection refused"))
        monkeypatch.setattr(
            OBSController,
            "_default_obs_websocket_config_path",
            staticmethod(lambda: cfg_file),
        )

        with patch(_WS_CLIENT_PATH, return_value=mock_ws_client):
            ctrl = OBSController(host="127.0.0.1", port=4455)
            with pytest.raises(OBSConnectionError) as exc_info:
                await ctrl.connect()

        msg = str(exc_info.value)
        assert "server_enabled=false" in msg
        assert "4466" in msg
        assert "secret" not in msg

    async def test_connect_fast_fail_on_auth_rejection(self) -> None:
        """Auth close code 4009 fails immediately without waiting full timeout."""
        import asyncio as _asyncio

        import msgpack  # type: ignore[import-untyped]
        import websockets

        async def _handler(ws: Any) -> None:
            await ws.send(
                msgpack.packb(
                    {
                        "op": 0,
                        "d": {
                            "obsWebSocketVersion": "5.5.0",
                            "rpcVersion": 1,
                            "authentication": {"challenge": "abc", "salt": "def"},
                        },
                    }
                )
            )
            await ws.recv()
            await ws.close(code=4009, reason="Authentication failed.")

        srv = await websockets.serve(
            _handler,
            "127.0.0.1",
            0,
            subprotocols=[websockets.Subprotocol("obswebsocket.msgpack")],
        )
        port = srv.sockets[0].getsockname()[1]
        try:
            ctrl = OBSController(host="127.0.0.1", port=port, password="wrong")
            with pytest.raises(OBSAuthenticationError):
                await _asyncio.wait_for(ctrl.connect(), timeout=2.0)
        finally:
            srv.close()
            await srv.wait_closed()

    async def test_call_when_disconnected_raises(self) -> None:
        """Calling OBS methods while disconnected raises OBSConnectionError."""
        ctrl = OBSController()
        with pytest.raises(OBSConnectionError):
            await ctrl.list_scenes()

    async def test_test_connection_returns_status(self, mock_ws_client: MagicMock) -> None:
        """test_connection populates OBSConnectionStatus from GetVersion."""
        mock_ws_client.call = AsyncMock(
            return_value=_ok_response(
                {
                    "obsVersion": "30.2.0",
                    "obsWebSocketVersion": "5.5.2",
                    "platform": "ubuntu",
                    "availableRequests": ["GetVersion", "GetStats"],
                }
            )
        )

        with patch(_WS_CLIENT_PATH, return_value=mock_ws_client):
            ctrl = OBSController()
            await ctrl.connect()
            status = await ctrl.test_connection()

        assert status.connected is True
        assert status.obs_version == "30.2.0"
        assert status.websocket_version == "5.5.2"
        assert status.available_requests == 2

    async def test_profiles_and_scenes_operations(self, mock_ws_client: MagicMock) -> None:
        """Profile and scene calls send expected OBS WebSocket v5 requests."""
        mock_ws_client.call = AsyncMock(
            side_effect=[
                _ok_response(
                    {"profiles": ["Default", "TangoProfile"], "currentProfileName": "Default"}
                ),
                _ok_response({}),
                _ok_response(
                    {"scenes": [{"sceneName": "Scene_A"}], "currentProgramSceneName": "Scene_A"}
                ),
                _ok_response({}),
                _ok_response({}),
            ]
        )

        with patch(_WS_CLIENT_PATH, return_value=mock_ws_client):
            ctrl = OBSController()
            await ctrl.connect()
            profiles = await ctrl.list_profiles()
            await ctrl.switch_profile("TangoProfile")
            scenes = await ctrl.list_scenes()
            await ctrl.create_scene("Scene_B")
            await ctrl.switch_scene("Scene_B")

        assert profiles == ["Default", "TangoProfile"]
        assert scenes == [{"sceneName": "Scene_A"}]
        assert mock_ws_client.call.await_count == 5

    async def test_request_error_with_dataclass_status(self, mock_ws_client: MagicMock) -> None:
        """Failed simpleobsws RequestResponse translates cleanly to OBSRequestError."""
        mock_ws_client.call = AsyncMock(return_value=_err_response("Scene not found", code=600))

        with patch(_WS_CLIENT_PATH, return_value=mock_ws_client):
            ctrl = OBSController()
            await ctrl.connect()
            with pytest.raises(OBSRequestError) as exc_info:
                await ctrl.switch_scene("MissingScene")

        assert exc_info.value.code == 600
        assert "Scene not found" in str(exc_info.value)

    async def test_stream_control_and_secret_masking(
        self, mock_ws_client: MagicMock, caplog: pytest.LogCaptureFixture
    ) -> None:
        """set_stream_settings and logs never expose passwords or stream keys."""
        mock_ws_client.call = AsyncMock(
            side_effect=[
                _ok_response({}),
                _ok_response({}),
                _ok_response(
                    {"outputActive": True, "outputTimecode": "00:01:00", "outputBytes": 4096}
                ),
                _ok_response({}),
            ]
        )
        secret_pw = "obs-super-secret-pw"
        secret_key = "live-tango-secret-key-9876"

        with (
            caplog.at_level(logging.DEBUG, logger="stream.obs.controller"),
            patch(_WS_CLIENT_PATH, return_value=mock_ws_client),
        ):
            ctrl = OBSController(password=secret_pw)
            await ctrl.connect()
            await ctrl.set_stream_settings("rtmps://ingest.rtmp.tango.me/", secret_key)
            await ctrl.start_streaming()
            status = await ctrl.get_stream_status()
            await ctrl.stop_streaming()

        assert status.active is True
        assert status.bytes_sent == 4096
        full_log = caplog.text
        assert secret_pw not in full_log
        assert secret_key not in full_log

    def test_enable_websocket_server(self, tmp_path: Path) -> None:
        """enable_websocket_server safely generates and updates obs-websocket config.json."""
        import json

        cfg_file = tmp_path / "config.json"
        written_path, data = OBSController.enable_websocket_server(
            port=4455,
            password="test_obs_password",
            auth_required=True,
            config_path=cfg_file,
        )
        assert written_path == cfg_file
        assert data["server_enabled"] is True
        assert data["server_port"] == 4455
        assert data["server_password"] == "test_obs_password"
        assert data["auth_required"] is True

        # Re-run with new port and verify update preserves password when empty
        _, updated_data = OBSController.enable_websocket_server(
            port=4456,
            password="",
            config_path=cfg_file,
        )
        assert updated_data["server_port"] == 4456
        assert updated_data["server_password"] == "test_obs_password"

        on_disk = json.loads(cfg_file.read_text(encoding="utf-8"))
        assert on_disk["server_port"] == 4456

    def test_import_profile_directory(self, tmp_path: Path) -> None:
        """import_profile_directory copies profile files and enforces overwrite checks."""
        source_dir = tmp_path / "TangoProfile"
        source_dir.mkdir()
        (source_dir / "basic.ini").write_text("[General]\nName=TangoProfile\n", encoding="utf-8")
        (source_dir / "service.json").write_text("{}", encoding="utf-8")

        profiles_base = tmp_path / "obs_profiles"
        dest = OBSController.import_profile_directory(
            source_path=source_dir,
            name="ImportedTango",
            profiles_dir=profiles_base,
        )
        assert dest == profiles_base / "ImportedTango"
        assert (dest / "basic.ini").exists()
        assert (dest / "service.json").exists()

        # Attempt to import duplicate without overwrite should raise FileExistsError
        with pytest.raises(FileExistsError):
            OBSController.import_profile_directory(
                source_path=source_dir,
                name="ImportedTango",
                overwrite=False,
                profiles_dir=profiles_base,
            )

        # With overwrite=True, succeeds
        dest_overwritten = OBSController.import_profile_directory(
            source_path=source_dir,
            name="ImportedTango",
            overwrite=True,
            profiles_dir=profiles_base,
        )
        assert dest_overwritten == dest

    async def test_create_media_source(self, mock_ws_client: MagicMock, tmp_path: Path) -> None:
        """create_media_source dispatches CreateInput with ffmpeg_source settings."""
        mock_ws_client.call = AsyncMock(return_value=_ok_response({}))
        video_file = tmp_path / "sample.mp4"
        video_file.touch()

        with patch(_WS_CLIENT_PATH, return_value=mock_ws_client):
            ctrl = OBSController()
            await ctrl.connect()
            await ctrl.create_media_source(
                scene="Scene_Main",
                name="LocalVideoSource",
                file_path=str(video_file),
                looping=True,
            )

        mock_ws_client.call.assert_awaited_once()
        req = mock_ws_client.call.call_args[0][0]
        assert req.requestType == "CreateInput"
        assert req.requestData["sceneName"] == "Scene_Main"
        assert req.requestData["inputName"] == "LocalVideoSource"
        assert req.requestData["inputKind"] == "ffmpeg_source"
        assert req.requestData["inputSettings"]["looping"] is True
        assert str(video_file.resolve()) in req.requestData["inputSettings"]["local_file"]

    async def test_upsert_source_disambiguates_scene_name_collision(
        self, mock_ws_client: MagicMock
    ) -> None:
        """upsert_source disambiguates input name when a scene has the same name."""
        sent_requests: list[tuple[str, dict[str, Any]]] = []

        async def _fake_call(req: Any) -> Any:
            data = dict(req.requestData) if getattr(req, "requestData", None) else {}
            sent_requests.append((req.requestType, data))
            if req.requestType == "GetSceneList":
                return _ok_response({"scenes": [{"sceneName": "meral21"}]})
            if req.requestType == "GetInputList":
                return _ok_response({"inputs": []})
            return _ok_response({})

        mock_ws_client.call = AsyncMock(side_effect=_fake_call)

        with patch(_WS_CLIENT_PATH, return_value=mock_ws_client):
            ctrl = OBSController()
            await ctrl.connect()
            action = await ctrl.upsert_source(
                scene="meral21",
                name="meral21",
                kind="browser_source",
                settings={"url": "https://example.com"},
                create_scene=True,
                fit=False,
            )

        assert action == "created"
        create_calls = [d for t, d in sent_requests if t == "CreateInput"]
        assert len(create_calls) == 1
        assert create_calls[0]["sceneName"] == "meral21"
        assert create_calls[0]["inputName"] == "meral21_source"

    async def test_upsert_source_updates_and_attaches_to_existing_scene(
        self, mock_ws_client: MagicMock
    ) -> None:
        """upsert_source updates settings and attaches scene item when input exists."""
        sent_requests: list[tuple[str, dict[str, Any]]] = []

        async def _fake_call(req: Any) -> Any:
            data = dict(req.requestData) if getattr(req, "requestData", None) else {}
            sent_requests.append((req.requestType, data))
            if req.requestType == "GetSceneList":
                return _ok_response({"scenes": [{"sceneName": "raghood"}]})
            if req.requestType == "GetInputList":
                return _ok_response(
                    {
                        "inputs": [
                            {
                                "inputName": "raghood_source",
                                "inputKind": "ffmpeg_source",
                                "unversionedInputKind": "ffmpeg_source",
                            }
                        ]
                    }
                )
            if req.requestType == "GetSceneItemList":
                return _ok_response({"sceneItems": []})
            if req.requestType == "CreateSceneItem":
                return _ok_response({"sceneItemId": 7})
            return _ok_response({})

        mock_ws_client.call = AsyncMock(side_effect=_fake_call)

        with patch(_WS_CLIENT_PATH, return_value=mock_ws_client):
            ctrl = OBSController()
            await ctrl.connect()
            action = await ctrl.upsert_source(
                scene="raghood",
                name="raghood",
                kind="ffmpeg_source",
                settings={"local_file": "clip.mp4"},
                create_scene=True,
                fit=False,
            )

        assert action == "updated"
        types = [t for t, _ in sent_requests]
        assert "CreateInput" not in types
        assert "SetInputSettings" in types
        assert "CreateSceneItem" in types

    def test_copy_tree_with_retry_handles_transient_permission_error(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """_copy_tree_with_retry retries on PermissionError without crashing."""
        import shutil

        src = tmp_path / "src_profile"
        dest = tmp_path / "dest_profile"
        src.mkdir()
        dest.mkdir()
        (src / "basic.ini").write_text("[General]\nName=Tango\n", encoding="utf-8")
        (dest / "basic.ini.tmp").write_text("locked", encoding="utf-8")

        real_copy2 = shutil.copy2
        attempts = {"count": 0}

        def _flaky_copy2(s: Any, d: Any, *args: Any, **kwargs: Any) -> Any:
            attempts["count"] += 1
            if attempts["count"] == 1:
                raise PermissionError(32, "Used by another process")
            return real_copy2(s, d, *args, **kwargs)

        monkeypatch.setattr(shutil, "copy2", _flaky_copy2)
        OBSController._copy_tree_with_retry(src, dest, max_retries=3, base_delay=0.01)

        assert attempts["count"] == 2
        assert "Name=Tango" in (dest / "basic.ini").read_text(encoding="utf-8")

    async def test_fit_source_to_canvas_defaults_to_outer_zoom(
        self, mock_ws_client: MagicMock
    ) -> None:
        """fit_source_to_canvas defaults to OBS_BOUNDS_SCALE_OUTER and maps aliases."""
        sent_requests: list[tuple[str, dict[str, Any]]] = []

        async def _fake_call(req: Any) -> Any:
            data = dict(req.requestData) if getattr(req, "requestData", None) else {}
            sent_requests.append((req.requestType, data))
            if req.requestType == "GetVideoSettings":
                return _ok_response({"baseWidth": 720, "baseHeight": 1280})
            if req.requestType == "GetSceneItemList":
                return _ok_response(
                    {"sceneItems": [{"sourceName": "raghood_video", "sceneItemId": 11}]}
                )
            return _ok_response({})

        mock_ws_client.call = AsyncMock(side_effect=_fake_call)

        with patch(_WS_CLIENT_PATH, return_value=mock_ws_client):
            ctrl = OBSController()
            await ctrl.connect()
            await ctrl.fit_source_to_canvas("raghood", "raghood_video")
            await ctrl.fit_source_to_canvas("raghood", "raghood_video", scale_mode="zoom")
            await ctrl.fit_source_to_canvas("raghood", "raghood_video", scale_mode="inner")

        transforms = [
            d["sceneItemTransform"]
            for t, d in sent_requests
            if t == "SetSceneItemTransform"
        ]
        assert len(transforms) == 3
        assert transforms[0]["boundsType"] == "OBS_BOUNDS_SCALE_OUTER"
        assert transforms[0]["boundsWidth"] == 720.0
        assert transforms[0]["boundsHeight"] == 1280.0
        assert transforms[1]["boundsType"] == "OBS_BOUNDS_SCALE_OUTER"
        assert transforms[2]["boundsType"] == "OBS_BOUNDS_SCALE_INNER"

    async def test_get_stream_settings(self, mock_ws_client: MagicMock) -> None:
        """get_stream_settings returns GetStreamServiceSettings payload."""
        mock_ws_client.call = AsyncMock(
            return_value=_ok_response(
                {
                    "streamServiceType": "rtmp_custom",
                    "streamServiceSettings": {"server": "rtmp://live.example/app", "key": "secret"},
                }
            )
        )
        with patch(_WS_CLIENT_PATH, return_value=mock_ws_client):
            ctrl = OBSController()
            await ctrl.connect()
            data = await ctrl.get_stream_settings()
        assert data["streamServiceType"] == "rtmp_custom"
        assert data["streamServiceSettings"]["server"] == "rtmp://live.example/app"
