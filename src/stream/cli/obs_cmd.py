"""CLI commands for OBS Studio WebSocket v5 control."""

from __future__ import annotations

from pathlib import Path  # noqa: TC003
from typing import Any

import typer
from rich.panel import Panel
from rich.table import Table

from stream.cli.helpers import (
    console,
    get_config_manager,
    get_secrets_manager,
    print_error,
    print_success,
    print_warning,
    run_async,
)
from stream.obs.controller import OBSController, _mask
from stream.obs.exceptions import OBSConnectionError, OBSError

obs_app = typer.Typer(no_args_is_help=True)


def _resolve_cdp_port(cdp_port: int) -> int:
    """Return explicit *cdp_port* if > 0, else configured ``obs.cdp_port``."""
    if cdp_port > 0:
        return cdp_port
    return int(get_config_manager().get_config().obs.cdp_port)


def _create_controller() -> OBSController:
    """Instantiate an ``OBSController`` from saved config and secrets."""
    cfg = get_config_manager().get_config()
    secrets = get_secrets_manager()
    password = secrets.get_secret(cfg.obs.password_ref) or ""
    return OBSController(
        host=cfg.obs.host,
        port=cfg.obs.port,
        password=password,
        reconnect_interval=cfg.obs.reconnect_interval,
    )


@obs_app.command("test")
def obs_test() -> None:
    """Test connection to OBS Studio."""

    async def _run() -> None:
        controller = _create_controller()
        try:
            await controller.connect()
            status = await controller.test_connection()
            scenes = await controller.list_scenes()
            current_profile = await controller.get_current_profile()
        finally:
            await controller.disconnect()

        if not status.connected:
            print_error("Connected to WebSocket, but OBS version check failed.")
            raise typer.Exit(code=1)

        print_success(f"Connected to OBS Studio {status.obs_version}")
        print_success(f"WebSocket v{status.websocket_version} ({status.platform})")
        print_success(f"Active profile: {current_profile or '(none)'}")
        print_success(f"{len(scenes)} scene(s) available")

    try:
        run_async(_run())
    except OBSError as exc:
        print_error(str(exc), title="OBS Connection Failed")
        raise typer.Exit(code=1) from exc


@obs_app.command("connect")
def obs_connect() -> None:
    """Verify WebSocket connection to OBS Studio."""

    async def _run() -> None:
        controller = _create_controller()
        try:
            await controller.connect()
            status = await controller.test_connection()
        finally:
            await controller.disconnect()

        print_success(
            f"OBS WebSocket handshake succeeded (OBS {status.obs_version}, "
            f"{status.available_requests} requests supported)."
        )

    try:
        run_async(_run())
    except OBSError as exc:
        print_error(str(exc), title="OBS Connection Failed")
        raise typer.Exit(code=1) from exc


@obs_app.command("status")
def obs_status() -> None:
    """Show OBS Studio status and statistics."""

    async def _run() -> None:
        controller = _create_controller()
        try:
            await controller.connect()
            conn_status = await controller.test_connection()
            stats = await controller.get_stats()
            stream_status = await controller.get_stream_status()
            rec_status = await controller.get_record_status()
            scene = await controller.get_current_scene()
            profile = await controller.get_current_profile()
        finally:
            await controller.disconnect()

        table = Table(show_header=False, box=None, padding=(0, 2))
        table.add_column("Metric", style="cyan")
        table.add_column("Value", style="white")

        table.add_row("OBS Version", conn_status.obs_version or "Unknown")
        table.add_row("WebSocket", f"v{conn_status.websocket_version}")
        table.add_row("Active Profile", profile or "(none)")
        table.add_row("Active Scene", scene or "(none)")
        table.add_row(
            "Streaming",
            f"[green]Active[/green] ({stream_status.time_code})"
            if stream_status.active
            else "[dim]Stopped[/dim]",
        )
        table.add_row(
            "Recording",
            "[green]Active[/green]"
            if rec_status.get("outputActive")
            else "[dim]Stopped[/dim]",
        )
        table.add_row("CPU Usage", f"{stats.cpu_usage:.1f}%")
        table.add_row("Memory Usage", f"{stats.memory_usage:.1f} MB")
        table.add_row("Active FPS", f"{stats.active_fps:.2f}")
        table.add_row(
            "Skipped Output Frames",
            f"{stats.output_skipped_frames} / {stats.output_total_frames}",
        )

        console.print(Panel(table, title="OBS Studio Status", border_style="blue"))

    try:
        run_async(_run())
    except OBSError as exc:
        print_error(str(exc), title="OBS Error")
        raise typer.Exit(code=1) from exc


@obs_app.command("profiles")
def obs_profiles() -> None:
    """List OBS profiles."""

    async def _run() -> None:
        controller = _create_controller()
        try:
            await controller.connect()
            profiles = await controller.list_profiles()
            current = await controller.get_current_profile()
        finally:
            await controller.disconnect()

        table = Table(title="OBS Profiles")
        table.add_column("Active", width=6, justify="center")
        table.add_column("Profile Name", style="cyan")

        for name in profiles:
            marker = "[green]*[/green]" if name == current else ""
            table.add_row(marker, name)

        console.print(table)

    try:
        run_async(_run())
    except OBSError as exc:
        print_error(str(exc), title="OBS Error")
        raise typer.Exit(code=1) from exc


