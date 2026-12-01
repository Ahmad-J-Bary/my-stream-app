"""Tests for the database layer: connection, schema, and repositories."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator

from stream.database.connection import Database, DatabaseConnectionError, DatabaseError
from stream.database.repositories import (
    ModerationEventRepository,
    ProfileRepository,
    TargetRepository,
)
from stream.database.schema import SCHEMA_VERSION, get_schema_version
from stream.models import (
    BroadcastTarget,
    ModerationEvent,
    ProfileBroadcastConfig,
    ProfileMonitoringConfig,
    ProfileOBSConfig,
    StreamProfile,
)

if TYPE_CHECKING:
    from pathlib import Path


# ─── Fixtures ────────────────────────────────────────────────────────────────


@pytest.fixture
async def db(tmp_path: Path) -> AsyncGenerator[Database]:
    """Provide a connected Database instance with a fresh temp database."""
    db_path = tmp_path / "database" / "test.db"
    database = Database(db_path)
    await database.connect()
    yield database
    await database.disconnect()


@pytest.fixture
def sample_profile() -> StreamProfile:
    """Return a sample StreamProfile for testing."""
    return StreamProfile(
        name="test_stream",
        platform="twitch",
        source_url="https://twitch.tv/example",
        priority=50,
        enabled=True,
        obs=ProfileOBSConfig(scene="main_scene", profile="streaming"),
        broadcast=ProfileBroadcastConfig(target="twitch_main", delay=15.0),
        moderation_policy="default",
        monitoring=ProfileMonitoringConfig(interval=20, check_method="page_dom"),
        capture_quality="standard",
    )


@pytest.fixture
def sample_target() -> BroadcastTarget:
    """Return a sample BroadcastTarget for testing."""
    return BroadcastTarget(
        name="twitch_main",
        server_url="rtmps://live.twitch.tv/app",
        protocol="rtmps",
        stream_key_ref="twitch_stream_key",
        settings={"low_latency": True},
    )


@pytest.fixture
def sample_event() -> ModerationEvent:
    """Return a sample ModerationEvent for testing."""
    return ModerationEvent(
        session_id="session_001",
        timestamp=datetime(2026, 1, 15, 12, 0, 0),
        category="FEMALE_BREAST_EXPOSED",
        confidence=0.85,
        model="nudenet_v3_320n",
        action_taken="BLOCK",
        frame_reference="frame_00042.jpg",
    )


# ─── Connection & Schema Tests ──────────────────────────────────────────────


class TestDatabaseConnection:
    """Tests for Database connection and lifecycle."""

    async def test_connect_creates_database_file(self, tmp_path: Path) -> None:
        """Database file and parent directories are created on connect."""
        db_path = tmp_path / "sub" / "dir" / "stream.db"
        async with Database(db_path) as db:
            assert db_path.exists()
            assert db.is_connected

    async def test_disconnect(self, tmp_path: Path) -> None:
        """Database disconnects cleanly."""
        db_path = tmp_path / "stream.db"
        db = Database(db_path)
        await db.connect()
        assert db.is_connected
        await db.disconnect()
        assert not db.is_connected

    async def test_context_manager(self, tmp_path: Path) -> None:
        """Async context manager connects and disconnects."""
        db_path = tmp_path / "stream.db"
        async with Database(db_path) as db:
            assert db.is_connected
        assert not db.is_connected

    async def test_double_connect_is_safe(self, db: Database) -> None:
        """Calling connect() twice does not raise."""
        await db.connect()  # Already connected via fixture
        assert db.is_connected

    async def test_operations_without_connect_raise(self, tmp_path: Path) -> None:
        """Operations on a disconnected database raise DatabaseConnectionError."""
        db = Database(tmp_path / "stream.db")
        with pytest.raises(DatabaseConnectionError):
            await db.fetch_one("SELECT 1")


class TestSchema:
    """Tests for schema creation and version tracking."""

    async def test_schema_tables_created(self, db: Database) -> None:
        """All expected tables exist after schema initialization."""
        expected_tables = {
            "schema_version",
            "stream_profiles",
            "broadcast_targets",
            "capture_sessions",
            "recordings",
            "broadcast_sessions",
            "moderation_events",
            "moderation_policies",
            "scheduler_state",
        }
        rows = await db.fetch_all(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        )
        actual_tables = {row["name"] for row in rows}
        assert expected_tables.issubset(actual_tables), (
            f"Missing tables: {expected_tables - actual_tables}"
        )

    async def test_schema_version_is_set(self, db: Database) -> None:
        """Schema version is correctly set after initialization."""
        version = await get_schema_version(db)
        assert version == SCHEMA_VERSION

    async def test_schema_version_uninitialized(self, tmp_path: Path) -> None:
        """get_schema_version returns 0 for a database without the version table."""
        db_path = tmp_path / "empty.db"
        # Create a raw database without our schema
        import aiosqlite

        async with aiosqlite.connect(str(db_path)) as conn:
            await conn.execute("CREATE TABLE dummy (id INTEGER)")
            await conn.commit()

        # Open without auto-schema by using the lower-level connect
        db = Database(db_path)
        db._db_path = db_path
        import aiosqlite as _aiosqlite

        db._connection = await _aiosqlite.connect(str(db_path))
        db._connection.row_factory = _aiosqlite.Row
        try:
            version = await get_schema_version(db)
            assert version == 0
        finally:
            await db.disconnect()

    async def test_schema_idempotent(self, db: Database) -> None:
        """Running schema init twice does not error or change version."""
        from stream.database.schema import initialize_schema

        await initialize_schema(db)
        version = await get_schema_version(db)
        assert version == SCHEMA_VERSION


# ─── Profile Repository Tests ───────────────────────────────────────────────


class TestProfileRepository:
    """Tests for ProfileRepository CRUD operations."""

    async def test_create_and_get(
        self, db: Database, sample_profile: StreamProfile
    ) -> None:
        """Create a profile and retrieve it by name."""
        repo = ProfileRepository(db)
        await repo.create(sample_profile)

        result = await repo.get(sample_profile.name)
        assert result is not None
        assert result.name == sample_profile.name
        assert result.platform == "twitch"
        assert result.source_url == "https://twitch.tv/example"
        assert result.priority == 50
        assert result.enabled is True
        assert result.obs.scene == "main_scene"
        assert result.obs.profile == "streaming"
        assert result.broadcast.target == "twitch_main"
        assert result.broadcast.delay == 15.0
        assert result.moderation_policy == "default"
        assert result.monitoring.interval == 20
        assert result.capture_quality == "standard"

    async def test_get_nonexistent(self, db: Database) -> None:
        """Getting a nonexistent profile returns None."""
        repo = ProfileRepository(db)
        result = await repo.get("does_not_exist")
        assert result is None

    async def test_list_all(self, db: Database) -> None:
        """List all profiles, ordered by priority."""
        repo = ProfileRepository(db)

        profiles = [
            StreamProfile(
                name="low_prio", platform="youtube", source_url="https://yt.com/1", priority=200
            ),
            StreamProfile(
                name="high_prio", platform="twitch", source_url="https://twitch.tv/1", priority=10
            ),
            StreamProfile(
                name="mid_prio",
                platform="kick",
                source_url="https://kick.com/1",
                priority=100,
                enabled=False,
            ),
        ]
        for p in profiles:
            await repo.create(p)

        all_profiles = await repo.list_all()
        assert len(all_profiles) == 3
        assert all_profiles[0].name == "high_prio"
        assert all_profiles[1].name == "mid_prio"
        assert all_profiles[2].name == "low_prio"

    async def test_list_enabled_only(self, db: Database) -> None:
        """List only enabled profiles."""
        repo = ProfileRepository(db)

        await repo.create(
            StreamProfile(name="active", platform="twitch", source_url="https://t.tv/1")
        )
        await repo.create(
            StreamProfile(
                name="disabled", platform="twitch", source_url="https://t.tv/2", enabled=False
            )
        )

        enabled = await repo.list_all(enabled_only=True)
        assert len(enabled) == 1
        assert enabled[0].name == "active"

    async def test_update(self, db: Database, sample_profile: StreamProfile) -> None:
        """Update specific fields of a profile."""
        repo = ProfileRepository(db)
        await repo.create(sample_profile)

        await repo.update(sample_profile.name, priority=10, platform="youtube")

        updated = await repo.get(sample_profile.name)
        assert updated is not None
        assert updated.priority == 10
        assert updated.platform == "youtube"
        # Unchanged fields preserved
        assert updated.source_url == sample_profile.source_url

    async def test_update_no_fields_raises(self, db: Database) -> None:
        """Update with no fields raises DatabaseError."""
        repo = ProfileRepository(db)
        with pytest.raises(DatabaseError):
            await repo.update("any_name")

    async def test_delete(self, db: Database, sample_profile: StreamProfile) -> None:
        """Delete a profile removes it from the database."""
        repo = ProfileRepository(db)
        await repo.create(sample_profile)
        await repo.delete(sample_profile.name)

        result = await repo.get(sample_profile.name)
        assert result is None

    async def test_set_enabled(
        self, db: Database, sample_profile: StreamProfile
    ) -> None:
        """Enable and disable a profile."""
        repo = ProfileRepository(db)
        await repo.create(sample_profile)

        await repo.set_enabled(sample_profile.name, False)
        result = await repo.get(sample_profile.name)
        assert result is not None
        assert result.enabled is False

        await repo.set_enabled(sample_profile.name, True)
        result = await repo.get(sample_profile.name)
        assert result is not None
        assert result.enabled is True

    async def test_create_duplicate_raises(
        self, db: Database, sample_profile: StreamProfile
    ) -> None:
        """Creating a profile with a duplicate name raises DatabaseError."""
        repo = ProfileRepository(db)
        await repo.create(sample_profile)
        with pytest.raises(DatabaseError):
            await repo.create(sample_profile)


# ─── Target Repository Tests ────────────────────────────────────────────────


class TestTargetRepository:
    """Tests for TargetRepository CRUD operations."""

    async def test_create_and_get(
        self, db: Database, sample_target: BroadcastTarget
    ) -> None:
        """Create a target and retrieve it by name."""
        repo = TargetRepository(db)
        await repo.create(sample_target)

        result = await repo.get(sample_target.name)
        assert result is not None
        assert result.name == "twitch_main"
        assert result.server_url == "rtmps://live.twitch.tv/app"
        assert result.protocol == "rtmps"
        assert result.stream_key_ref == "twitch_stream_key"
        assert result.settings == {"low_latency": True}

    async def test_get_nonexistent(self, db: Database) -> None:
        """Getting a nonexistent target returns None."""
        repo = TargetRepository(db)
        result = await repo.get("does_not_exist")
        assert result is None

    async def test_list_all(self, db: Database) -> None:
        """List all broadcast targets, ordered by name."""
        repo = TargetRepository(db)

        targets = [
            BroadcastTarget(name="youtube_main", server_url="rtmp://yt.com"),
            BroadcastTarget(name="kick_main", server_url="rtmps://kick.com"),
            BroadcastTarget(name="twitch_main", server_url="rtmps://twitch.tv"),
        ]
        for t in targets:
            await repo.create(t)

        all_targets = await repo.list_all()
        assert len(all_targets) == 3
        assert all_targets[0].name == "kick_main"
        assert all_targets[1].name == "twitch_main"
        assert all_targets[2].name == "youtube_main"

    async def test_update(self, db: Database, sample_target: BroadcastTarget) -> None:
        """Update specific fields of a target."""
        repo = TargetRepository(db)
        await repo.create(sample_target)

        await repo.update(sample_target.name, server_url="rtmp://new.server.com")

        updated = await repo.get(sample_target.name)
        assert updated is not None
        assert updated.server_url == "rtmp://new.server.com"
        # Unchanged fields preserved
        assert updated.protocol == "rtmps"

    async def test_update_settings(
        self, db: Database, sample_target: BroadcastTarget
    ) -> None:
        """Update the settings dict (JSON serialization)."""
        repo = TargetRepository(db)
        await repo.create(sample_target)

        await repo.update(sample_target.name, settings={"bitrate": 6000, "low_latency": False})

        updated = await repo.get(sample_target.name)
        assert updated is not None
        assert updated.settings == {"bitrate": 6000, "low_latency": False}

    async def test_delete(self, db: Database, sample_target: BroadcastTarget) -> None:
        """Delete a target removes it from the database."""
        repo = TargetRepository(db)
        await repo.create(sample_target)
        await repo.delete(sample_target.name)

        result = await repo.get(sample_target.name)
        assert result is None

    async def test_create_duplicate_raises(
        self, db: Database, sample_target: BroadcastTarget
    ) -> None:
        """Creating a target with a duplicate name raises DatabaseError."""
        repo = TargetRepository(db)
        await repo.create(sample_target)
        with pytest.raises(DatabaseError):
            await repo.create(sample_target)


# ─── Moderation Event Repository Tests ───────────────────────────────────────


class TestModerationEventRepository:
    """Tests for ModerationEventRepository recording and querying."""

    async def test_record_returns_id(
        self, db: Database, sample_event: ModerationEvent
    ) -> None:
        """Recording an event returns a positive auto-generated ID."""
        repo = ModerationEventRepository(db)
        event_id = await repo.record(sample_event)
        assert event_id > 0

    async def test_list_by_session(self, db: Database) -> None:
        """List events for a specific session."""
        repo = ModerationEventRepository(db)

        events = [
            ModerationEvent(
                session_id="session_A",
                category="PASS",
                confidence=0.1,
                model="nudenet",
                action_taken="PASS",
            ),
            ModerationEvent(
                session_id="session_A",
                category="FEMALE_BREAST_EXPOSED",
                confidence=0.9,
                model="nudenet",
                action_taken="BLOCK",
            ),
            ModerationEvent(
                session_id="session_B",
                category="PASS",
                confidence=0.05,
                model="nudenet",
                action_taken="PASS",
            ),
        ]
        for e in events:
            await repo.record(e)

        session_a_events = await repo.list_by_session("session_A")
        assert len(session_a_events) == 2
        assert all(e.session_id == "session_A" for e in session_a_events)

        session_b_events = await repo.list_by_session("session_B")
        assert len(session_b_events) == 1

    async def test_list_by_session_empty(self, db: Database) -> None:
        """List events for a nonexistent session returns empty list."""
        repo = ModerationEventRepository(db)
        events = await repo.list_by_session("nonexistent")
        assert events == []

    async def test_list_recent(self, db: Database) -> None:
        """List recent events with limit."""
        repo = ModerationEventRepository(db)

        for i in range(10):
            await repo.record(
                ModerationEvent(
                    session_id=f"session_{i}",
                    category="PASS",
                    confidence=0.1,
                    model="nudenet",
                    action_taken="PASS",
                    timestamp=datetime(2026, 1, 15, 12, i, 0),
                )
            )

        recent = await repo.list_recent(limit=5)
        assert len(recent) == 5
        # Most recent first
        assert recent[0].timestamp > recent[-1].timestamp

    async def test_event_roundtrip_fields(
        self, db: Database, sample_event: ModerationEvent
    ) -> None:
        """All event fields survive a database roundtrip."""
        repo = ModerationEventRepository(db)
        event_id = await repo.record(sample_event)

        events = await repo.list_by_session(sample_event.session_id)
        assert len(events) == 1

        stored = events[0]
        assert stored.id == event_id
        assert stored.session_id == "session_001"
        assert stored.category == "FEMALE_BREAST_EXPOSED"
        assert stored.confidence == pytest.approx(0.85)
        assert stored.model == "nudenet_v3_320n"
        assert stored.action_taken == "BLOCK"
        assert stored.frame_reference == "frame_00042.jpg"
        assert stored.timestamp == datetime(2026, 1, 15, 12, 0, 0)

    async def test_event_without_frame_reference(self, db: Database) -> None:
        """Events with no frame_reference store NULL correctly."""
        repo = ModerationEventRepository(db)
        event = ModerationEvent(
            session_id="session_X",
            category="PASS",
            confidence=0.05,
            model="nudenet",
            action_taken="PASS",
            frame_reference=None,
        )
        await repo.record(event)

        events = await repo.list_by_session("session_X")
        assert len(events) == 1
        assert events[0].frame_reference is None
