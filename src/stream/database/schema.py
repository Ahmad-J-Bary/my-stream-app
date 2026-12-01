"""Database schema definition and migration for Stream CLI."""

from __future__ import annotations

import logging

from stream.database.connection import Database, DatabaseError

logger = logging.getLogger(__name__)

SCHEMA_VERSION = 1

SCHEMA_SQL = """\
-- ─── Schema Version Tracking ────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS schema_version (
    id              INTEGER PRIMARY KEY CHECK (id = 1),
    version         INTEGER NOT NULL DEFAULT 1,
    applied_at      TEXT    NOT NULL DEFAULT (datetime('now'))
);

-- ─── Stream Profiles ────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS stream_profiles (
    name                TEXT    PRIMARY KEY,
    platform            TEXT    NOT NULL,
    source_url          TEXT    NOT NULL,
    priority            INTEGER NOT NULL DEFAULT 100,
    enabled             INTEGER NOT NULL DEFAULT 1,
    obs_scene           TEXT    NOT NULL DEFAULT '',
    obs_profile         TEXT    NOT NULL DEFAULT '',
    broadcast_target    TEXT    NOT NULL DEFAULT '',
    broadcast_delay     REAL    NOT NULL DEFAULT 10.0,
    moderation_policy   TEXT    NOT NULL DEFAULT 'default',
    monitoring_interval INTEGER NOT NULL DEFAULT 30,
    monitoring_method   TEXT    NOT NULL DEFAULT 'page_dom',
    capture_quality     TEXT    NOT NULL DEFAULT 'standard',
    created_at          TEXT    NOT NULL DEFAULT (datetime('now')),
    updated_at          TEXT    NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_profiles_enabled ON stream_profiles(enabled);
CREATE INDEX IF NOT EXISTS idx_profiles_priority ON stream_profiles(priority);

-- ─── Broadcast Targets ──────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS broadcast_targets (
    name            TEXT PRIMARY KEY,
    server_url      TEXT NOT NULL DEFAULT '',
    protocol        TEXT NOT NULL DEFAULT 'rtmps',
    stream_key_ref  TEXT NOT NULL DEFAULT '',
    settings_json   TEXT NOT NULL DEFAULT '{}'
);

-- ─── Capture Sessions ───────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS capture_sessions (
    id              TEXT    PRIMARY KEY,
    profile_name    TEXT    NOT NULL,
    state           TEXT    NOT NULL DEFAULT 'STOPPED',
    capture_method  TEXT    NOT NULL DEFAULT 'xvfb_display',
    started_at      TEXT,
    stopped_at      TEXT,
    stop_reason     TEXT,
    error_message   TEXT,
    created_at      TEXT    NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (profile_name) REFERENCES stream_profiles(name) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_capture_sessions_profile ON capture_sessions(profile_name);
CREATE INDEX IF NOT EXISTS idx_capture_sessions_state ON capture_sessions(state);

-- ─── Recordings ─────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS recordings (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id      TEXT    NOT NULL,
    file_path       TEXT    NOT NULL,
    status          TEXT    NOT NULL DEFAULT 'recording',
    file_size_bytes INTEGER,
    duration_secs   REAL,
    started_at      TEXT    NOT NULL DEFAULT (datetime('now')),
    stopped_at      TEXT,
    FOREIGN KEY (session_id) REFERENCES capture_sessions(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_recordings_session ON recordings(session_id);

-- ─── Broadcast Sessions ─────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS broadcast_sessions (
    id              TEXT    PRIMARY KEY,
    session_id      TEXT    NOT NULL,
    target_name     TEXT    NOT NULL,
    state           TEXT    NOT NULL DEFAULT 'STOPPED',
    started_at      TEXT,
    stopped_at      TEXT,
    stop_reason     TEXT,
    bytes_sent      INTEGER NOT NULL DEFAULT 0,
    total_frames    INTEGER NOT NULL DEFAULT 0,
    dropped_frames  INTEGER NOT NULL DEFAULT 0,
    error_message   TEXT,
    created_at      TEXT    NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (session_id) REFERENCES capture_sessions(id) ON DELETE CASCADE,
    FOREIGN KEY (target_name) REFERENCES broadcast_targets(name) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_broadcast_sessions_session ON broadcast_sessions(session_id);
CREATE INDEX IF NOT EXISTS idx_broadcast_sessions_state ON broadcast_sessions(state);

-- ─── Moderation Events ──────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS moderation_events (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id      TEXT    NOT NULL,
    timestamp       TEXT    NOT NULL DEFAULT (datetime('now')),
    category        TEXT    NOT NULL DEFAULT '',
    confidence      REAL    NOT NULL DEFAULT 0.0,
    model           TEXT    NOT NULL DEFAULT '',
    action_taken    TEXT    NOT NULL DEFAULT '',
    frame_reference TEXT
);

CREATE INDEX IF NOT EXISTS idx_moderation_events_session ON moderation_events(session_id);
CREATE INDEX IF NOT EXISTS idx_moderation_events_timestamp ON moderation_events(timestamp);

-- ─── Moderation Policies ────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS moderation_policies (
    name            TEXT PRIMARY KEY,
    description     TEXT NOT NULL DEFAULT '',
    fail_closed     INTEGER NOT NULL DEFAULT 1,
    thresholds_json TEXT NOT NULL DEFAULT '{}',
    temporal_json   TEXT NOT NULL DEFAULT '{}',
    enabled         INTEGER NOT NULL DEFAULT 1,
    created_at      TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at      TEXT NOT NULL DEFAULT (datetime('now'))
);

-- ─── Scheduler State (singleton) ────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS scheduler_state (
    id                  INTEGER PRIMARY KEY CHECK (id = 1),
    state               TEXT    NOT NULL DEFAULT 'IDLE',
    active_profile      TEXT,
    active_session_id   TEXT,
    last_switch_at      TEXT,
    last_evaluation_at  TEXT,
    updated_at          TEXT    NOT NULL DEFAULT (datetime('now'))
);
"""