@obs_app.command("scenes")
def obs_scenes() -> None:
    """List OBS scenes."""

    async def _run() -> None:
        controller = _create_controller()
        try:
            await controller.connect()
            scenes = await controller.list_scenes()
            current = await controller.get_current_scene()
        finally:
            await controller.disconnect()

        table = Table(title="OBS Scenes")
        table.add_column("Active", width=6, justify="center")
        table.add_column("Scene Name", style="cyan")

        for scene in scenes:
            name = str(scene.get("sceneName", ""))
            marker = "[green]*[/green]" if name == current else ""
            table.add_row(marker, name)

        console.print(table)

    try:
        run_async(_run())
    except OBSError as exc:
        print_error(str(exc), title="OBS Error")
        raise typer.Exit(code=1) from exc


@obs_app.command("switch-scene")
def obs_switch_scene(
    name: str = typer.Argument(..., help="Target scene name"),
) -> None:
    """Switch the active OBS scene."""

    async def _run() -> None:
        controller = _create_controller()
        try:
            await controller.connect()
            await controller.switch_scene(name)
        finally:
            await controller.disconnect()

    try:
        run_async(_run())
        print_success(f"Switched OBS scene to '{name}'")
    except OBSError as exc:
        print_error(str(exc), title="OBS Error")
        raise typer.Exit(code=1) from exc


@obs_app.command("switch-profile")
def obs_switch_profile(
    name: str = typer.Argument(..., help="Target profile name"),
) -> None:
    """Switch the active OBS profile."""

    async def _run() -> None:
        controller = _create_controller()
        try:
            await controller.connect()
            await controller.switch_profile(name)
        finally:
            await controller.disconnect()

    try:
        run_async(_run())
        print_success(f"Switched OBS profile to '{name}'")
    except OBSError as exc:
        print_error(str(exc), title="OBS Error")
        raise typer.Exit(code=1) from exc


def _sync_stream_cli_ws(
    *,
    port: int,
    password: str | None,
    auth_required: bool,
    host: str | None = None,
) -> tuple[str, int]:
    """Persist discovered/configured OBS WebSocket settings into stream-cli config."""
    cfg_mgr = get_config_manager()
    current_cfg = cfg_mgr.get_config()
    resolved_host = host if host is not None else current_cfg.obs.host
    if host is not None:
        cfg_mgr.set("obs.host", resolved_host)
    cfg_mgr.set("obs.port", port)

    secrets = get_secrets_manager()
    if auth_required and password:
        secrets.set_secret(current_cfg.obs.password_ref, password)
    elif not auth_required:
        secrets.delete_secret(current_cfg.obs.password_ref)
    return resolved_host, port


def _render_ws_table(
    cfg_path: Path,
    data: dict[str, Any],
    *,
    show_password: bool = False,
    synced: bool = False,
    synced_host: str = "",
) -> Table:
    """Build a display table summarizing OBS WebSocket configuration."""
    enabled = bool(data.get("server_enabled", False))
    port = data.get("server_port", 4455)
    auth_req = bool(data.get("auth_required", True))
    pw = str(data.get("server_password") or "")

    table = Table(show_header=False, box=None, padding=(0, 2))
    table.add_column("Key", style="cyan")
    table.add_column("Value", style="white")
    table.add_row("OBS Config File", str(cfg_path))
    table.add_row(
        "Server Enabled",
        "[green]true[/green]" if enabled else "[red]false (disabled)[/red]",
    )
    table.add_row("Server Port", str(port))
    table.add_row(
        "Auth Required",
        "[green]yes[/green]" if auth_req else "[yellow]no[/yellow]",
    )
    if pw:
        pw_display = (
            pw if show_password
            else f"{_mask(pw)} [dim](use --show-password to reveal)[/dim]"
        )
        table.add_row("Server Password", pw_display)
    else:
        table.add_row("Server Password", "[dim](none)[/dim]")
    if synced:
        table.add_row("Stream CLI Synced", f"[green]yes[/green] ({synced_host}:{port})")
    return table


@obs_app.command("server-info")
def obs_server_info(
    show_password: bool = typer.Option(
        False, "--show-password", help="Display WebSocket password in plain text"
    ),
    sync: bool = typer.Option(
        False,
        "--sync",
        help="Automatically sync discovered OBS port and password into stream-cli",
    ),
    host: str = typer.Option(
        "127.0.0.1",
        "--host",
        help="OBS host address saved into stream-cli when --sync is used",
    ),
) -> None:
    """Inspect local OBS WebSocket server port/password without opening OBS GUI."""
    cfg_path, data = OBSController.read_websocket_config()
    if not data:
        print_error(
            f"No OBS WebSocket config found at {cfg_path}. "
            "Run 'stream obs enable-server' to create and enable it automatically.",
            title="OBS WebSocket Config Missing",
        )
        raise typer.Exit(code=1)

    synced_host = ""
    if sync:
        port_val = int(data.get("server_port") or 4455)
        auth_req = bool(data.get("auth_required", True))
        pw_val = str(data.get("server_password") or "")
        synced_host, _ = _sync_stream_cli_ws(
            port=port_val,
            password=pw_val,
            auth_required=auth_req,
            host=host,
        )

    table = _render_ws_table(
        cfg_path,
        data,
        show_password=show_password,
        synced=sync,
        synced_host=synced_host,
    )
    console.print(Panel(
        table,
        title="OBS WebSocket Server Settings (On Disk)",
        border_style="blue",
    ))


