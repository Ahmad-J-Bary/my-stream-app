"""CLI commands for stream profile management."""

from __future__ import annotations

import typer
from rich.panel import Panel
from rich.table import Table

from stream.cli.helpers import (
    confirm_action,
    console,
    get_database,
    print_error,
    print_success,
    run_async,
)
from stream.database.connection import DatabaseError
from stream.database.repositories import ProfileRepository
from stream.models import (
    ProfileBroadcastConfig,
    ProfileOBSConfig,
    StreamProfile,
)

profile_app = typer.Typer(no_args_is_help=True)


@profile_app.command("create")
def profile_create(
    name: str = typer.Argument(..., help="Profile name"),
    platform: str = typer.Option(
        ..., "--platform", "-p", help="Platform (tango, stripchat, local, file)"
    ),
    url: str = typer.Option("", "--url", "-u", help="Authorized livestream URL"),
    file: str = typer.Option(
        "", "--file", "-f", help="Local video file path (alternative to --url)"
    ),
    priority: int = typer.Option(100, "--priority", help="Priority (lower = higher priority)"),
    target: str = typer.Option("", "--target", "-t", help="Broadcast target name"),
    scene: str = typer.Option("", "--scene", "-s", help="OBS scene name"),
    obs_profile: str = typer.Option("", "--obs-profile", help="OBS profile name"),
    delay: float = typer.Option(10.0, "--delay", "-d", help="Broadcast delay in seconds"),
    quality: str = typer.Option("standard", "--quality", "-q", help="Capture quality profile"),
) -> None:
    """Create a new stream profile."""
    source_target = (url or file).strip()
    if not source_target:
        print_error("Either --url (web stream) or --file (local video) must be provided.")
        raise typer.Exit(code=1)

    profile = StreamProfile(
        name=name,
        platform=platform.lower(),
        source_url=source_target,
        priority=priority,
        obs=ProfileOBSConfig(scene=scene, profile=obs_profile),
        broadcast=ProfileBroadcastConfig(target=target, delay=delay),
        capture_quality=quality,
    )

    async def _run() -> None:
        async with get_database() as db:
            repo = ProfileRepository(db)
            existing = await repo.get(name)
            if existing is not None:
                raise DatabaseError(f"Profile '{name}' already exists.")
            await repo.create(profile)

    try:
        run_async(_run())
        print_success(
            f"Created profile '[cyan]{name}[/cyan]' "
            f"(platform={platform}, priority={priority})"
        )
    except DatabaseError as exc:
        print_error(str(exc))
        raise typer.Exit(code=1) from exc


@profile_app.command("list")
def profile_list(
    enabled: bool = typer.Option(False, "--enabled", help="Show enabled profiles only"),
) -> None:
    """List all stream profiles."""

    async def _run() -> list[StreamProfile]:
        async with get_database() as db:
            repo = ProfileRepository(db)
            return await repo.list_all(enabled_only=enabled)

    profiles = run_async(_run())
    if not profiles:
        console.print("[dim]No stream profiles found.[/dim]")
        return

    table = Table(title="Stream Profiles")
    table.add_column("Priority", justify="right", style="magenta")
    table.add_column("Name", style="cyan")
    table.add_column("Platform")
    table.add_column("Enabled", justify="center")
    table.add_column("Target")
    table.add_column("OBS Scene")
    table.add_column("Delay")

    for p in profiles:
        status = "[green]yes[/green]" if p.enabled else "[red]no[/red]"
        table.add_row(
            str(p.priority),
            p.name,
            p.platform,
            status,
            p.broadcast.target or "-",
            p.obs.scene or "-",
            f"{p.broadcast.delay:.1f}s",
        )

    console.print(table)


