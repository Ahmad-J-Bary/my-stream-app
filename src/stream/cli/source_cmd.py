"""CLI stub commands for browser capture sources (Phase 2)."""

from __future__ import annotations

import typer

from stream.cli.helpers import not_implemented

source_app = typer.Typer(no_args_is_help=True)


@source_app.command("open")
def source_open(
    profile: str = typer.Option(..., "--profile", "-p", help="Stream profile name"),
) -> None:
    """Open managed browser for a stream profile."""
    not_implemented(f"source open (--profile {profile})", phase=2)


@source_app.command("close")
def source_close(
    profile: str = typer.Option(..., "--profile", "-p", help="Stream profile name"),
) -> None:
    """Close browser session for a stream profile."""
    not_implemented(f"source close (--profile {profile})", phase=2)


@source_app.command("inspect")
def source_inspect(
    profile: str = typer.Option(..., "--profile", "-p", help="Stream profile name"),
) -> None:
    """Inspect detected video player details."""
    not_implemented(f"source inspect (--profile {profile})", phase=2)


@source_app.command("status")
def source_status(
    profile: str = typer.Option(..., "--profile", "-p", help="Stream profile name"),
) -> None:
    """Check whether a stream source is live."""
    not_implemented(f"source status (--profile {profile})", phase=2)