@obs_app.command("enable-server")
def obs_enable_server(
    port: int | None = typer.Option(
        None,
        "--port",
        "-p",
        help="WebSocket server port (defaults to existing OBS port or 4455)",
    ),
    password: str | None = typer.Option(
        None,
        "--password",
        help="WebSocket password (defaults to existing OBS password or auto-generated)",
    ),
    no_auth: bool = typer.Option(False, "--no-auth", help="Disable password authentication"),
    host: str | None = typer.Option(
        None,
        "--host",
        help="Host to save in stream-cli when syncing (defaults to 127.0.0.1 with --local)",
    ),
    local: bool = typer.Option(
        True,
        "--local/--keep-host",
        help="Set stream-cli obs.host to 127.0.0.1 when syncing local OBS config",
    ),
    show_password: bool = typer.Option(
        False, "--show-password", help="Reveal plain-text WebSocket password in output"
    ),
    sync_config: bool = typer.Option(
        True,
        "--sync-config/--no-sync-config",
        help="Sync host/port/password to stream-cli configuration",
    ),
) -> None:
    """Enable OBS WebSocket v5 server on disk and sync stream-cli automatically."""
    try:
        _, before_data = OBSController.read_websocket_config()
        had_password = bool(before_data.get("server_password"))

        cfg_path, data = OBSController.enable_websocket_server(
            port=port,
            password=password,
            auth_required=False if no_auth else None,
        )
        generated_pw = not no_auth and password is None and not had_password and bool(
            data.get("server_password")
        )

        synced_host = ""
        if sync_config:
            target_host = host if host is not None else ("127.0.0.1" if local else None)
            synced_host, _ = _sync_stream_cli_ws(
                port=int(data["server_port"]),
                password=str(data.get("server_password") or ""),
                auth_required=bool(data.get("auth_required", True)),
                host=target_host,
            )

        info_table = _render_ws_table(
            cfg_path,
            data,
            show_password=show_password or generated_pw,
            synced=sync_config,
            synced_host=synced_host,
        )
        console.print(
            Panel(
                info_table,
                title="OBS Studio WebSocket Server Configured",
                subtitle="Restart OBS Studio if already running with different port/password",
                border_style="green",
            )
        )
    except Exception as exc:
        print_error(str(exc), title="Failed to Configure OBS WebSocket")
        raise typer.Exit(code=1) from exc


@obs_app.command("create-profile")
def obs_create_profile(
    name: str = typer.Argument(..., help="New profile name"),
    width: int | None = typer.Option(None, "--width", help="Canvas width in pixels"),
    height: int | None = typer.Option(None, "--height", help="Canvas height in pixels"),
    fps: int = typer.Option(30, "--fps", help="Target frames per second"),
    switch: bool = typer.Option(
        True, "--switch/--no-switch", help="Keep the new profile active after creation"
    ),
    overwrite: bool = typer.Option(
        False, "--overwrite", help="Overwrite if profile exists on disk when OBS is offline"
    ),
) -> None:
    """Create a new OBS Studio profile (online via WebSocket or offline on disk)."""

    async def _run_online() -> bool:
        controller = _create_controller()
        try:
            await controller.connect()
        except OBSConnectionError:
            return False

        try:
            prev_profile = await controller.get_current_profile()
            profiles = await controller.list_profiles()
            if name in profiles:
                if switch and prev_profile != name:
                    await controller.switch_profile(name)
            else:
                await controller.create_profile(name)

            if width and height:
                await controller.set_video_settings(
                    base_width=width,
                    base_height=height,
                    output_width=width,
                    output_height=height,
                    fps_numerator=fps,
                )

            if not switch and prev_profile and prev_profile != name:
                await controller.switch_profile(prev_profile)
        finally:
            await controller.disconnect()
        return True

    try:
        used_online = run_async(_run_online())
        if used_online:
            state_msg = "and activated " if switch else ""
            print_success(f"Created {state_msg}OBS profile '[cyan]{name}[/cyan]' via WebSocket")
        else:
            dest = OBSController.create_profile_offline(
                name=name,
                overwrite=overwrite,
                width=width or 1920,
                height=height or 1080,
                fps=fps,
            )
            print_success(
                f"OBS is offline; created profile '[cyan]{name}[/cyan]'"
                f" on disk at [dim]{dest}[/dim]"
            )
    except (OBSError, FileExistsError, ValueError) as exc:
        print_error(str(exc), title="Profile Creation Failed")
        raise typer.Exit(code=1) from exc


@obs_app.command("import-profile")
def obs_import_profile(
    source_path: Path = typer.Argument(
        ..., help="Path to profile directory (e.g. D:\\Downloads\\TangoProfile)"
    ),
    name: str = typer.Option(
        "", "--name", "-n", help="Name for imported profile (defaults to folder name)"
    ),
    switch: bool = typer.Option(
        True, "--switch/--no-switch", help="Switch to imported profile immediately"
    ),
    overwrite: bool = typer.Option(
        False, "--overwrite", help="Overwrite if profile already exists in OBS"
    ),
) -> None:
    """Import an existing OBS Studio profile directory (live if OBS is running, or offline)."""

    async def _run_online() -> tuple[Path, str] | None:
        controller = _create_controller()
        try:
            await controller.connect()
        except OBSConnectionError:
            return None
        try:
            return await controller.import_and_activate_profile(
                source_path=source_path,
                name=name,
                overwrite=overwrite,
                switch=switch,
            )
        finally:
            await controller.disconnect()

    try:
        online_result = run_async(_run_online())
        if online_result is not None:
            dest_path, profile_name = online_result
            print_success(
                f"Imported OBS profile '[cyan]{profile_name}[/cyan]' into [dim]{dest_path}[/dim]"
            )
            if switch:
                print_success(f"Activated OBS profile '[cyan]{profile_name}[/cyan]' live in OBS")
        else:
            dest_path = OBSController.import_profile_directory(
                source_path=source_path,
                name=name,
                overwrite=overwrite,
            )
            profile_name = dest_path.name
            print_success(
                f"OBS is offline; imported profile '[cyan]{profile_name}[/cyan]' "
                f"into [dim]{dest_path}[/dim]"
            )
    except Exception as exc:
        print_error(str(exc), title="Profile Import Failed")
        raise typer.Exit(code=1) from exc


