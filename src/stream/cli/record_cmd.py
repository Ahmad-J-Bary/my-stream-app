"""CLI stub commands for local recording (Phase 2)."""

from __future__ import annotations

import typer

from stream.cli.helpers import not_implemented

record_app = typer.Typer(no_args_is_help=True)


@record_app.command("start")
def record_start(
    profile: str = typer.Option(..., "--profile", "-p", help="Stream profile name"),
) -> None:
    """Start local recording for a stream profile."""
    not_implemented(f"record start (--profile {profile})", phase=2)


@record_app.command("stop")
def record_stop(
    profile: str | None = typer.Option(None, "--profile", "-p", help="Stream profile name"),
) -> None:
    """Stop active recording."""
    not_implemented("record stop", phase=2)


@record_app.command("status")
def record_status() -> None:
    """Show active recording status."""
    not_implemented("record status", phase=2)


@record_app.command("list")
def record_list() -> None:
    """List recent local recordings."""
    not_implemented("record list", phase=2)

