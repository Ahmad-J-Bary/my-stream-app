"""CLI stub commands for scheduled operating windows (Phase 6)."""

from __future__ import annotations

import typer

from stream.cli.helpers import not_implemented

schedule_app = typer.Typer(no_args_is_help=True)


@schedule_app.command("create")
def schedule_create() -> None:
    """Create a new operating schedule."""
    not_implemented("schedule create", phase=6)


@schedule_app.command("list")
def schedule_list() -> None:
    """List configured schedules."""
    not_implemented("schedule list", phase=6)


@schedule_app.command("show")
def schedule_show(schedule_id: str = typer.Argument(..., help="Schedule ID")) -> None:
    """Show schedule details."""
    not_implemented(f"schedule show ({schedule_id})", phase=6)


@schedule_app.command("enable")
def schedule_enable(schedule_id: str = typer.Argument(..., help="Schedule ID")) -> None:
    """Enable a schedule."""
    not_implemented(f"schedule enable ({schedule_id})", phase=6)


@schedule_app.command("disable")
def schedule_disable(schedule_id: str = typer.Argument(..., help="Schedule ID")) -> None:
    """Disable a schedule."""
    not_implemented(f"schedule disable ({schedule_id})", phase=6)


@schedule_app.command("delete")
def schedule_delete(schedule_id: str = typer.Argument(..., help="Schedule ID")) -> None:
    """Delete a schedule."""
    not_implemented(f"schedule delete ({schedule_id})", phase=6)