@obs_app.command("remove-profile")
def obs_remove_profile(
    name: str = typer.Argument(..., help="OBS profile name to delete"),
) -> None:
    """Remove an existing OBS profile."""

    async def _run() -> None:
        controller = _create_controller()
        try:
            await controller.connect()
            await controller.remove_profile(name)
        finally:
            await controller.disconnect()

    try:
        run_async(_run())
        print_success(f"Removed OBS profile '[cyan]{name}[/cyan]'")
    except OBSError as exc:
        print_error(str(exc), title="OBS Error")
        raise typer.Exit(code=1) from exc


@obs_app.command("create-scene")
def obs_create_scene(
    name: str = typer.Argument(..., help="Scene name to create"),
    switch: bool = typer.Option(
        False, "--switch", help="Switch to the scene immediately after creating"
    ),
) -> None:
    """Create a scene in OBS (idempotent if it already exists)."""

    async def _run() -> bool:
        controller = _create_controller()
        try:
            await controller.connect()
            created = await controller.ensure_scene(name)
            if switch:
                await controller.switch_scene(name)
            return created
        finally:
            await controller.disconnect()

    try:
        created = run_async(_run())
        if created:
            print_success(f"Created OBS scene '[cyan]{name}[/cyan]'")
        else:
            print_success(f"OBS scene '[cyan]{name}[/cyan]' already exists")
    except OBSError as exc:
        print_error(str(exc), title="OBS Error")
        raise typer.Exit(code=1) from exc


@obs_app.command("remove-scene")
def obs_remove_scene(
    name: str = typer.Argument(..., help="Scene name to remove"),
) -> None:
    """Remove a scene from OBS."""

    async def _run() -> None:
        controller = _create_controller()
        try:
            await controller.connect()
            await controller.remove_scene(name)
        finally:
            await controller.disconnect()

    try:
        run_async(_run())
        print_success(f"Removed OBS scene '[cyan]{name}[/cyan]'")
    except OBSError as exc:
        print_error(str(exc), title="OBS Error")
        raise typer.Exit(code=1) from exc


