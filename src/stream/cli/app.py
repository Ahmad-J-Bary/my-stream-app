"""Main Typer CLI application for Stream CLI."""

from __future__ import annotations

import shutil
import sys

import typer
from rich.panel import Panel
from rich.prompt import Confirm, IntPrompt, Prompt
from rich.table import Table

from stream import __app_name__, __version__
from stream.cli.broadcast_cmd import broadcast_app
from stream.cli.config_cmd import config_app
from stream.cli.helpers import (
    console,
    get_config_manager,
    get_database,
    get_default_data_dir,
    get_secrets_manager,
    print_success,
    print_warning,
    run_async,
)
from stream.cli.moderation_cmd import moderation_app
from stream.cli.obs_cmd import obs_app
from stream.cli.profile_cmd import profile_app
from stream.cli.record_cmd import record_app
from stream.cli.schedule_cmd import schedule_app
from stream.cli.scheduler_cmd import scheduler_app
from stream.cli.source_cmd import source_app
from stream.cli.target_cmd import target_app
from stream.config.manager import ConfigManager
from stream.database.repositories import ProfileRepository, TargetRepository
from stream.logging_config import setup_logging
from stream.obs.controller import OBSController
from stream.obs.exceptions import OBSError

app = typer.Typer(
    name="stream",
    help="Stream CLI — Terminal-only streaming automation platform",
    no_args_is_help=True,
    rich_markup_mode="rich",
)

app.add_typer(config_app, name="config", help="Manage application configuration")
app.add_typer(obs_app, name="obs", help="OBS Studio integration")
app.add_typer(profile_app, name="profile", help="Manage stream profiles")
app.add_typer(target_app, name="target", help="Manage broadcast targets")
app.add_typer(source_app, name="source", help="Manage browser capture sources")
app.add_typer(record_app, name="record", help="Control local recording")
app.add_typer(broadcast_app, name="broadcast", help="Control delayed broadcasting")
app.add_typer(moderation_app, name="moderation", help="AI content moderation")
app.add_typer(scheduler_app, name="scheduler", help="Priority source scheduler")
app.add_typer(schedule_app, name="schedule", help="Scheduled operating windows")


@app.callback()
def _init_logging(
    verbose: bool = typer.Option(False, "--verbose", "-v", help="Enable debug logging"),
) -> None:
    """Initialize structured logging before running a subcommand."""
    data_dir = get_default_data_dir()
    config_file = ConfigManager(data_dir).get_config_path()
    if config_file.exists():
        cfg = ConfigManager(data_dir).load()
        level = "DEBUG" if verbose else cfg.general.log_level
        setup_logging(
            log_level=level,
            log_format=cfg.general.log_format,
            log_dir=data_dir / "logs",
        )
    else:
        setup_logging(log_level="DEBUG" if verbose else "WARNING")


