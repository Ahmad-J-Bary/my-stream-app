"""Shared data models, enums, and type definitions for Stream CLI."""

from __future__ import annotations

import enum
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

# ─── Enums ───────────────────────────────────────────────────────────────────


class BroadcastState(enum.StrEnum):
    """Broadcast session state machine states."""

    STOPPED = "STOPPED"
    INITIALIZING = "INITIALIZING"
    CAPTURING = "CAPTURING"
    MODERATING = "MODERATING"
    BUFFERING = "BUFFERING"
    READY = "READY"
    BROADCASTING = "BROADCASTING"
    SWITCHING = "SWITCHING"
    STOPPING = "STOPPING"
    VIOLATION = "VIOLATION"
    EMERGENCY_STOP = "EMERGENCY_STOP"
    COOLDOWN = "COOLDOWN"
    ERROR = "ERROR"


class CaptureMethod(enum.StrEnum):
    """Video capture strategy."""

    XVFB_DISPLAY = "xvfb_display"  # FFmpeg x11grab from Xvfb
    CDP_SCREENCAST = "cdp_screencast"  # Chrome DevTools Protocol
    DIRECT_STREAM = "direct_stream"  # Direct FFmpeg URL capture


class ModerationDecision(enum.StrEnum):
    """Moderation decision for a frame or segment."""

    PASS = "PASS"
    BLOCK = "BLOCK"
    PENDING = "PENDING"
    UNAVAILABLE = "UNAVAILABLE"


class SchedulerState(enum.StrEnum):
    """Priority scheduler states."""

    IDLE = "IDLE"
    EVALUATING = "EVALUATING"
    SELECTED = "SELECTED"
    STARTING = "STARTING"
    RUNNING = "RUNNING"
    SWITCHING = "SWITCHING"
    STOPPING = "STOPPING"
    ERROR = "ERROR"


class RecordingStatus(enum.StrEnum):
    """Recording session status."""

    RECORDING = "recording"
    PAUSED = "paused"
    STOPPED = "stopped"
    ERROR = "error"


class SessionStopReason(enum.StrEnum):
    """Why a session was stopped."""

    USER_REQUEST = "user_request"
    SOURCE_OFFLINE = "source_offline"
    MODERATION_VIOLATION = "moderation_violation"
    MODERATION_FAILURE = "moderation_failure"
    BROWSER_CRASH = "browser_crash"
    OBS_DISCONNECTION = "obs_disconnection"
    NETWORK_ERROR = "network_error"
    RESOURCE_LIMIT = "resource_limit"
    SCHEDULER_SWITCH = "scheduler_switch"
    SCHEDULE_END = "schedule_end"
    ERROR = "error"


# ─── Configuration Models ────────────────────────────────────────────────────


class OBSConfig(BaseModel):
    """OBS WebSocket connection configuration."""

    host: str = "127.0.0.1"
    port: int = 4455
    cdp_port: int = 0
    password_ref: str = "obs_websocket_password"
    reconnect_interval: int = 5
    health_check_interval: int = 10


class CaptureProfile(BaseModel):
    """Video capture quality profile."""

    resolution: str = "1280x720"
    fps: int = 30
    video_bitrate: str = "2500k"
    audio_bitrate: str = "128k"
    encoder: str = "libx264"
    preset: str = "veryfast"


class CaptureConfig(BaseModel):
    """Capture engine configuration."""

    default_resolution: str = "1280x720"
    default_fps: int = 30
    xvfb_display: str = ":99"
    xvfb_screen: str = "0"
    profiles: dict[str, CaptureProfile] = Field(default_factory=lambda: {
        "low": CaptureProfile(
            resolution="854x480",
            fps=24,
            video_bitrate="1500k",
            audio_bitrate="96k",
        ),
        "standard": CaptureProfile(
            resolution="1280x720",
            fps=30,
            video_bitrate="2500k",
            audio_bitrate="128k",
        ),
    })


class ModerationThresholds(BaseModel):
    """Confidence thresholds for moderation labels."""

    FEMALE_GENITALIA_EXPOSED: float = 0.6
    MALE_GENITALIA_EXPOSED: float = 0.6
    FEMALE_BREAST_EXPOSED: float = 0.7
    ANUS_EXPOSED: float = 0.6
    nsfw_score: float = 0.8


class ModerationTemporalConfig(BaseModel):
    """Temporal analysis settings for moderation."""

    consecutive_frames_to_block: int = 1
    consecutive_frames_to_resume: int = 15


class ModerationConfig(BaseModel):
    """AI moderation engine configuration."""

    enabled: bool = True
    fail_closed: bool = True
    sampling_fps: float = 3.0
    primary_model: str = "nudenet_v3_320n"
    secondary_model: str | None = "opennsfw2"
    default_policy: str = "default"
    thresholds: ModerationThresholds = Field(default_factory=ModerationThresholds)
    temporal: ModerationTemporalConfig = Field(default_factory=ModerationTemporalConfig)