@obs_app.command("add-source")
def obs_add_source(
    scene: str = typer.Option(..., "--scene", "-s", help="Target scene name"),
    name: str = typer.Option(
        "",
        "--name",
        "-n",
        help="Input/Source name (defaults to '<scene>_<type>'; auto-suffixed if matching scene)",
    ),
    source_type: str = typer.Option(
        "file",
        "--type",
        "-t",
        help="Source type: 'file' (local media/video) or 'browser' (web livestream URL)",
    ),
    target: str = typer.Option(..., "--target", help="File path (for file) or URL (for browser)"),
    create_scene: bool = typer.Option(
        True,
        "--create-scene/--no-create-scene",
        help="Create the target scene automatically if it does not exist",
    ),
    replace: bool = typer.Option(
        True,
        "--replace/--no-replace",
        help="Update/replace source if an input with the same name already exists",
    ),
    fit: bool = typer.Option(
        True,
        "--fit/--no-fit",
        help="Fit and center the source cleanly within the OBS base canvas",
    ),
    scale_mode: str = typer.Option(
        "outer",
        "--scale-mode",
        help="Canvas fit mode: outer/cover/zoom (fill screen, default), inner/contain, stretch",
    ),
    switch_scene: bool = typer.Option(
        False, "--switch-scene", help="Activate the target scene after adding source"
    ),
    loop: bool = typer.Option(True, "--loop/--no-loop", help="Loop video continuously (type=file)"),
    hw_decode: bool = typer.Option(
        True, "--hw-decode/--no-hw-decode", help="Use hardware decoding for video (type=file)"
    ),
    width: int | None = typer.Option(
        None,
        "--width",
        help="Browser viewport width (auto-detected from platform or OBS canvas)",
    ),
    height: int | None = typer.Option(
        None,
        "--height",
        help="Browser viewport height (auto-detected from platform or OBS canvas)",
    ),
    fps: int | None = typer.Option(
        None,
        "--fps",
        help="Browser render framerate (auto-detected from platform or 30)",
    ),
    css: str = typer.Option("", "--css", help="Custom CSS injection (type=browser)"),
    clean: bool = typer.Option(
        True,
        "--clean/--no-clean",
        help="Strip page UI and isolate video for known platforms (Stripchat, Tango)",
    ),
    cdp_port: int = typer.Option(
        0,
        "--cdp-port",
        help="OBS CEF remote debugging port (e.g. 9222) for JS/age-gate injection",
    ),
    reroute_audio: bool = typer.Option(
        True,
        "--reroute-audio/--no-reroute-audio",
        help="Control browser audio via OBS Audio Mixer (type=browser)",
    ),
    shutdown: bool = typer.Option(
        False,
        "--shutdown/--no-shutdown",
        help="Unload browser when scene is not visible (type=browser)",
    ),
    restart_when_active: bool = typer.Option(
        False,
        "--restart-when-active/--no-restart-when-active",
        help="Refresh browser when scene becomes active (type=browser)",
    ),
) -> None:
    """Add or update a video source (local file or web browser URL) in an OBS scene."""
    from stream.obs.platforms import detect_platform, get_clean_css, get_clean_js

    stype = source_type.lower().strip()
    is_media = stype in {"file", "media", "video", "ffmpeg_source"}
    is_browser = stype in {"browser", "url", "web", "browser_source"}
    if not is_media and not is_browser:
        print_error(f"Unknown source type '{source_type}'. Use 'file' or 'browser'.")
        raise typer.Exit(code=1)

    fill_screen = fit and scale_mode.lower().strip() not in {"inner", "contain", "fit"}

    requested_name = name.strip()
    if not requested_name:
        effective_name = f"{scene}_{stype}"
    elif requested_name == scene:
        effective_name = f"{requested_name}_source"
        print_warning(
            f"OBS shares source & scene names; using source name '[cyan]{effective_name}[/cyan]' "
            f"for scene '[cyan]{scene}[/cyan]'."
        )
    else:
        effective_name = requested_name

    # ── Platform detection for browser sources ──
    platform = detect_platform(target) if (is_browser and clean) else None
    if platform:
        console.print(
            f"[dim]ℹ Detected [cyan]{platform.display_name}[/cyan]"
            " — injecting clean-capture CSS[/dim]"
        )

    async def _run() -> str:
        controller = _create_controller()
        try:
            await controller.connect()
            if is_media:
                kind = "ffmpeg_source"
                settings: dict[str, Any] = {
                    "local_file": str(Path(target).resolve()),
                    "looping": loop,
                    "restart_on_activate": True,
                    "close_when_inactive": False,
                    "hw_decode": hw_decode,
                }
            else:
                kind = "browser_source"
                w, h = width, height
                # Platform viewport defaults take priority over OBS canvas
                if platform:
                    w = w or platform.suggested_width
                    h = h or platform.suggested_height
                if w is None or h is None:
                    video = await controller.get_video_settings()
                    w = w or int(video.get("baseWidth") or 1920)
                    h = h or int(video.get("baseHeight") or 1080)

                effective_fps = (
                    fps if fps is not None else (platform.suggested_fps if platform else 30)
                )

                # Combine platform CSS + user CSS
                css_parts: list[str] = []
                if platform:
                    css_parts.append(get_clean_css(target, fill=fill_screen))
                if css:
                    css_parts.append(css)
                combined_css = "\n\n".join(css_parts)

                settings = {
                    "url": target,
                    "width": w,
                    "height": h,
                    "fps": effective_fps,
                    "reroute_audio": reroute_audio,
                    "shutdown": shutdown,
                    "restart_when_active": restart_when_active,
                }
                # Pass css explicitly when --no-clean is given so updates clear prior CSS.
                if combined_css or not clean:
                    settings["css"] = combined_css

            action = await controller.upsert_source(
                scene=scene,
                name=effective_name,
                kind=kind,
                settings=settings,
                create_scene=create_scene,
                replace=replace,
                fit=fit,
                scale_mode=scale_mode,
            )
            if switch_scene:
                await controller.switch_scene(scene)
            return action
        finally:
            await controller.disconnect()

    try:
        action = run_async(_run())
        verb = action.capitalize()
        print_success(
            f"{verb} {stype} source '[cyan]{effective_name}[/cyan]'"
            f" in scene '[cyan]{scene}[/cyan]'"
        )
    except OBSError as exc:
        print_error(str(exc), title="OBS Error")
        raise typer.Exit(code=1) from exc

    effective_cdp = _resolve_cdp_port(cdp_port)
    if is_browser and clean and platform and platform.clean_js:
        if effective_cdp > 0:
            from stream.obs.cdp import OBSCDPClient

            obs_host = get_config_manager().get_config().obs.host

            async def _inject_js() -> Any:
                cdp = OBSCDPClient(host=obs_host, port=effective_cdp)
                return await cdp.inject_on_url(
                    target, get_clean_js(target, fill=fill_screen)
                )

            try:
                js_res = run_async(_inject_js())
                if isinstance(js_res, dict):
                    details: list[str] = []
                    if js_res.get("acceptedClick"):
                        details.append("age gate clicked")
                    nw = js_res.get("nativeWidth") or 0
                    nh = js_res.get("nativeHeight") or 0
                    if nw and nh:
                        details.append(f"{nw}x{nh}")
                    suffix = f" ({', '.join(details)})" if details else ""
                    print_success(
                        f"Executed [cyan]{platform.display_name}[/cyan] JS cleanup via CDP{suffix}"
                    )
            except OBSError as exc:
                print_warning(
                    f"CSS injected, but CDP JS execution skipped: {exc}"
                )
        else:
            console.print(
                "[dim]Tip: pass --cdp-port 9222 (or start OBS via 'stream obs launch "
                "--cdp-port 9222') to also run JS age-gate clickers & stream probes.[/dim]"
            )


@obs_app.command("remove-source")
def obs_remove_source(
    name: str = typer.Argument(..., help="Input/Source name to remove"),
) -> None:
    """Remove a source/input from OBS."""

    async def _run() -> None:
        controller = _create_controller()
        try:
            await controller.connect()
            await controller.remove_input(name)
        finally:
            await controller.disconnect()

    try:
        run_async(_run())
        print_success(f"Removed OBS source '[cyan]{name}[/cyan]'")
    except OBSError as exc:
        print_error(str(exc), title="OBS Error")
        raise typer.Exit(code=1) from exc


@obs_app.command("inputs")
def obs_inputs() -> None:
    """List all OBS inputs/sources."""

    async def _run() -> list[dict[str, Any]]:
        controller = _create_controller()
        try:
            await controller.connect()
            return await controller.list_inputs()
        finally:
            await controller.disconnect()

    try:
        inputs = run_async(_run())
        if not inputs:
            console.print("[dim]No inputs found in OBS.[/dim]")
            return
        table = Table(title="OBS Inputs")
        table.add_column("Input Name", style="cyan")
        table.add_column("Kind", style="magenta")
        table.add_column("Unversioned Kind", style="dim")
        for inp in inputs:
            table.add_row(
                str(inp.get("inputName", "")),
                str(inp.get("inputKind", "")),
                str(inp.get("unversionedInputKind", "")),
            )
        console.print(table)
    except OBSError as exc:
        print_error(str(exc), title="OBS Error")
        raise typer.Exit(code=1) from exc


