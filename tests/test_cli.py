"""Tests for the Stream CLI command interface."""

from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from typer.testing import CliRunner

from stream import __version__
from stream.cli.app import app

if TYPE_CHECKING:
    from pathlib import Path

runner = CliRunner()


@pytest.fixture(autouse=True)
def isolated_data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Isolate every CLI test to its own temporary STREAM_DATA_DIR."""
    monkeypatch.setenv("STREAM_DATA_DIR", str(tmp_path))
    return tmp_path


class TestBasicCLI:
    """Tests for top-level commands and stubs."""

    def test_help_shows_commands(self) -> None:
        """stream --help lists main command groups."""
        result = runner.invoke(app, ["--help"])
        assert result.exit_code == 0
        for group in ("config", "obs", "profile", "target", "source", "record", "broadcast"):
            assert group in result.stdout

    def test_version_shows_version(self) -> None:
        """stream version displays current package version."""
        result = runner.invoke(app, ["version"])
        assert result.exit_code == 0
        assert __version__ in result.stdout

    @pytest.mark.parametrize(
        ("args", "phase_text"),
        [
            (["source", "open", "--profile", "demo"], "Phase 2"),
            (["record", "start", "--profile", "demo"], "Phase 2"),
            (["moderation", "status"], "Phase 3"),
            (["broadcast", "start", "--profile", "demo"], "Phase 4"),
            (["scheduler", "start"], "Phase 5"),
            (["schedule", "list"], "Phase 6"),
        ],
    )
    def test_future_command_stubs(self, args: list[str], phase_text: str) -> None:
        """Future-phase command stubs exit cleanly and mention their target phase."""
        result = runner.invoke(app, args)
        normalized = " ".join(result.stdout.split())
        assert result.exit_code == 0
        assert "not yet implemented" in normalized
        assert phase_text in normalized


class TestConfigCLI:
    """Tests for stream config commands."""

    def test_config_show_default(self) -> None:
        """stream config show renders default settings."""
        result = runner.invoke(app, ["config", "show"])
        assert result.exit_code == 0
        assert "obs.host" in result.stdout
        assert "127.0.0.1" in result.stdout

    def test_config_get_and_set(self) -> None:
        """stream config get and set roundtrip values."""
        get_res = runner.invoke(app, ["config", "get", "obs.host"])
        assert get_res.exit_code == 0
        assert "127.0.0.1" in get_res.stdout

        set_res = runner.invoke(app, ["config", "set", "obs.host", "192.168.1.1"])
        assert set_res.exit_code == 0
        assert "192.168.1.1" in set_res.stdout

        verify_res = runner.invoke(app, ["config", "get", "obs.host"])
        assert verify_res.exit_code == 0
        assert "192.168.1.1" in verify_res.stdout

    def test_config_validate(self) -> None:
        """stream config validate succeeds on default config."""
        result = runner.invoke(app, ["config", "validate"])
        assert result.exit_code == 0
        assert "valid" in result.stdout.lower()


class TestProfileAndTargetCLI:
    """Tests for stream profile and stream target commands."""

    def test_profile_crud_lifecycle(self) -> None:
        """Create, list, show, disable, enable, edit, and delete a profile."""
        create_res = runner.invoke(
            app,
            [
                "profile",
                "create",
                "tango-main",
                "--platform",
                "tango",
                "--url",
                "https://example.com/stream",
                "--priority",
                "1",
                "--target",
                "tango-primary",
                "--scene",
                "Scene_Tango",
            ],
        )
        assert create_res.exit_code == 0

        list_res = runner.invoke(app, ["profile", "list"])
        assert list_res.exit_code == 0
        assert "tango-main" in list_res.stdout

        show_res = runner.invoke(app, ["profile", "show", "tango-main"])
        assert show_res.exit_code == 0
        assert "https://example.com/stream" in show_res.stdout

        disable_res = runner.invoke(app, ["profile", "disable", "tango-main"])
        assert disable_res.exit_code == 0

        enable_res = runner.invoke(app, ["profile", "enable", "tango-main"])
        assert enable_res.exit_code == 0

        edit_res = runner.invoke(app, ["profile", "edit", "tango-main", "--priority", "5"])
        assert edit_res.exit_code == 0

        del_res = runner.invoke(app, ["profile", "delete", "tango-main", "--yes"])
        assert del_res.exit_code == 0

    def test_target_crud_and_masked_key(self) -> None:
        """Create target, set key securely, verify key is masked in show/list, delete."""
        create_res = runner.invoke(
            app,
            [
                "target",
                "create",
                "tango-primary",
                "--server",
                "rtmps://ingest.rtmp.tango.me/",
            ],
        )
        assert create_res.exit_code == 0

        key_res = runner.invoke(
            app,
            ["target", "set-key", "tango-primary"],
            input="my_super_secret_key_4321\n",
        )
        assert key_res.exit_code == 0
        assert "my_super_secret_key_4321" not in key_res.stdout
        assert "4321" in key_res.stdout

        show_res = runner.invoke(app, ["target", "show", "tango-primary"])
        assert show_res.exit_code == 0
        assert "my_super_secret_key_4321" not in show_res.stdout
        assert "4321" in show_res.stdout

        del_res = runner.invoke(app, ["target", "delete", "tango-primary", "--yes"])
        assert del_res.exit_code == 0


class TestOBSCLI:
    """Tests for stream obs commands with mocked OBSController."""

    def test_obs_test_and_scenes(self) -> None:
        """stream obs test and scenes work against mocked OBSController."""
        from stream.models import OBSConnectionStatus

        mock_ctrl = MagicMock()
        mock_ctrl.connect = AsyncMock()
        mock_ctrl.disconnect = AsyncMock()
        mock_ctrl.test_connection = AsyncMock(
            return_value=OBSConnectionStatus(
                connected=True,
                obs_version="30.2.0",
                websocket_version="5.5.0",
                platform="ubuntu",
                available_requests=50,
            )
        )
        mock_ctrl.list_scenes = AsyncMock(return_value=[{"sceneName": "Scene_A"}])
        mock_ctrl.get_current_scene = AsyncMock(return_value="Scene_A")
        mock_ctrl.get_current_profile = AsyncMock(return_value="TangoProfile")

        with patch("stream.cli.obs_cmd._create_controller", return_value=mock_ctrl):
            res_test = runner.invoke(app, ["obs", "test"])
            assert res_test.exit_code == 0
            assert "30.2.0" in res_test.stdout

            res_scenes = runner.invoke(app, ["obs", "scenes"])
            assert res_scenes.exit_code == 0
            assert "Scene_A" in res_scenes.stdout

    def test_status_and_setup_commands(self, tmp_path: Path) -> None:
        """stream setup and stream status execute cleanly with mocked OBS."""
        from stream.obs.exceptions import OBSConnectionError

        setup_res = runner.invoke(
            app,
            ["setup"],
            input="127.0.0.1\n4455\ny\nmy_obs_password\nn\n",
        )
        assert setup_res.exit_code == 0
        assert (tmp_path / "config" / "config.toml").exists()
        assert (tmp_path / "database" / "stream.db").exists()

        mock_ctrl = MagicMock()
        mock_ctrl.connect = AsyncMock(side_effect=OBSConnectionError("not running"))
        mock_ctrl.disconnect = AsyncMock()
        with patch("stream.cli.app.OBSController", return_value=mock_ctrl):
            status_res = runner.invoke(app, ["status"])
        assert status_res.exit_code == 0
        assert "Stream CLI Status" in status_res.stdout
        assert "Unreachable" in status_res.stdout

    def test_obs_enable_server_command(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """stream obs enable-server creates/updates config.json and syncs stream-cli."""
        from stream.obs.controller import OBSController

        obs_cfg_file = tmp_path / "obs_config.json"
        monkeypatch.setattr(
            OBSController,
            "_default_obs_websocket_config_path",
            staticmethod(lambda: obs_cfg_file),
        )

        res = runner.invoke(
            app,
            ["obs", "enable-server", "--port", "4477", "--password", "supersecret123"],
        )
        assert res.exit_code == 0
        assert "OBS Studio WebSocket Server Configured" in res.stdout
        assert obs_cfg_file.exists()

    def test_obs_import_profile_command(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """stream obs import-profile copies profile to OBS profile folder."""
        from stream.obs.controller import OBSController

        fake_source = tmp_path / "TangoProfile"
        fake_source.mkdir()
        (fake_source / "basic.ini").write_text("[General]\n", encoding="utf-8")

        fake_profiles_dir = tmp_path / "obs_profiles"
        monkeypatch.setattr(
            OBSController,
            "get_obs_profiles_dir",
            staticmethod(lambda: fake_profiles_dir),
        )

        res = runner.invoke(
            app,
            ["obs", "import-profile", str(fake_source), "--name", "ImportedTango", "--no-switch"],
        )
        assert res.exit_code == 0
        assert "imported profile" in res.stdout
        assert (fake_profiles_dir / "ImportedTango" / "basic.ini").exists()

    def test_obs_add_and_remove_source_command(self) -> None:
        """stream obs add-source and remove-source dispatch to OBSController."""
        mock_ctrl = MagicMock()
        mock_ctrl.connect = AsyncMock()
        mock_ctrl.disconnect = AsyncMock()
        mock_ctrl.create_media_source = AsyncMock()
        mock_ctrl.create_browser_source = AsyncMock()
        mock_ctrl.remove_input = AsyncMock()
        mock_ctrl.upsert_source = AsyncMock(return_value="added")
        mock_ctrl.get_video_settings = AsyncMock(
            return_value={"baseWidth": 1920, "baseHeight": 1080}
        )
        mock_ctrl.list_inputs = AsyncMock(
            return_value=[
                {
                    "inputName": "TestVideo",
                    "inputKind": "ffmpeg_source",
                    "unversionedInputKind": "ffmpeg_source",
                }
            ]
        )

        with patch("stream.cli.obs_cmd._create_controller", return_value=mock_ctrl):
            res_media = runner.invoke(
                app,
                [
                    "obs",
                    "add-source",
                    "--scene",
                    "MainScene",
                    "--name",
                    "TestVideo",
                    "--type",
                    "file",
                    "--target",
                    "C:/videos/clip.mp4",
                ],
            )
            assert res_media.exit_code == 0
            assert "file source" in res_media.stdout
            mock_ctrl.upsert_source.assert_awaited_once()

            mock_ctrl.upsert_source.reset_mock()
            res_browser = runner.invoke(
                app,
                [
                    "obs",
                    "add-source",
                    "--scene",
                    "MainScene",
                    "--name",
                    "WebLivestream",
                    "--type",
                    "browser",
                    "--target",
                    "https://example.com/live",
                ],
            )
            assert res_browser.exit_code == 0
            assert "browser source" in res_browser.stdout
            mock_ctrl.upsert_source.assert_awaited_once()

            mock_ctrl.upsert_source.reset_mock()
            res_same_name = runner.invoke(
                app,
                [
                    "obs",
                    "add-source",
                    "--scene",
                    "meral21",
                    "--name",
                    "meral21",
                    "--type",
                    "browser",
                    "--target",
                    "https://ar.stripchat.com/meral21",
                ],
            )
            assert res_same_name.exit_code == 0
            assert "meral21_source" in res_same_name.stdout
            assert mock_ctrl.upsert_source.call_args.kwargs["name"] == "meral21_source"

            mock_ctrl.upsert_source.reset_mock()
            res_default_name = runner.invoke(
                app,
                [
                    "obs",
                    "add-source",
                    "--scene",
                    "raghood",
                    "--type",
                    "file",
                    "--target",
                    "E:/My Projects/raghood.mp4",
                ],
            )
            assert res_default_name.exit_code == 0
            assert "raghood_file" in res_default_name.stdout
            assert mock_ctrl.upsert_source.call_args.kwargs["name"] == "raghood_file"

            res_inputs = runner.invoke(app, ["obs", "inputs"])
            assert res_inputs.exit_code == 0
            assert "TestVideo" in res_inputs.stdout

            res_del = runner.invoke(app, ["obs", "remove-source", "TestVideo"])
            assert res_del.exit_code == 0
            assert "Removed OBS source" in res_del.stdout
            mock_ctrl.remove_input.assert_awaited_once_with("TestVideo")

    def test_profile_create_with_file_source(self) -> None:
        """stream profile create accepts --file for local media files."""
        res = runner.invoke(
            app,
            [
                "profile",
                "create",
                "local-video-profile",
                "--platform",
                "file",
                "--file",
                "D:/videos/promo.mp4",
                "--priority",
                "2",
            ],
        )
        assert res.exit_code == 0
        assert "Created profile" in res.stdout

        show_res = runner.invoke(app, ["profile", "show", "local-video-profile"])
        assert show_res.exit_code == 0
        assert "D:/videos/promo.mp4" in show_res.stdout

    def test_obs_add_source_platform_clean_css_injection(self) -> None:
        """add-source auto-detects Stripchat/Tango CSS and honors --no-clean / --css."""
        mock_ctrl = MagicMock()
        mock_ctrl.connect = AsyncMock()
        mock_ctrl.disconnect = AsyncMock()
        mock_ctrl.upsert_source = AsyncMock(return_value="created")
        mock_ctrl.get_video_settings = AsyncMock(
            return_value={"baseWidth": 1920, "baseHeight": 1080}
        )

        with patch("stream.cli.obs_cmd._create_controller", return_value=mock_ctrl):
            res_sc = runner.invoke(
                app,
                [
                    "obs",
                    "add-source",
                    "--scene",
                    "meral21",
                    "--type",
                    "browser",
                    "--target",
                    "https://ar.stripchat.com/meral21",
                    "--css",
                    "body { opacity: 0.9; }",
                ],
            )
            assert res_sc.exit_code == 0
            assert "Stripchat" in res_sc.stdout
            sc_settings = mock_ctrl.upsert_source.call_args.kwargs["settings"]
            assert sc_settings["width"] == 1920
            assert sc_settings["height"] == 1080
            assert sc_settings["fps"] == 30
            assert "visitors-agreement-modal" in sc_settings["css"]
            assert "body { opacity: 0.9; }" in sc_settings["css"]

            mock_ctrl.upsert_source.reset_mock()
            res_tango = runner.invoke(
                app,
                [
                    "obs",
                    "add-source",
                    "--scene",
                    "carmela",
                    "--type",
                    "browser",
                    "--target",
                    "https://www.tango.me/stream/Ey_DPAJ6t7g2piZ5SjRTIQ",
                ],
            )
            assert res_tango.exit_code == 0
            assert "Tango" in res_tango.stdout
            tango_settings = mock_ctrl.upsert_source.call_args.kwargs["settings"]
            assert tango_settings["width"] == 720
            assert tango_settings["height"] == 1280
            assert '[data-testid="content-stream"]' in tango_settings["css"]

            mock_ctrl.upsert_source.reset_mock()
            res_no_clean = runner.invoke(
                app,
                [
                    "obs",
                    "add-source",
                    "--scene",
                    "meral21",
                    "--type",
                    "browser",
                    "--target",
                    "https://ar.stripchat.com/meral21",
                    "--no-clean",
                ],
            )
            assert res_no_clean.exit_code == 0
            no_clean_settings = mock_ctrl.upsert_source.call_args.kwargs["settings"]
            assert no_clean_settings["css"] == ""

    def test_obs_add_source_executes_cdp_js_when_port_given(self) -> None:
        """add-source invokes OBSCDPClient.inject_on_url when --cdp-port is provided."""
        mock_ctrl = MagicMock()
        mock_ctrl.connect = AsyncMock()
        mock_ctrl.disconnect = AsyncMock()
        mock_ctrl.upsert_source = AsyncMock(return_value="created")

        mock_cdp = MagicMock()
        mock_cdp.inject_on_url = AsyncMock(
            return_value={"acceptedClick": True, "nativeWidth": 1920, "nativeHeight": 1080}
        )

        with (
            patch("stream.cli.obs_cmd._create_controller", return_value=mock_ctrl),
            patch("stream.obs.cdp.OBSCDPClient", return_value=mock_cdp),
        ):
            res = runner.invoke(
                app,
                [
                    "obs",
                    "add-source",
                    "--scene",
                    "meral21",
                    "--type",
                    "browser",
                    "--target",
                    "https://ar.stripchat.com/meral21",
                    "--cdp-port",
                    "9222",
                ],
            )
        assert res.exit_code == 0
        assert "age gate clicked" in res.stdout
        assert "1920x1080" in res.stdout
        mock_cdp.inject_on_url.assert_awaited_once()

    def test_obs_measure_source_and_launch_commands(self, tmp_path: Path) -> None:
        """stream obs measure-source and launch dispatch cleanly."""
        mock_ctrl = MagicMock()
        mock_ctrl.connect = AsyncMock()
        mock_ctrl.disconnect = AsyncMock()
        mock_ctrl.get_input_settings = AsyncMock(
            return_value={
                "inputKind": "browser_source",
                "inputSettings": {"url": "https://www.tango.me/stream/Ey_DPAJ6t7g2piZ5SjRTIQ"},
            }
        )
        mock_cdp = MagicMock()
        mock_cdp.inject_on_url = AsyncMock(
            return_value={
                "platform": "tango",
                "url": "https://www.tango.me/stream/Ey_DPAJ6t7g2piZ5SjRTIQ",
                "classification": "CANVAS RENDERING: VIDEO ELEMENTS NOT SUFFICIENT",
                "otherTangoCanvases": 0,
                "primary": {
                    "nativeResolution": "720x1280",
                    "displayWidth": 720,
                    "displayHeight": 1280,
                    "aspectRatio": 0.56,
                },
            }
        )

        with (
            patch("stream.cli.obs_cmd._create_controller", return_value=mock_ctrl),
            patch("stream.obs.cdp.OBSCDPClient", return_value=mock_cdp),
        ):
            res_measure = runner.invoke(
                app,
                ["obs", "measure-source", "carmela_browser", "--cdp-port", "9222"],
            )
        assert res_measure.exit_code == 0
        assert "720x1280" in res_measure.stdout
        assert "CANVAS RENDERING" in res_measure.stdout

        fake_obs = tmp_path / "obs64.exe"
        fake_obs.write_text("exe", encoding="utf-8")
        fake_proc = MagicMock(pid=9988)
        with patch(
            "stream.obs.cdp.launch_obs_process",
            return_value=(fake_proc, [str(fake_obs), "--remote-debugging-port=9222"]),
        ):
            res_launch = runner.invoke(
                app,
                [
                    "obs",
                    "launch",
                    "--obs-path",
                    str(fake_obs),
                    "--cdp-port",
                    "9222",
                    "--no-wait",
                ],
            )
        assert res_launch.exit_code == 0
        assert "9988" in res_launch.stdout

    def test_obs_add_source_scale_mode_controls_cover_vs_contain(self) -> None:
        """add-source uses scale_mode=outer (object-fit: cover) by default and inner=contain."""
        mock_ctrl = MagicMock()
        mock_ctrl.connect = AsyncMock()
        mock_ctrl.disconnect = AsyncMock()
        mock_ctrl.upsert_source = AsyncMock(return_value="created")

        with patch("stream.cli.obs_cmd._create_controller", return_value=mock_ctrl):
            res_default = runner.invoke(
                app,
                [
                    "obs",
                    "add-source",
                    "--scene",
                    "nani",
                    "--name",
                    "nani_browser",
                    "--type",
                    "browser",
                    "--target",
                    "https://ar.stripchat.com/nani",
                ],
            )
            assert res_default.exit_code == 0
            assert mock_ctrl.upsert_source.call_args.kwargs["scale_mode"] == "outer"
            css_outer = mock_ctrl.upsert_source.call_args.kwargs["settings"]["css"]
            assert "object-fit: cover" in css_outer

            mock_ctrl.upsert_source.reset_mock()
            res_inner = runner.invoke(
                app,
                [
                    "obs",
                    "add-source",
                    "--scene",
                    "nani",
                    "--name",
                    "nani_browser",
                    "--type",
                    "browser",
                    "--target",
                    "https://ar.stripchat.com/nani",
                    "--scale-mode",
                    "inner",
                ],
            )
            assert res_inner.exit_code == 0
            assert mock_ctrl.upsert_source.call_args.kwargs["scale_mode"] == "inner"
            css_inner = mock_ctrl.upsert_source.call_args.kwargs["settings"]["css"]
            assert "object-fit: contain" in css_inner

    def test_obs_set_stream_start_stream_and_stop_stream(self) -> None:
        """Per-scene target key application, stream-info, start-stream, and stop-stream work."""
        from stream.models import OBSStreamStatus

        # Create two distinct broadcast targets + keys + one stream profile
        assert (
            runner.invoke(
                app,
                ["target", "create", "raghood-target", "--server", "rtmps://ingest.tango.me/rag"],
            ).exit_code
            == 0
        )
        assert (
            runner.invoke(
                app, ["target", "set-key", "raghood-target"], input="raghood_key_9876\n"
            ).exit_code
            == 0
        )
        assert (
            runner.invoke(
                app,
                [
                    "profile",
                    "create",
                    "raghood-vip",
                    "--platform",
                    "file",
                    "--file",
                    "E:/My Projects/raghood.mp4",
                    "--scene",
                    "raghood",
                    "--obs-profile",
                    "TangoProfile",
                    "--target",
                    "raghood-target",
                ],
            ).exit_code
            == 0
        )

        mock_ctrl = MagicMock()
        mock_ctrl.connect = AsyncMock()
        mock_ctrl.disconnect = AsyncMock()
        mock_ctrl.switch_profile = AsyncMock()
        mock_ctrl.switch_scene = AsyncMock()
        mock_ctrl.set_stream_settings = AsyncMock()
        mock_ctrl.start_streaming = AsyncMock()
        mock_ctrl.stop_streaming = AsyncMock()
        mock_ctrl.get_current_profile = AsyncMock(return_value="TangoProfile")
        mock_ctrl.get_current_scene = AsyncMock(return_value="raghood")
        mock_ctrl.get_stream_settings = AsyncMock(
            return_value={
                "streamServiceType": "rtmp_custom",
                "streamServiceSettings": {
                    "server": "rtmps://ingest.tango.me/rag",
                    "key": "raghood_key_9876",
                },
            }
        )
        mock_ctrl.get_stream_status = AsyncMock(
            return_value=OBSStreamStatus(active=False, time_code="00:00:00")
        )

        with patch("stream.cli.obs_cmd._create_controller", return_value=mock_ctrl):
            res_set = runner.invoke(
                app,
                [
                    "obs",
                    "set-stream",
                    "--target",
                    "raghood-target",
                    "--obs-profile",
                    "TangoProfile",
                ],
            )
            assert res_set.exit_code == 0
            assert "raghood_key_9876" not in res_set.stdout
            assert "r**************6" in res_set.stdout
            mock_ctrl.switch_profile.assert_awaited_with("TangoProfile")
            mock_ctrl.set_stream_settings.assert_awaited_with(
                "rtmps://ingest.tango.me/rag", "raghood_key_9876"
            )

            res_info = runner.invoke(app, ["obs", "stream-info"])
            assert res_info.exit_code == 0
            assert "raghood_key_9876" not in res_info.stdout
            assert "r**************6" in res_info.stdout

            mock_ctrl.switch_profile.reset_mock()
            mock_ctrl.set_stream_settings.reset_mock()
            res_start = runner.invoke(
                app, ["obs", "start-stream", "--stream-profile", "raghood-vip"]
            )
            assert res_start.exit_code == 0
            assert "raghood_key_9876" not in res_start.stdout
            assert "Started OBS streaming" in res_start.stdout
            mock_ctrl.switch_profile.assert_awaited_once_with("TangoProfile")
            mock_ctrl.switch_scene.assert_awaited_once_with("raghood")
            mock_ctrl.set_stream_settings.assert_awaited_once_with(
                "rtmps://ingest.tango.me/rag", "raghood_key_9876"
            )
            mock_ctrl.start_streaming.assert_awaited_once()

            mock_ctrl.get_stream_status = AsyncMock(
                return_value=OBSStreamStatus(active=True, time_code="00:01:05")
            )
            res_stop = runner.invoke(app, ["obs", "stop-stream"])
            assert res_stop.exit_code == 0
            assert "Stopped OBS streaming" in res_stop.stdout
            mock_ctrl.stop_streaming.assert_awaited_once()
