"""Async SQLite database connection management for Stream CLI."""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Any

import aiosqlite

logger = logging.getLogger(__name__)


class DatabaseError(Exception):
    """Base exception for database operations."""


class DatabaseConnectionError(DatabaseError):
    """Raised when database connection fails."""


class Database:
    """Async SQLite database wrapper with WAL mode and dict-row support.

    Manages a single aiosqlite connection with WAL mode enabled for
    concurrent reads. Provides convenience methods for common query
    patterns and automatic schema initialization on first connect.

    Args:
        db_path: Path to the SQLite database file. Parent directories
            are created automatically.

    Example:
        ```python
        async with Database("/opt/stream/database/stream.db") as db:
            row = await db.fetch_one(
                "SELECT * FROM stream_profiles WHERE name = ?",
                ("my_profile",),
            )
        ```
    """

    def __init__(self, db_path: str | Path) -> None:
        self._db_path = Path(db_path)
        self._connection: aiosqlite.Connection | None = None
        self._lock = asyncio.Lock()

    @property
    def db_path(self) -> Path:
        """Return the database file path."""
        return self._db_path

    @property
    def is_connected(self) -> bool:
        """Return whether the database connection is active."""
        return self._connection is not None

    async def connect(self) -> None:
        """Open the database connection and configure WAL mode.

        Creates parent directories and the database file if they don't
        exist. Enables WAL journal mode and foreign keys.

        Raises:
            DatabaseConnectionError: If connection cannot be established.
        """
        if self._connection is not None:
            logger.debug("Database already connected at %s", self._db_path)
            return

        try:
            self._db_path.parent.mkdir(parents=True, exist_ok=True)

            self._connection = await aiosqlite.connect(str(self._db_path))
            self._connection.row_factory = aiosqlite.Row

            # Enable WAL mode for concurrent reads
            await self._connection.execute("PRAGMA journal_mode=WAL")
            # Enable foreign key constraints
            await self._connection.execute("PRAGMA foreign_keys=ON")
            # Reasonable busy timeout (5 seconds)
            await self._connection.execute("PRAGMA busy_timeout=5000")

            logger.info("Database connected at %s", self._db_path)

            # Initialize schema on first connection
            from stream.database.schema import initialize_schema

            await initialize_schema(self)

        except Exception as exc:
            self._connection = None
            msg = f"Failed to connect to database at {self._db_path}: {exc}"
            logger.error(msg)
            raise DatabaseConnectionError(msg) from exc

    async def disconnect(self) -> None:
        """Close the database connection gracefully."""
        if self._connection is not None:
            try:
                await self._connection.close()
                logger.info("Database disconnected from %s", self._db_path)
            except Exception as exc:
                logger.warning("Error closing database connection: %s", exc)
            finally:
                self._connection = None

    def _ensure_connected(self) -> aiosqlite.Connection:
        """Return the active connection or raise.

        Returns:
            The active aiosqlite connection.

        Raises:
            DatabaseConnectionError: If not connected.
        """
        if self._connection is None:
            raise DatabaseConnectionError(
                "Database is not connected. Call connect() or use as async context manager."
            )
        return self._connection

    async def execute(self, sql: str, params: tuple[Any, ...] = ()) -> aiosqlite.Cursor:
        """Execute a single SQL statement.

        Args:
            sql: SQL statement to execute.
            params: Parameter tuple for parameterized queries.

        Returns:
            The aiosqlite cursor after execution.

        Raises:
            DatabaseError: If the query fails.
        """
        conn = self._ensure_connected()
        try:
            cursor = await conn.execute(sql, params)
            await conn.commit()
            return cursor
        except aiosqlite.Error as exc:
            msg = f"Database execute error: {exc}"
            logger.error(msg)
            raise DatabaseError(msg) from exc

    async def execute_many(self, sql: str, params_list: list[tuple[Any, ...]]) -> None:
        """Execute a SQL statement with multiple parameter sets.

        Args:
            sql: SQL statement to execute.
            params_list: List of parameter tuples.

        Raises:
            DatabaseError: If the query fails.
        """
        conn = self._ensure_connected()
        try:
            await conn.executemany(sql, params_list)
            await conn.commit()
        except aiosqlite.Error as exc:
            msg = f"Database execute_many error: {exc}"
            logger.error(msg)
            raise DatabaseError(msg) from exc

    async def fetch_one(self, sql: str, params: tuple[Any, ...] = ()) -> dict[str, Any] | None:
        """Execute a query and return the first row as a dict.

        Args:
            sql: SQL query to execute.
            params: Parameter tuple for parameterized queries.

        Returns:
            A dict representing the row, or None if no rows matched.

        Raises:
            DatabaseError: If the query fails.
        """
        conn = self._ensure_connected()
        try:
            cursor = await conn.execute(sql, params)
            row = await cursor.fetchone()
            if row is None:
                return None
            return dict(row)
        except aiosqlite.Error as exc:
            msg = f"Database fetch_one error: {exc}"
            logger.error(msg)
            raise DatabaseError(msg) from exc

    async def fetch_all(self, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        """Execute a query and return all rows as dicts.

        Args:
            sql: SQL query to execute.
            params: Parameter tuple for parameterized queries.

        Returns:
            A list of dicts, one per row. Empty list if no rows matched.

        Raises:
            DatabaseError: If the query fails.
        """
        conn = self._ensure_connected()
        try:
            cursor = await conn.execute(sql, params)
            rows = await cursor.fetchall()
            return [dict(row) for row in rows]
        except aiosqlite.Error as exc:
            msg = f"Database fetch_all error: {exc}"
            logger.error(msg)
            raise DatabaseError(msg) from exc

    async def transaction(self) -> _Transaction:
        """Start an explicit transaction context manager.

        Returns:
            An async context manager that commits on success and
            rolls back on exception.

        Example:
            ```python
            async with db.transaction():
                await db.execute("INSERT INTO ...", (...))
                await db.execute("UPDATE ...", (...))
            ```
        """
        return _Transaction(self._ensure_connected())

    async def __aenter__(self) -> Database:
        """Enter the async context manager, connecting to the database."""
        await self.connect()
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: object,
    ) -> None:
        """Exit the async context manager, disconnecting from the database."""
        await self.disconnect()


class _Transaction:
    """Async context manager for explicit database transactions.

    Commits on clean exit, rolls back on exception.
    """

    def __init__(self, connection: aiosqlite.Connection) -> None:
        self._connection = connection

    async def __aenter__(self) -> _Transaction:
        await self._connection.execute("BEGIN")
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: object,
    ) -> None:
        if exc_type is not None:
            await self._connection.execute("ROLLBACK")
            logger.debug("Transaction rolled back due to %s: %s", exc_type.__name__, exc_val)
        else:
            await self._connection.commit()
