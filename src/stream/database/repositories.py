"""Repository classes for database entity CRUD operations."""

from __future__ import annotations

import json
import logging
from datetime import datetime
from typing import Any

from stream.database.connection import Database, DatabaseError
from stream.models import (
    BroadcastTarget,
    ModerationEvent,
    ProfileBroadcastConfig,
    ProfileMonitoringConfig,
    ProfileOBSConfig,
    StreamProfile,
)

logger = logging.getLogger(__name__)


class ProfileRepository:
    """CRUD for stream profiles in the database.

    Maps between the StreamProfile Pydantic model and the flat
    ``stream_profiles`` table, handling nested config objects.

    Args:
        db: A connected Database instance.
    """

    def __init__(self, db: Database) -> None:
        self._db = db

    async def create(self, profile: StreamProfile) -> None:
        """Insert a new stream profile.

        Args:
            profile: The StreamProfile to persist.

        Raises:
            DatabaseError: If the profile name already exists or insert fails.
        """
        await self._db.execute(
            """
            INSERT INTO stream_profiles (
                name, platform, source_url, priority, enabled,
                obs_scene, obs_profile,
                broadcast_target, broadcast_delay,
                moderation_policy,
                monitoring_interval, monitoring_method,
                capture_quality, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                profile.name,
                profile.platform,
                profile.source_url,
                profile.priority,
                int(profile.enabled),
                profile.obs.scene,
                profile.obs.profile,
                profile.broadcast.target,
                profile.broadcast.delay,
                profile.moderation_policy,
                profile.monitoring.interval,
                profile.monitoring.check_method,
                profile.capture_quality,
                profile.created_at.isoformat(),
                profile.updated_at.isoformat(),
            ),
        )
        logger.info("Created profile: %s", profile.name)

    async def get(self, name: str) -> StreamProfile | None:
        """Retrieve a stream profile by name.

        Args:
            name: The unique profile name.

        Returns:
            The StreamProfile if found, or None.
        """
        row = await self._db.fetch_one(
            "SELECT * FROM stream_profiles WHERE name = ?",
            (name,),
        )
        if row is None:
            return None
        return self._row_to_profile(row)

    async def list_all(self, enabled_only: bool = False) -> list[StreamProfile]:
        """List all stream profiles, optionally filtering by enabled status.

        Args:
            enabled_only: If True, only return enabled profiles.

        Returns:
            List of StreamProfile objects ordered by priority (ascending).
        """
        if enabled_only:
            rows = await self._db.fetch_all(
                "SELECT * FROM stream_profiles WHERE enabled = 1 ORDER BY priority ASC"
            )
        else:
            rows = await self._db.fetch_all(
                "SELECT * FROM stream_profiles ORDER BY priority ASC"
            )
        return [self._row_to_profile(row) for row in rows]

    async def update(self, name: str, **fields: object) -> None:
        """Update specific fields of a stream profile.

        Supports both top-level fields and nested config fields using
        dot notation in the column mapping.

        Args:
            name: The profile name to update.
            **fields: Column-value pairs to update. Keys must match
                column names in the stream_profiles table.

        Raises:
            DatabaseError: If the update fails or no fields provided.
        """
        if not fields:
            raise DatabaseError("No fields provided for update")

        # Always bump updated_at
        fields["updated_at"] = datetime.now().isoformat()

        set_clause = ", ".join(f"{col} = ?" for col in fields)
        values = tuple(fields.values()) + (name,)

        await self._db.execute(
            f"UPDATE stream_profiles SET {set_clause} WHERE name = ?",  # noqa: S608
            values,
        )
        logger.info("Updated profile '%s': %s", name, list(fields.keys()))

    async def delete(self, name: str) -> None:
        """Delete a stream profile by name.

        Args:
            name: The profile name to delete.
        """
        await self._db.execute(
            "DELETE FROM stream_profiles WHERE name = ?",
            (name,),
        )
        logger.info("Deleted profile: %s", name)

    async def set_enabled(self, name: str, enabled: bool) -> None:
        """Enable or disable a stream profile.

        Args:
            name: The profile name.
            enabled: Whether the profile should be enabled.
        """
        await self.update(name, enabled=int(enabled))

    @staticmethod
    def _row_to_profile(row: dict[str, Any]) -> StreamProfile:
        """Convert a database row dict to a StreamProfile model.

        Args:
            row: Dict from fetch_one/fetch_all.

        Returns:
            A StreamProfile instance.
        """
        return StreamProfile(
            name=row["name"],
            platform=row["platform"],
            source_url=row["source_url"],
            priority=row["priority"],
            enabled=bool(row["enabled"]),
            obs=ProfileOBSConfig(
                scene=row["obs_scene"],
                profile=row["obs_profile"],
            ),
            broadcast=ProfileBroadcastConfig(
                target=row["broadcast_target"],
                delay=row["broadcast_delay"],
            ),
            moderation_policy=row["moderation_policy"],
            monitoring=ProfileMonitoringConfig(
                interval=row["monitoring_interval"],
                check_method=row["monitoring_method"],
            ),
            capture_quality=row["capture_quality"],
            created_at=datetime.fromisoformat(row["created_at"]),
            updated_at=datetime.fromisoformat(row["updated_at"]),
        )


class TargetRepository:
    """CRUD for broadcast targets in the database.

    Args:
        db: A connected Database instance.
    """

    def __init__(self, db: Database) -> None:
        self._db = db

    async def create(self, target: BroadcastTarget) -> None:
        """Insert a new broadcast target.

        Args:
            target: The BroadcastTarget to persist.

        Raises:
            DatabaseError: If the target name already exists or insert fails.
        """
        await self._db.execute(
            """
            INSERT INTO broadcast_targets
                (name, server_url, protocol, stream_key_ref, settings_json)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                target.name,
                target.server_url,
                target.protocol,
                target.stream_key_ref,
                json.dumps(target.settings),
            ),
        )
        logger.info("Created broadcast target: %s", target.name)

    async def get(self, name: str) -> BroadcastTarget | None:
        """Retrieve a broadcast target by name.

        Args:
            name: The unique target name.

        Returns:
            The BroadcastTarget if found, or None.
        """
        row = await self._db.fetch_one(
            "SELECT * FROM broadcast_targets WHERE name = ?",
            (name,),
        )
        if row is None:
            return None
        return self._row_to_target(row)

    async def list_all(self) -> list[BroadcastTarget]:
        """List all broadcast targets.

        Returns:
            List of BroadcastTarget objects ordered by name.
        """
        rows = await self._db.fetch_all(
            "SELECT * FROM broadcast_targets ORDER BY name ASC"
        )
        return [self._row_to_target(row) for row in rows]

    async def update(self, name: str, **fields: object) -> None:
        """Update specific fields of a broadcast target.

        Args:
            name: The target name to update.
            **fields: Column-value pairs to update. For ``settings``,
                pass a dict which will be JSON-serialized.

        Raises:
            DatabaseError: If the update fails or no fields provided.
        """
        if not fields:
            raise DatabaseError("No fields provided for update")

        # Serialize settings dict to JSON if present
        if "settings" in fields:
            fields["settings_json"] = json.dumps(fields.pop("settings"))

        set_clause = ", ".join(f"{col} = ?" for col in fields)
        values = tuple(fields.values()) + (name,)

        await self._db.execute(
            f"UPDATE broadcast_targets SET {set_clause} WHERE name = ?",  # noqa: S608
            values,
        )
        logger.info("Updated broadcast target '%s': %s", name, list(fields.keys()))

    async def delete(self, name: str) -> None:
        """Delete a broadcast target by name.

        Args:
            name: The target name to delete.
        """
        await self._db.execute(
            "DELETE FROM broadcast_targets WHERE name = ?",
            (name,),
        )
        logger.info("Deleted broadcast target: %s", name)

    @staticmethod
    def _row_to_target(row: dict[str, Any]) -> BroadcastTarget:
        """Convert a database row dict to a BroadcastTarget model.

        Args:
            row: Dict from fetch_one/fetch_all.

        Returns:
            A BroadcastTarget instance.
        """
        return BroadcastTarget(
            name=row["name"],
            server_url=row["server_url"],
            protocol=row["protocol"],
            stream_key_ref=row["stream_key_ref"],
            settings=json.loads(row["settings_json"]),
        )


