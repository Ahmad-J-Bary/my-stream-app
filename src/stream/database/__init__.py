"""Database management package."""

from __future__ import annotations

from stream.database.connection import Database, DatabaseConnectionError, DatabaseError
from stream.database.repositories import (
    ModerationEventRepository,
    ProfileRepository,
    TargetRepository,
)
from stream.database.schema import SCHEMA_VERSION, get_schema_version, initialize_schema

__all__ = [
    "Database",
    "DatabaseConnectionError",
    "DatabaseError",
    "ModerationEventRepository",
    "ProfileRepository",
    "SCHEMA_VERSION",
    "TargetRepository",
    "get_schema_version",
    "initialize_schema",
]
