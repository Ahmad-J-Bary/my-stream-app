"""CLI commands for broadcast target management."""

from __future__ import annotations

import typer
from rich.panel import Panel
from rich.prompt import Prompt
from rich.table import Table

from stream.cli.helpers import (
    confirm_action,
    console,
    get_database,
    get_secrets_manager,
    mask_secret,
    print_error,
    print_success,
    run_async,
)
from stream.database.connection import DatabaseError
from stream.database.repositories import TargetRepository
from stream.models import BroadcastTarget

target_app = typer.Typer(no_args_is_help=True)


def _secret_ref(target_name: str) -> str:
    """Return canonical secret storage key for a broadcast target."""
    return f"target:{target_name}:stream_key"


@target_app.command("create")
def target_create(
    name: str = typer.Argument(..., help="Target name"),
    server: str = typer.Option(
        "rtmps://ingest.rtmp.tango.me/",
        "--server",
        "-s",
        help="RTMP/RTMPS ingest server URL",
    ),
    protocol: str = typer.Option("rtmps", "--protocol", "-p", help="Protocol (rtmp or rtmps)"),
) -> None:
    """Create a broadcast target."""
    target = BroadcastTarget(
        name=name,
        server_url=server,
        protocol=protocol.lower(),
        stream_key_ref=_secret_ref(name),
    )

    async def _run() -> None:
        async with get_database() as db:
            repo = TargetRepository(db)
            if await repo.get(name) is not None:
                raise DatabaseError(f"Broadcast target '{name}' already exists.")
            await repo.create(target)

    try:
        run_async(_run())
        print_success(f"Created broadcast target '[cyan]{name}[/cyan]' ({server})")
        console.print(f"[dim]Set stream key securely with: stream target set-key {name}[/dim]")
    except DatabaseError as exc:
        print_error(str(exc))
        raise typer.Exit(code=1) from exc


@target_app.command("list")
def target_list() -> None:
    """List all broadcast targets."""

    async def _run() -> list[BroadcastTarget]:
        async with get_database() as db:
            return await TargetRepository(db).list_all()

    targets = run_async(_run())
    if not targets:
        console.print("[dim]No broadcast targets found.[/dim]")
        return

    secrets = get_secrets_manager()
    table = Table(title="Broadcast Targets")
    table.add_column("Name", style="cyan")
    table.add_column("Protocol")
    table.add_column("Server URL")
    table.add_column("Stream Key")

    for t in targets:
        key_val = secrets.get_secret(t.stream_key_ref)
        key_display = (
            f"[green]{mask_secret(key_val)}[/green]" if key_val else "[yellow]not set[/yellow]"
        )
        table.add_row(t.name, t.protocol, t.server_url, key_display)

    console.print(table)


@target_app.command("show")
def target_show(name: str = typer.Argument(..., help="Target name")) -> None:
    """Show target details (stream key is always masked)."""

    async def _run() -> BroadcastTarget | None:
        async with get_database() as db:
            return await TargetRepository(db).get(name)

    target = run_async(_run())
    if target is None:
        print_error(f"Broadcast target '{name}' not found.")
        raise typer.Exit(code=1)

    secrets = get_secrets_manager()
    key_val = secrets.get_secret(target.stream_key_ref)
    key_display = mask_secret(key_val) if key_val else "(not set)"

    table = Table(show_header=False, box=None, padding=(0, 2))
    table.add_column("Field", style="cyan")
    table.add_column("Value", style="white")

    table.add_row("Name", target.name)
    table.add_row("Protocol", target.protocol)
    table.add_row("Server URL", target.server_url)
    table.add_row("Stream Key", key_display)
    table.add_row("Key Reference", target.stream_key_ref)

    console.print(Panel(table, title=f"Broadcast Target: {target.name}", border_style="cyan"))


@target_app.command("set-key")
def target_set_key(name: str = typer.Argument(..., help="Target name")) -> None:
    """Set stream key for a target (hidden terminal prompt)."""

    async def _get() -> BroadcastTarget | None:
        async with get_database() as db:
            return await TargetRepository(db).get(name)

    target = run_async(_get())
    if target is None:
        print_error(f"Broadcast target '{name}' not found.")
        raise typer.Exit(code=1)

    key_value = Prompt.ask(
        f"Enter stream key for '{name}'",
        password=True,
        console=console,
    ).strip()
    if not key_value:
        print_error("Stream key cannot be empty.")
        raise typer.Exit(code=1)

    secrets = get_secrets_manager()
    secrets.set_secret(target.stream_key_ref, key_value)
    print_success(f"Stored stream key for '{name}' ({mask_secret(key_value)})")


@target_app.command("delete")
def target_delete(
    name: str = typer.Argument(..., help="Target name"),
    yes: bool = typer.Option(False, "--yes", "-y", help="Skip confirmation prompt"),
) -> None:
    """Delete a broadcast target and its stored stream key."""

    async def _get() -> BroadcastTarget | None:
        async with get_database() as db:
            return await TargetRepository(db).get(name)

    target = run_async(_get())
    if target is None:
        print_error(f"Broadcast target '{name}' not found.")
        raise typer.Exit(code=1)

    if not yes and not confirm_action(f"Delete broadcast target '{name}'?"):
        console.print("[dim]Cancelled.[/dim]")
        raise typer.Exit(code=0)

    async def _delete() -> None:
        async with get_database() as db:
            await TargetRepository(db).delete(name)

    run_async(_delete())
    get_secrets_manager().delete_secret(target.stream_key_ref)
    print_success(f"Deleted broadcast target '{name}'")