@obs_app.command("measure-source")
def obs_measure_source(
    source: str = typer.Argument(
        ...,
        help="OBS browser input name (e.g. carmela_browser) or full stream URL",
    ),
    cdp_port: int = typer.Option(
        0,
        "--cdp-port",
        help="OBS CEF remote debugging port (defaults to obs.cdp_port or 9222)",
    ),
    clean: bool = typer.Option(
        False,
        "--clean",
        help="Execute platform JS cleanup/age-gate clicker before measuring",
    ),
) -> None:
    """Measure live video/canvas resolution and DOM state inside an OBS Browser Source."""
    from stream.obs.cdp import OBSCDPClient
    from stream.obs.platforms import detect_platform, get_probe_js

    cfg = get_config_manager().get_config()
    port = _resolve_cdp_port(cdp_port) or 9222

    async def _run() -> tuple[str, dict[str, Any]]:
        if source.startswith(("http://", "https://")):
            target_url = source
        else:
            controller = _create_controller()
            try:
                await controller.connect()
                info = await controller.get_input_settings(source)
            finally:
                await controller.disconnect()
            input_settings = info.get("inputSettings") or {}
            target_url = str(input_settings.get("url") or "")
            if not target_url:
                raise OBSError(f"Input '{source}' does not have a browser 'url' setting.")

        cdp = OBSCDPClient(host=cfg.obs.host, port=port)
        if clean:
            profile = detect_platform(target_url)
            if profile and profile.clean_js:
                await cdp.inject_on_url(target_url, profile.clean_js)
        probe_js = get_probe_js(target_url)
        report = await cdp.inject_on_url(target_url, probe_js)
        return target_url, dict(report) if isinstance(report, dict) else {"raw": report}

    try:
        target_url, report = run_async(_run())
    except OBSError as exc:
        print_error(str(exc), title="OBS Measurement Failed")
        raise typer.Exit(code=1) from exc

    summary = Table(title=f"Browser Source Measurement ({source})", show_header=False)
    summary.add_column("Metric", style="cyan")
    summary.add_column("Value", style="white")
    summary.add_row("Target URL", str(report.get("url") or target_url))
    summary.add_row("Platform", str(report.get("platform") or "generic"))
    summary.add_row("Classification", str(report.get("classification") or "Unknown"))

    primary = report.get("primary") if isinstance(report.get("primary"), dict) else {}
    if primary:
        summary.add_row("Native Resolution", str(primary.get("nativeResolution") or "0x0"))
        dw = primary.get("displayWidth")
        dh = primary.get("displayHeight")
        if dw is not None and dh is not None:
            summary.add_row("Display Size", f"{dw}x{dh}")
        if primary.get("aspectRatio") is not None:
            summary.add_row("Aspect Ratio", str(primary.get("aspectRatio")))
        if primary.get("sourceType"):
            summary.add_row("Source Type", str(primary.get("sourceType")))
        if "readyState" in primary:
            summary.add_row("Ready State", str(primary.get("readyState")))
        if "paused" in primary:
            summary.add_row("Paused", str(primary.get("paused")))
        frames = primary.get("frames")
        if isinstance(frames, dict):
            summary.add_row(
                "Frames (total/dropped)",
                f"{frames.get('total', 0)} / {frames.get('dropped', 0)}",
            )

    if "agreementModalVisible" in report:
        summary.add_row(
            "Age Modal Visible",
            "[yellow]yes[/yellow]" if report["agreementModalVisible"] else "[green]no[/green]",
        )
    if "otherTangoCanvases" in report:
        summary.add_row("Secondary Tango Canvases", str(report["otherTangoCanvases"]))

    console.print(summary)


