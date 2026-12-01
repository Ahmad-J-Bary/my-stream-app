"""CLI stub commands for AI content moderation (Phase 3)."""

from __future__ import annotations

import typer

from stream.cli.helpers import not_implemented

moderation_app = typer.Typer(no_args_is_help=True)


@moderation_app.command("status")
def moderation_status() -> None:
    """Show AI moderation engine status."""
    not_implemented("moderation status", phase=3)


@moderation_app.command("test")
def moderation_test(
    image_path: str = typer.Argument(..., help="Path to image frame to test"),
) -> None:
    """Run moderation models on a test image."""
    not_implemented(f"moderation test ({image_path})", phase=3)


@moderation_app.command("events")
def moderation_events(
    profile: str | None = typer.Option(None, "--profile", "-p", help="Filter by profile"),
) -> None:
    """List recorded moderation events."""
    not_implemented("moderation events", phase=3)

