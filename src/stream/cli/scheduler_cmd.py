"""CLI stub commands for the priority scheduler (Phase 5)."""

from __future__ import annotations

import typer

from stream.cli.helpers import not_implemented

scheduler_app = typer.Typer(no_args_is_help=True)


@scheduler_app.command("start")
def scheduler_start() -> None:
    """Start the priority source scheduler."""
    not_implemented("scheduler start", phase=5)


@scheduler_app.command("stop")
def scheduler_stop() -> None:
    """Stop the priority source scheduler."""
    not_implemented("scheduler stop", phase=5)


@scheduler_app.command("status")
def scheduler_status() -> None:
    """Show priority scheduler status."""
    not_implemented("scheduler status", phase=5)