@obs_app.command("launch")
def obs_launch(
    cdp_port: int = typer.Option(
        9222,
        "--cdp-port",
        help="Enable OBS CEF remote debugging on this port (0 to disable)",
    ),
    headless: bool = typer.Option(
        False, "--headless", help="Pass --headless flag (OBS 30+ on Linux)"
    ),
    minimize_to_tray: bool = typer.Option(
        False, "--minimize-to-tray", help="Start OBS minimized to system tray"
    ),
    profile: str = typer.Option("", "--profile", help="Initial OBS profile name"),
    scene: str = typer.Option("", "--scene", help="Initial OBS scene name"),
    obs_path: str = typer.Option("", "--obs-path", help="Explicit path to OBS executable"),
    sync_config: bool = typer.Option(
        True,
        "--sync/--no-sync",
        help="Persist --cdp-port into stream-cli config (obs.cdp_port)",
    ),
    wait_ready: bool = typer.Option(
        True,
        "--wait/--no-wait",
        help="Wait briefly for OBS WebSocket/CDP endpoints to respond",
    ),
) -> None:
    """Launch OBS Studio from the terminal with CEF remote debugging enabled."""
    import asyncio
    import time

    from stream.obs.cdp import OBSCDPClient, launch_obs_process

    explicit = Path(obs_path) if obs_path.strip() else None
    try:
        proc, cmd = launch_obs_process(
            obs_path=explicit,
            cdp_port=cdp_port,
            headless=headless,
            minimize_to_tray=minimize_to_tray,
            profile=profile,
            scene=scene,
        )
    except (FileNotFoundError, OSError) as exc:
        print_error(str(exc), title="Failed to Launch OBS")
        raise typer.Exit(code=1) from exc

    if sync_config and cdp_port >= 0:
        get_config_manager().set("obs.cdp_port", cdp_port)

    print_success(f"Launched OBS Studio (PID {proc.pid}): [dim]{' '.join(cmd)}[/dim]")

    if not wait_ready:
        return

    async def _wait() -> tuple[bool, bool]:
        ws_ok = False
        cdp_ok = cdp_port <= 0
        cfg = get_config_manager().get_config()
        cdp = OBSCDPClient(host=cfg.obs.host, port=cdp_port) if cdp_port > 0 else None
        deadline = time.monotonic() + 12.0
        while time.monotonic() < deadline and not (ws_ok and cdp_ok):
            if not ws_ok:
                ctrl = _create_controller()
                try:
                    await ctrl.connect()
                    ws_ok = True
                except OBSError:
                    ws_ok = False
                finally:
                    if ctrl.is_connected:
                        await ctrl.disconnect()
            if not cdp_ok and cdp is not None:
                try:
                    await cdp.list_targets(timeout=1.0)
                    cdp_ok = True
                except OBSError:
                    cdp_ok = False
            if ws_ok and cdp_ok:
                break
            await asyncio.sleep(0.5)
        return ws_ok, cdp_ok

    ws_ok, cdp_ok = run_async(_wait())
    if ws_ok:
        print_success("OBS WebSocket server is ready")
    else:
        print_warning("OBS WebSocket did not respond within 12s (it may still be starting)")
    if cdp_port > 0:
        if cdp_ok:
            print_success(f"OBS CEF CDP debugging is ready on port {cdp_port}")
        else:
            print_warning(f"OBS CEF CDP port {cdp_port} did not respond within 12s")


async def _resolve_stream_credentials(
    *,
    target_name: str,
    server: str,
    key: str,
    controller: OBSController,
    prompt_missing_key: bool = False,
) -> tuple[str, str]:
    """Resolve RTMP server and stream key from a saved target, args, or active OBS."""
    from stream.database.repositories import TargetRepository

    resolved_server = server.strip()
    resolved_key = key.strip()

    if target_name.strip():
        from stream.cli.helpers import get_database

        async with get_database() as db:
            target = await TargetRepository(db).get(target_name.strip())
        if target is None:
            raise OBSError(f"Broadcast target '{target_name}' not found.")
        if not resolved_server:
            resolved_server = target.server_url
        if not resolved_key:
            resolved_key = get_secrets_manager().get_secret(target.stream_key_ref) or ""
        if not resolved_key:
            raise OBSError(
                f"No stream key stored for target '{target_name}'. "
                f"Run 'stream target set-key {target_name}' first."
            )

    if not resolved_server or not resolved_key:
        current = await controller.get_stream_settings()
        cur_settings = current.get("streamServiceSettings") or {}
        if not resolved_server:
            resolved_server = str(cur_settings.get("server") or "")
        if not resolved_key and not prompt_missing_key:
            resolved_key = str(cur_settings.get("key") or "")

    if prompt_missing_key and not resolved_key:
        from rich.prompt import Prompt

        resolved_key = Prompt.ask(
            "Enter OBS stream key",
            password=True,
            console=console,
        ).strip()

    if not resolved_server:
        raise OBSError(
            "RTMP server URL is required (pass --server or --target)."
        )
    if not resolved_key:
        raise OBSError(
            "Stream key cannot be empty (pass --key or configure --target)."
        )
    return resolved_server, resolved_key


@obs_app.command("set-stream")
def obs_set_stream(
    target: str = typer.Option(
        "",
        "--target",
        "-t",
        help="Saved broadcast target name (from 'stream target create/set-key')",
    ),
    server: str = typer.Option(
        "",
        "--server",
        "-s",
        help="RTMP/RTMPS ingest URL (defaults to target server or current OBS server)",
    ),
    key: str = typer.Option(
        "",
        "--key",
        "-k",
        help="Stream key (hidden prompt if omitted alongside --target)",
    ),
    obs_profile: str = typer.Option(
        "",
        "--obs-profile",
        "-p",
        help="Switch to this OBS profile first so the key is saved inside its service.json",
    ),
) -> None:
    """Configure RTMP server and stream key in OBS (per active or selected OBS profile)."""

    async def _run() -> tuple[str, str, str]:
        controller = _create_controller()
        try:
            await controller.connect()
            stream_status = await controller.get_stream_status()
            if stream_status.active:
                raise OBSError(
                    "Cannot change stream settings while OBS is actively streaming. "
                    "Run 'stream obs stop-stream' first."
                )
            if obs_profile.strip():
                await controller.switch_profile(obs_profile.strip())
            active_profile = await controller.get_current_profile()
            resolved_server, resolved_key = await _resolve_stream_credentials(
                target_name=target,
                server=server,
                key=key,
                controller=controller,
                prompt_missing_key=not target.strip() and not key.strip(),
            )
            await controller.set_stream_settings(resolved_server, resolved_key)
            return active_profile, resolved_server, resolved_key
        finally:
            await controller.disconnect()

    try:
        active_profile, resolved_server, resolved_key = run_async(_run())
        print_success(
            f"Configured stream on profile '[cyan]{active_profile or '(default)'}[/cyan]' "
            f"(server={resolved_server}, key={_mask(resolved_key)})"
        )
    except OBSError as exc:
        print_error(str(exc), title="Failed to Set OBS Stream Settings")
        raise typer.Exit(code=1) from exc


