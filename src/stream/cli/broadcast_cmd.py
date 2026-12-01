"""CLI stub commands for delayed broadcasting (Phase 4)."""

from __future__ import annotations

import typer

from stream.cli.helpers import not_implemented

broadcast_app = typer.Typer(no_args_is_help=True)


@broadcast_app.command("start")
def broadcast_start(
    profile: str = typer.Option(..., "--profile", "-p", help="Stream profile name"),
) -> None:
    """Start delayed moderated broadcast for a stream profile."""
    not_implemented(f"broadcast start (--profile {profile})", phase=4)


@broadcast_app.command("stop")
def broadcast_stop(
    profile: str | None = typer.Option(None, "--profile", "-p", help="Stream profile name"),
) -> None:
    """Stop active broadcast."""
    not_implemented("broadcast stop", phase=4)


@broadcast_app.command("status")
def broadcast_status() -> None:
    """Show active broadcast status."""
    not_implemented("broadcast status", phase=4)