@app.command()
def setup(
    auto: bool = typer.Option(
        False,
        "--auto",
        help="Non-interactive auto-setup: detect/enable local OBS WebSocket and sync credentials",
    ),
) -> None:
    """Interactive (or --auto headless) initial setup wizard for Stream CLI."""
    data_dir = get_default_data_dir()
    console.print(
        Panel(
            f"Initializing Stream CLI in [cyan]{data_dir}[/cyan]",
            title="Stream CLI Setup",
            border_style="blue",
        )
    )

    manager = ConfigManager(data_dir)
    manager.ensure_directories()
    cfg = manager.load()

    if auto:
        _, ws_data = OBSController.enable_websocket_server()
        obs_host = "127.0.0.1"
        obs_port = int(ws_data.get("server_port") or 4455)
        obs_pw = str(ws_data.get("server_password") or "")
        manager.set("obs.host", obs_host)
        manager.set("obs.port", obs_port)
        secrets = get_secrets_manager(data_dir)
        if ws_data.get("auth_required", True) and obs_pw:
            secrets.set_secret(cfg.obs.password_ref, obs_pw)
        else:
            secrets.delete_secret(cfg.obs.password_ref)
        print_success(
            f"Auto-configured local OBS WebSocket at ws://{obs_host}:{obs_port} "
            f"(auth={'enabled' if ws_data.get('auth_required', True) else 'disabled'})"
        )
        run_test = True
    else:
        _, detected_ws = OBSController.read_websocket_config()
        if detected_ws:
            det_port = detected_ws.get("server_port", cfg.obs.port)
            det_enabled = detected_ws.get("server_enabled", False)
            console.print(
                f"[dim]Detected local OBS WebSocket config: enabled={det_enabled}, "
                f"port={det_port}. Tip: run 'stream setup --auto' or "
                "'stream obs server-info --sync' to import credentials automatically.[/dim]"
            )
        console.print(
            "[dim]Tip: Use 127.0.0.1 if OBS Studio runs on this machine "
            "(avoid temporary Wi-Fi or VPN IPs).[/dim]"
        )
        obs_host = Prompt.ask("OBS WebSocket host", default=cfg.obs.host, console=console).strip()
        obs_port = IntPrompt.ask("OBS WebSocket port", default=cfg.obs.port, console=console)
        manager.set("obs.host", obs_host)
        manager.set("obs.port", obs_port)

        if Confirm.ask("Configure OBS WebSocket password now?", default=True, console=console):
            obs_pw = Prompt.ask("OBS WebSocket password", password=True, console=console).strip()
            if obs_pw:
                secrets = get_secrets_manager(data_dir)
                secrets.set_secret(cfg.obs.password_ref, obs_pw)
                print_success("Saved OBS WebSocket password securely.")
        run_test = False

    # Ensure database schema is initialized.
    async def _init_db() -> None:
        async with get_database(data_dir):
            pass

    run_async(_init_db())
    print_success(f"Database initialized at {data_dir / 'database' / 'stream.db'}")
    print_success(f"Configuration saved at {manager.get_config_path()}")

    if run_test or Confirm.ask("Test OBS connection now?", default=False, console=console):
        pw = get_secrets_manager(data_dir).get_secret(cfg.obs.password_ref) or ""

        async def _test_obs() -> None:
            controller = OBSController(host=obs_host, port=obs_port, password=pw)
            try:
                await controller.connect()
                status = await controller.test_connection()
                print_success(
                    f"Connected to OBS Studio {status.obs_version} "
                    f"(WebSocket v{status.websocket_version})"
                )
            finally:
                await controller.disconnect()

        try:
            run_async(_test_obs())
        except OBSError as exc:
            print_warning(f"OBS test failed: {exc}")


@app.command()
def status() -> None:
    """Show overall Stream CLI system status."""
    data_dir = get_default_data_dir()
    manager = get_config_manager(data_dir)
    cfg = manager.get_config()
    secrets = get_secrets_manager(data_dir)
    obs_pw = secrets.get_secret(cfg.obs.password_ref) or ""

    async def _collect() -> tuple[str, int, int, int]:
        obs_state = "[red]Disconnected[/red]"
        controller = OBSController(host=cfg.obs.host, port=cfg.obs.port, password=obs_pw)
        try:
            await controller.connect()
            conn = await controller.test_connection()
            if conn.connected:
                obs_state = f"[green]Connected[/green] ({conn.obs_version})"
        except OBSError:
            obs_state = f"[yellow]Unreachable[/yellow] ({cfg.obs.host}:{cfg.obs.port})"
        finally:
            await controller.disconnect()

        async with get_database(data_dir) as db:
            profiles = await ProfileRepository(db).list_all()
            enabled_count = sum(1 for p in profiles if p.enabled)
            targets = await TargetRepository(db).list_all()

        return obs_state, len(profiles), enabled_count, len(targets)

    obs_state, total_profiles, enabled_profiles, total_targets = run_async(_collect())
    disk = shutil.disk_usage(data_dir)
    free_gb = disk.free / (1024**3)

    table = Table(show_header=False, box=None, padding=(0, 2))
    table.add_column("Component", style="cyan")
    table.add_column("Status", style="white")

    table.add_row("Data Directory", str(data_dir))
    table.add_row("OBS Studio", obs_state)
    table.add_row("Profiles", f"{enabled_profiles} enabled / {total_profiles} total")
    table.add_row("Broadcast Targets", str(total_targets))
    table.add_row("Default Delay", f"{cfg.broadcast.default_delay:.1f}s")
    table.add_row(
        "Moderation",
        f"[green]Enabled[/green] ({cfg.moderation.primary_model})"
        if cfg.moderation.enabled
        else "[yellow]Disabled[/yellow]",
    )
    table.add_row("Scheduler", "[dim]Stopped (Phase 5)[/dim]")
    table.add_row("Disk Free", f"{free_gb:.1f} GB")

    console.print(Panel(table, title="Stream CLI Status", border_style="blue"))


@app.command()
def version() -> None:
    """Display Stream CLI version and environment details."""
    py_ver = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    console.print(f"[cyan]{__app_name__}[/cyan] v{__version__} (Python {py_ver})")


def main() -> None:
    """CLI entrypoint registered in pyproject.toml."""
    app()