class ModerationEventRepository:
    """Recording and querying moderation events.

    Args:
        db: A connected Database instance.
    """

    def __init__(self, db: Database) -> None:
        self._db = db

    async def record(self, event: ModerationEvent) -> int:
        """Record a new moderation event and return the assigned ID.

        Args:
            event: The ModerationEvent to persist. The ``id`` field
                is ignored; a new auto-increment ID is assigned.

        Returns:
            The auto-generated event ID.
        """
        cursor = await self._db.execute(
            """
            INSERT INTO moderation_events
                (session_id, timestamp, category, confidence, model, action_taken, frame_reference)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                event.session_id,
                event.timestamp.isoformat(),
                event.category,
                event.confidence,
                event.model,
                event.action_taken,
                event.frame_reference,
            ),
        )
        event_id = cursor.lastrowid or 0
        logger.debug(
            "Recorded moderation event #%d: session=%s category=%s action=%s",
            event_id,
            event.session_id,
            event.category,
            event.action_taken,
        )
        return event_id

    async def list_by_session(self, session_id: str) -> list[ModerationEvent]:
        """List all moderation events for a specific capture session.

        Args:
            session_id: The capture session ID to filter by.

        Returns:
            List of ModerationEvent objects ordered by timestamp ascending.
        """
        rows = await self._db.fetch_all(
            """
            SELECT * FROM moderation_events
            WHERE session_id = ?
            ORDER BY timestamp ASC
            """,
            (session_id,),
        )
        return [self._row_to_event(row) for row in rows]

    async def list_recent(self, limit: int = 50) -> list[ModerationEvent]:
        """List the most recent moderation events across all sessions.

        Args:
            limit: Maximum number of events to return (default 50).

        Returns:
            List of ModerationEvent objects ordered by timestamp descending.
        """
        rows = await self._db.fetch_all(
            """
            SELECT * FROM moderation_events
            ORDER BY timestamp DESC
            LIMIT ?
            """,
            (limit,),
        )
        return [self._row_to_event(row) for row in rows]

    @staticmethod
    def _row_to_event(row: dict[str, Any]) -> ModerationEvent:
        """Convert a database row dict to a ModerationEvent model.

        Args:
            row: Dict from fetch_one/fetch_all.

        Returns:
            A ModerationEvent instance.
        """
        return ModerationEvent(
            id=row["id"],
            session_id=row["session_id"],
            timestamp=datetime.fromisoformat(row["timestamp"]),
            category=row["category"],
            confidence=row["confidence"],
            model=row["model"],
            action_taken=row["action_taken"],
            frame_reference=row.get("frame_reference"),
        )