@profile_app.command("show")
def profile_show(
    name: str = typer.Argument(..., help="Profile name"),
) -> None:
    """Show profile details."""

    async def _run() -> StreamProfile | None:
        async with get_database() as db:
            repo = ProfileRepository(db)
            return await repo.get(name)

    profile = run_async(_run())
    if profile is None:
        print_error(f"Profile '{name}' not found.")
        raise typer.Exit(code=1)

    table = Table(show_header=False, box=None, padding=(0, 2))
    table.add_column("Field", style="cyan")
    table.add_column("Value", style="white")

    table.add_row("Name", profile.name)
    table.add_row("Platform", profile.platform)
    table.add_row("Source URL", profile.source_url)
    table.add_row("Priority", str(profile.priority))
    table.add_row("Enabled", "Yes" if profile.enabled else "No")
    table.add_row("OBS Scene", profile.obs.scene or "(none)")
    table.add_row("OBS Profile", profile.obs.profile or "(none)")
    table.add_row("Broadcast Target", profile.broadcast.target or "(none)")
    table.add_row("Broadcast Delay", f"{profile.broadcast.delay:.1f}s")
    table.add_row("Moderation Policy", profile.moderation_policy)
    table.add_row("Capture Quality", profile.capture_quality)
    table.add_row("Monitoring Interval", f"{profile.monitoring.interval}s")
    table.add_row("Created", profile.created_at.isoformat(timespec="seconds"))
    table.add_row("Updated", profile.updated_at.isoformat(timespec="seconds"))

    console.print(Panel(table, title=f"Profile: {profile.name}", border_style="cyan"))


@profile_app.command("enable")
def profile_enable(name: str = typer.Argument(..., help="Profile name")) -> None:
    """Enable a stream profile."""

    async def _run() -> bool:
        async with get_database() as db:
            repo = ProfileRepository(db)
            if await repo.get(name) is None:
                return False
            await repo.set_enabled(name, True)
            return True

    if not run_async(_run()):
        print_error(f"Profile '{name}' not found.")
        raise typer.Exit(code=1)
    print_success(f"Enabled profile '{name}'")


@profile_app.command("disable")
def profile_disable(name: str = typer.Argument(..., help="Profile name")) -> None:
    """Disable a stream profile."""

    async def _run() -> bool:
        async with get_database() as db:
            repo = ProfileRepository(db)
            if await repo.get(name) is None:
                return False
            await repo.set_enabled(name, False)
            return True

    if not run_async(_run()):
        print_error(f"Profile '{name}' not found.")
        raise typer.Exit(code=1)
    print_success(f"Disabled profile '{name}'")


@profile_app.command("edit")
def profile_edit(
    name: str = typer.Argument(..., help="Profile name"),
    url: str | None = typer.Option(None, "--url", "-u", help="New livestream URL"),
    priority: int | None = typer.Option(None, "--priority", help="New priority"),
    target: str | None = typer.Option(None, "--target", "-t", help="New broadcast target"),
    scene: str | None = typer.Option(None, "--scene", "-s", help="New OBS scene"),
    obs_profile: str | None = typer.Option(None, "--obs-profile", help="New OBS profile"),
    delay: float | None = typer.Option(None, "--delay", "-d", help="New delay in seconds"),
    quality: str | None = typer.Option(None, "--quality", "-q", help="New capture quality"),
) -> None:
    """Edit an existing stream profile."""
    updates: dict[str, object] = {}
    if url is not None:
        updates["source_url"] = url
    if priority is not None:
        updates["priority"] = priority
    if target is not None:
        updates["broadcast_target"] = target
    if scene is not None:
        updates["obs_scene"] = scene
    if obs_profile is not None:
        updates["obs_profile"] = obs_profile
    if delay is not None:
        updates["broadcast_delay"] = delay
    if quality is not None:
        updates["capture_quality"] = quality

    if not updates:
        print_error("No update options provided. Pass --help to see available fields.")
        raise typer.Exit(code=1)

    async def _run() -> bool:
        async with get_database() as db:
            repo = ProfileRepository(db)
            if await repo.get(name) is None:
                return False
            await repo.update(name, **updates)
            return True

    if not run_async(_run()):
        print_error(f"Profile '{name}' not found.")
        raise typer.Exit(code=1)
    print_success(f"Updated profile '{name}'")


@profile_app.command("delete")
def profile_delete(
    name: str = typer.Argument(..., help="Profile name"),
    yes: bool = typer.Option(False, "--yes", "-y", help="Skip confirmation prompt"),
) -> None:
    """Delete a stream profile."""

    async def _exists() -> bool:
        async with get_database() as db:
            return (await ProfileRepository(db).get(name)) is not None

    if not run_async(_exists()):
        print_error(f"Profile '{name}' not found.")
        raise typer.Exit(code=1)

    if not yes and not confirm_action(f"Delete stream profile '{name}'?"):
        console.print("[dim]Cancelled.[/dim]")
        raise typer.Exit(code=0)

    async def _delete() -> None:
        async with get_database() as db:
            await ProfileRepository(db).delete(name)

    run_async(_delete())
    print_success(f"Deleted profile '{name}'")
