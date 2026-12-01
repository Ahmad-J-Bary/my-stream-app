"""OBS Studio integration package."""

from stream.obs.cdp import OBSCDPClient, find_obs_executable, launch_obs_process
from stream.obs.controller import OBSController
from stream.obs.exceptions import (
    OBSAuthenticationError,
    OBSConnectionError,
    OBSError,
    OBSRequestError,
)
from stream.obs.platforms import (
    PlatformProfile,
    detect_platform,
    get_clean_css,
    get_clean_js,
    get_probe_js,
    list_platforms,
)

__all__ = [
    "OBSAuthenticationError",
    "OBSCDPClient",
    "OBSConnectionError",
    "OBSController",
    "OBSError",
    "OBSRequestError",
    "PlatformProfile",
    "detect_platform",
    "find_obs_executable",
    "get_clean_css",
    "get_clean_js",
    "get_probe_js",
    "launch_obs_process",
    "list_platforms",
]