class BroadcastConfig(BaseModel):
    """Broadcasting configuration."""

    default_delay: float = 10.0
    min_delay: float = 5.0
    max_delay: float = 120.0


class SchedulerConfig(BaseModel):
    """Priority scheduler configuration."""

    enabled: bool = False
    max_broadcasts: int = 1
    max_browser_sessions: int = 3
    max_captures: int = 2
    max_recordings: int = 2
    polling_interval: int = 30
    switch_cooldown: int = 60
    min_broadcast_time: int = 120
    status_debounce_count: int = 3


class StorageConfig(BaseModel):
    """Storage and retention configuration."""

    recordings_dir: str = "/opt/stream/recordings"
    max_recording_duration: int = 14400
    retention_days: int = 30
    min_free_disk_gb: int = 10


class ResourceConfig(BaseModel):
    """Resource monitoring limits."""

    max_cpu_percent: int = 80
    max_ram_percent: int = 85
    max_gpu_percent: int = 90
    monitor_interval: int = 15


class GeneralConfig(BaseModel):
    """General application configuration."""

    data_dir: str = "/opt/stream"
    log_level: str = "INFO"
    log_format: str = "json"


class AppConfig(BaseModel):
    """Root application configuration — maps to config.toml."""

    general: GeneralConfig = Field(default_factory=GeneralConfig)
    obs: OBSConfig = Field(default_factory=OBSConfig)
    capture: CaptureConfig = Field(default_factory=CaptureConfig)
    moderation: ModerationConfig = Field(default_factory=ModerationConfig)
    broadcast: BroadcastConfig = Field(default_factory=BroadcastConfig)
    scheduler: SchedulerConfig = Field(default_factory=SchedulerConfig)
    storage: StorageConfig = Field(default_factory=StorageConfig)
    resources: ResourceConfig = Field(default_factory=ResourceConfig)


# ─── Profile Models ──────────────────────────────────────────────────────────


class ProfileOBSConfig(BaseModel):
    """OBS settings within a stream profile."""

    scene: str = ""
    profile: str = ""


class ProfileBroadcastConfig(BaseModel):
    """Broadcast settings within a stream profile."""

    target: str = ""
    delay: float = 10.0


class ProfileMonitoringConfig(BaseModel):
    """Monitoring settings within a stream profile."""

    interval: int = 30
    check_method: str = "page_dom"


class StreamProfile(BaseModel):
    """Complete stream profile configuration."""

    name: str
    platform: str
    source_url: str
    priority: int = 100
    enabled: bool = True
    obs: ProfileOBSConfig = Field(default_factory=ProfileOBSConfig)
    broadcast: ProfileBroadcastConfig = Field(default_factory=ProfileBroadcastConfig)
    moderation_policy: str = "default"
    monitoring: ProfileMonitoringConfig = Field(default_factory=ProfileMonitoringConfig)
    capture_quality: str = "standard"
    created_at: datetime = Field(default_factory=datetime.now)
    updated_at: datetime = Field(default_factory=datetime.now)


# ─── Broadcast Target ────────────────────────────────────────────────────────


class BroadcastTarget(BaseModel):
    """RTMP/RTMPS broadcast destination."""

    name: str
    server_url: str = ""
    protocol: str = "rtmps"
    stream_key_ref: str = ""  # Reference to secrets store
    settings: dict[str, Any] = Field(default_factory=dict)


# ─── OBS Status Models ───────────────────────────────────────────────────────


class OBSConnectionStatus(BaseModel):
    """OBS WebSocket connection status."""

    connected: bool = False
    obs_version: str = ""
    websocket_version: str = ""
    platform: str = ""
    available_requests: int = 0


class OBSStats(BaseModel):
    """OBS runtime statistics."""

    cpu_usage: float = 0.0
    memory_usage: float = 0.0
    active_fps: float = 0.0
    render_total_frames: int = 0
    render_skipped_frames: int = 0
    output_total_frames: int = 0
    output_skipped_frames: int = 0


class OBSStreamStatus(BaseModel):
    """OBS streaming status."""

    active: bool = False
    reconnecting: bool = False
    time_code: str = ""
    bytes_sent: int = 0
    total_frames: int = 0
    dropped_frames: int = 0
    congestion: float = 0.0


# ─── Moderation Event ────────────────────────────────────────────────────────


class ModerationEvent(BaseModel):
    """Record of a moderation decision."""

    id: int | None = None
    session_id: str = ""
    timestamp: datetime = Field(default_factory=datetime.now)
    category: str = ""
    confidence: float = 0.0
    model: str = ""
    action_taken: str = ""
    frame_reference: str | None = None

