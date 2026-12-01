"""Shared helpers for CLI commands."""

from __future__ import annotations

import asyncio
import os
from pathlib import Path
from typing import TYPE_CHECKING, TypeVar

import typer
from rich.console import Console
from rich.panel import Panel
from rich.prompt import Confirm

from stream.config.manager import ConfigManager
from stream.config.secrets import SecretsManager
from stream.database.connection import Database

if TYPE_CHECKING:
    from collections.abc import Coroutine

T = TypeVar("T")

console = Console()
err_console = Console(stderr=True)


def get_default_data_dir() -> Path:
    """Resolve the default application data directory for the current OS.

    Respects the ``STREAM_DATA_DIR`` environment variable when set.
    """
    env_dir = os.environ.get("STREAM_DATA_DIR")
    if env_dir:
        return Path(env_dir)

    if os.name == "nt":
        local_app_data = os.environ.get("LOCALAPPDATA")
        base = Path(local_app_data) if local_app_data else Path.home() / "AppData" / "Local"
        return base / "stream-cli"

    prod_dir = Path("/opt/stream")
    if prod_dir.exists() and os.access(prod_dir, os.W_OK):
        return prod_dir

    return Path.home() / ".stream-cli"


def get_config_manager(data_dir: str | Path | None = None) -> ConfigManager:
    """Create and load a ``ConfigManager`` for the active data directory."""
    resolved = Path(data_dir) if data_dir is not None else get_default_data_dir()
    manager = ConfigManager(resolved)
    manager.load()
    return manager


def get_secrets_manager(data_dir: str | Path | None = None) -> SecretsManager:
    """Create a ``SecretsManager`` for the active data directory."""
    resolved = Path(data_dir) if data_dir is not None else get_default_data_dir()
    return SecretsManager(resolved)


def get_database(data_dir: str | Path | None = None) -> Database:
    """Create a ``Database`` instance (unconnected) for the active data directory."""
    resolved = Path(data_dir) if data_dir is not None else get_default_data_dir()
    return Database(resolved / "database" / "stream.db")


def run_async(coro: Coroutine[object, object, T]) -> T:
    """Run an async coroutine synchronously from a Typer command."""
    return asyncio.run(coro)


def print_error(message: str, title: str = "Error") -> None:
    """Display a formatted error panel on stderr."""
    err_console.print(Panel(message, title=title, border_style="red"))


def print_success(message: str) -> None:
    """Display a formatted success message."""
    console.print(f"[green]✓[/green] {message}")


def print_warning(message: str) -> None:
    """Display a formatted warning message."""
    console.print(f"[yellow]![/yellow] {message}")


def confirm_action(message: str, default: bool = False) -> bool:
    """Prompt the user to confirm a potentially destructive operation."""
    return Confirm.ask(message, default=default, console=console)


def mask_secret(value: str) -> str:
    """Mask a secret string, preserving only the last 4 characters."""
    return SecretsManager.mask(value)


def not_implemented(feature: str, phase: int) -> None:
    """Print a consistent placeholder notice for future-phase commands."""
    print_warning(f"{feature} is not yet implemented -- planned for Phase {phase}.")
    raise typer.Exit(code=0)