@obs_app.command("stream-info")
def obs_stream_info() -> None:
    """Display active OBS stream service settings (server & masked key) and live status."""

    async def _run() -> tuple[str, str, dict[str, Any], Any]:
        controller = _create_controller()
        try:
            await controller.connect()
            profile = await controller.get_current_profile()
            scene = await controller.get_current_scene()
            service = await controller.get_stream_settings()
            status = await controller.get_stream_status()
            return profile, scene, service, status
        finally:
            await controller.disconnect()

    try:
        profile, scene, service, status = run_async(_run())
    except OBSError as exc:
        print_error(str(exc), title="OBS Error")
        raise typer.Exit(code=1) from exc

    settings = service.get("streamServiceSettings") or {}
    key_raw = str(settings.get("key") or "")
    table = Table(show_header=False, box=None, padding=(0, 2))
    table.add_column("Field", style="cyan")
    table.add_column("Value", style="white")
    table.add_row("Active Profile", profile or "(none)")
    table.add_row("Active Scene", scene or "(none)")
    table.add_row("Service Type", str(service.get("streamServiceType") or "unknown"))
    table.add_row("Server URL", str(settings.get("server") or "(not set)"))
    table.add_row("Stream Key", _mask(key_raw) if key_raw else "[yellow](not set)[/yellow]")
    table.add_row(
        "Streaming",
        f"[green]Active[/green] ({status.time_code})"
        if status.active
        else "[dim]Stopped[/dim]",
    )
    console.print(Panel(table, title="OBS Stream Configuration", border_style="cyan"))


@obs_app.command("start-stream")
def obs_start_stream(
    scene: str = typer.Option("", "--scene", "-s", help="OBS scene to switch to before streaming"),
    obs_profile: str = typer.Option(
        "",
        "--obs-profile",
        "-p",
        help="OBS profile to activate before streaming",
    ),
    target: str = typer.Option(
        "",
        "--target",
        "-t",
        help="Saved broadcast target name (applies its server & stream key before starting)",
    ),
    stream_profile: str = typer.Option(
        "",
        "--stream-profile",
        help="Saved stream-cli profile name (auto-resolves scene, OBS profile, and target)",
    ),
    server: str = typer.Option("", "--server", help="Explicit RTMP server URL override"),
    key: str = typer.Option("", "--key", "-k", help="Explicit stream key override"),
) -> None:
    """Apply optional per-scene profile/target stream key and start OBS streaming."""
    from stream.cli.helpers import get_database
    from stream.database.repositories import ProfileRepository

    async def _run() -> dict[str, Any]:
        eff_scene = scene.strip()
        eff_profile = obs_profile.strip()
        eff_target = target.strip()

        if stream_profile.strip():
            async with get_database() as db:
                sp = await ProfileRepository(db).get(stream_profile.strip())
            if sp is None:
                raise OBSError(f"Stream profile '{stream_profile}' not found.")
            eff_scene = eff_scene or sp.obs.scene
            eff_profile = eff_profile or sp.obs.profile
            eff_target = eff_target or sp.broadcast.target

        controller = _create_controller()
        try:
            await controller.connect()
            status = await controller.get_stream_status()
            will_change_stream_cfg = bool(
                eff_profile or eff_target or server.strip() or key.strip()
            )
            if status.active:
                if will_change_stream_cfg:
                    raise OBSError(
                        "OBS is already streaming; stop the current stream "
                        "('stream obs stop-stream') before changing profile or stream key."
                    )
                if eff_scene:
                    await controller.switch_scene(eff_scene)
                return {
                    "already_active": True,
                    "scene": eff_scene or await controller.get_current_scene(),
                    "profile": await controller.get_current_profile(),
                }

            if eff_profile:
                await controller.switch_profile(eff_profile)
            if eff_target or server.strip() or key.strip():
                resolved_server, resolved_key = await _resolve_stream_credentials(
                    target_name=eff_target,
                    server=server,
                    key=key,
                    controller=controller,
                )
                await controller.set_stream_settings(resolved_server, resolved_key)
            else:
                resolved_server = ""
                resolved_key = ""

            if eff_scene:
                await controller.switch_scene(eff_scene)

            await controller.start_streaming()
            return {
                "already_active": False,
                "scene": eff_scene or await controller.get_current_scene(),
                "profile": eff_profile or await controller.get_current_profile(),
                "server": resolved_server,
                "masked_key": _mask(resolved_key) if resolved_key else "",
            }
        finally:
            await controller.disconnect()

    try:
        info = run_async(_run())
    except OBSError as exc:
        print_error(str(exc), title="Failed to Start OBS Stream")
        raise typer.Exit(code=1) from exc

    if info["already_active"]:
        print_warning(
            f"OBS stream is already active (profile={info['profile']}, scene={info['scene']})"
        )
        return

    msg = (
        f"Started OBS streaming (profile='[cyan]{info['profile']}[/cyan]', "
        f"scene='[cyan]{info['scene']}[/cyan]'"
    )
    if info["server"]:
        msg += f", server={info['server']}, key={info['masked_key']}"
    msg += ")"
    print_success(msg)


@obs_app.command("stop-stream")
def obs_stop_stream() -> None:
    """Stop active OBS streaming."""

    async def _run() -> bool:
        controller = _create_controller()
        try:
            await controller.connect()
            status = await controller.get_stream_status()
            if not status.active:
                return False
            await controller.stop_streaming()
            return True
        finally:
            await controller.disconnect()

    try:
        stopped = run_async(_run())
        if stopped:
            print_success("Stopped OBS streaming")
        else:
            console.print("[dim]OBS stream is already stopped.[/dim]")
    except OBSError as exc:
        print_error(str(exc), title="Failed to Stop OBS Stream")
        raise typer.Exit(code=1) from exc