async def initialize_schema(db: Database) -> None:
    """Create all tables and set the schema version if not already set.

    This is called automatically on Database.connect(). It uses
    CREATE TABLE IF NOT EXISTS so it's safe to call repeatedly.

    Args:
        db: An already-connected Database instance.
    """
    logger.debug("Initializing database schema (version %d)", SCHEMA_VERSION)
    try:
        # Execute the full schema (all IF NOT EXISTS, so idempotent)
        conn = db._ensure_connected()
        await conn.executescript(SCHEMA_SQL)
        await conn.commit()

        # Seed the schema version row if it doesn't exist
        existing = await db.fetch_one("SELECT version FROM schema_version WHERE id = 1")
        if existing is None:
            await db.execute(
                "INSERT INTO schema_version (id, version) VALUES (1, ?)",
                (SCHEMA_VERSION,),
            )
            logger.info("Database schema v%d initialized", SCHEMA_VERSION)
        else:
            current = existing["version"]
            if current < SCHEMA_VERSION:
                logger.warning(
                    "Schema migration needed: v%d -> v%d (not yet implemented)",
                    current,
                    SCHEMA_VERSION,
                )
            else:
                logger.debug("Database schema is up to date (v%d)", current)

    except DatabaseError:
        raise
    except Exception as exc:
        msg = f"Failed to initialize database schema: {exc}"
        logger.error(msg)
        raise DatabaseError(msg) from exc


async def get_schema_version(db: Database) -> int:
    """Return the current schema version from the database.

    Args:
        db: An already-connected Database instance.

    Returns:
        The schema version integer, or 0 if the version table
        doesn't exist or has no rows.
    """
    try:
        row = await db.fetch_one("SELECT version FROM schema_version WHERE id = 1")
        if row is None:
            return 0
        return int(row["version"])
    except DatabaseError:
        return 0
