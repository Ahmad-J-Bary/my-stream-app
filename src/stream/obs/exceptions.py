"""OBS-specific exception hierarchy."""

from __future__ import annotations


class OBSError(Exception):
    """Base exception for all OBS-related errors."""


class OBSConnectionError(OBSError):
    """Raised when OBS WebSocket connection fails or is lost."""


class OBSRequestError(OBSError):
    """Raised when an OBS WebSocket request fails."""

    def __init__(self, request_type: str, message: str, code: int | None = None) -> None:
        self.request_type = request_type
        self.code = code
        super().__init__(f"OBS request '{request_type}' failed: {message}")


class OBSAuthenticationError(OBSConnectionError):
    """Raised when OBS WebSocket authentication fails."""
