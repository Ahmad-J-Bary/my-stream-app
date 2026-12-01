"""CLI commands for application configuration management."""

from __future__ import annotations

from typing import Any

import typer
from pydantic import ValidationError
from rich.table import Table

from stream.cli.helpers import console, get_config_manager, print_error, print_success

config_app = typer.Typer(no_args_is_help=True)


def _flatten_dict(data: dict[str, Any], prefix: str = "") -> list[tuple[str, Any]]:
    """Flatten a nested dict into ``(dot.key, value)`` pairs."""
    items: list[tuple[str, Any]] = []
    for k, v in data.items():
        full_key = f"{prefix}.{k}" if prefix else str(k)
        if isinstance(v, dict):
            items.extend(_flatten_dict(v, full_key))
        else:
            items.append((full_key, v))
    return items


@config_app.command("show")
def config_show(
    section: str | None = typer.Argument(None, help="Config section to show (e.g. obs, capture)"),
) -> None:
    """Display current configuration."""
    manager = get_config_manager()
    data = manager.get_config().model_dump(mode="json")

    if section is not None:
        if section not in data:
            valid = ", ".join(sorted(data.keys()))
            print_error(f"Unknown configuration section '{section}'. Valid sections: {valid}")
            raise typer.Exit(code=1)
        target_data: dict[str, Any] = {section: data[section]}
        title = f"Configuration — {section}"
    else:
        target_data = data
        title = f"Configuration ({manager.get_config_path()})"

    table = Table(title=title, show_lines=False)
    table.add_column("Key", style="cyan", no_wrap=True)
    table.add_column("Value", style="white")

    for key, val in _flatten_dict(target_data):
        table.add_row(key, str(val))

    console.print(table)


@config_app.command("get")
def config_get(
    key: str = typer.Argument(..., help="Config key (dot-notation, e.g. obs.host)"),
) -> None:
    """Get a configuration value."""
    manager = get_config_manager()
    try:
        value = manager.get(key)
    except KeyError as exc:
        print_error(str(exc))
        raise typer.Exit(code=1) from exc

    console.print(f"[cyan]{key}[/cyan] = {value}")


@config_app.command("set")
def config_set(
    key: str = typer.Argument(..., help="Config key (dot-notation, e.g. obs.host)"),
    value: str = typer.Argument(..., help="New value"),
) -> None:
    """Set a configuration value."""
    manager = get_config_manager()
    try:
        manager.set(key, value)
        resolved = manager.get(key)
    except KeyError as exc:
        print_error(str(exc))
        raise typer.Exit(code=1) from exc
    except ValidationError as exc:
        print_error(f"Invalid value for '{key}': {exc}")
        raise typer.Exit(code=1) from exc

    print_success(f"Set [cyan]{key}[/cyan] = {resolved}")


@config_app.command("validate")
def config_validate() -> None:
    """Validate all configuration files."""
    manager = get_config_manager()
    errors = manager.validate()
    if errors:
        print_error("\n".join(errors), title="Configuration Validation Failed")
        raise typer.Exit(code=1)
    print_success(f"Configuration is valid ({manager.get_config_path()})")

