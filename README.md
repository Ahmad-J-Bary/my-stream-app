# Stream CLI

> **Terminal-Only Streaming Automation Platform**  
> Automated video capture, AI content moderation, delayed broadcasting, and priority-based source scheduling via OBS Studio WebSocket v5.

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python: 3.11+](https://img.shields.io/badge/Python-3.11%2B-blue.svg)](https://www.python.org/)
[![Status: Phase 1 Complete](https://img.shields.io/badge/Status-Phase%201%20Complete-brightgreen.svg)](#architecture--roadmap)

---

## Table of Contents

1. [Key Features](#key-features)
2. [Architecture & Roadmap](#architecture--roadmap)
3. [Installation](#installation)
4. [Headless / Pure CLI OBS WebSocket Configuration](#headless--pure-cli-obs-websocket-configuration)
5. [OBS Profile Management & Importing](#obs-profile-management--importing)
6. [Video Sources: Web Stream vs Local Media File](#video-sources-web-stream-vs-local-media-file)
7. [Stream Profiles & Broadcast Targets](#stream-profiles--broadcast-targets)
8. [Full Command Reference](#full-command-reference)
9. [End-to-End Walkthrough](#end-to-end-walkthrough)
10. [Development & Testing](#development--testing)

---

## Key Features

- **Pure Terminal / Headless Operation**: Zero GUI dependency. Can be installed, configured, and run completely on headless Linux VPS (Ubuntu) or Windows servers.
- **OBS Studio WebSocket v5 Integration**: Native async controller (`simpleobsws`) with auto-reconnect, secret masking in logs, scene management, profile switching, and live performance monitoring.
- **Automated WebSocket Server Provisioning**: Enable and configure the OBS WebSocket server directly from the command line (`stream obs enable-server`) without touching the OBS GUI.
- **OBS Profile Importing**: Import full OBS profile folders (containing encoder settings, resolution, bitrates, and service configs) directly from any directory (`stream obs import-profile`).
- **Flexible Video Sources**:
  - **Local Media Files**: Directly attach local video/audio files (`ffmpeg_source`) to OBS scenes with continuous looping and auto-restart.
  - **Web Livestreams**: Load and display web stream URLs (`browser_source`) or inspect the DOM via headless browser capture pipelines.
- **Encrypted & Masked Secrets**: Stream keys and WebSocket passwords are stored securely and automatically redacted from all terminal outputs, tables, and logs.
- **SQLite State & TOML Configuration**: Atomic database repository pattern with migrations and thread-safe TOML configuration management.

---

## Architecture & Roadmap

```
┌────────────────────────────────────────────────────────┐
│                       Stream CLI                       │
├───────────────┬────────────────────────┬───────────────┤
│ Configuration │   Database & Secrets   │   OBS WS v5   │
│ (TOML Engine) │ (SQLite + Data Access) │ (Controller)  │
└───────┬───────┴───────────┬────────────┴───────┬───────┘
        │                   │                    │
┌───────▼───────────────────▼────────────────────▼───────┐
│                    Target Engine                       │
│  [Xvfb / Browser] -> [AI Moderation] -> [RTMP Broadcast]│
└────────────────────────────────────────────────────────┘
```

- **Phase 1: Foundation (Completed)** — Project scaffolding, TOML configuration, encrypted secrets, SQLite schema/repositories, OBS WebSocket v5 controller, comprehensive test suite.
- **Phase 2: Video Capture Engine (Upcoming)** — Headless Playwright browser capture on Xvfb/CDP, OBS scene browser and local media linking, raw segment recording.
- **Phase 3: AI Moderation Pipeline (Upcoming)** — Frame extraction, NudeNet v3 ONNX inference, temporal scoring, fail-closed safety triggers.
- **Phase 4: Broadcast Engine & Delay Buffer (Upcoming)** — Circular memory/disk ring buffer, RTMP/RTMPS push, violation cut-off and emergency slate scene switching.
- **Phase 5: Priority Scheduler (Upcoming)** — Source priority evaluation, health probes, automated failover, dynamic switching.
- **Phase 6: Multi-Stream & Production (Upcoming)** — Cron schedules, multi-account rotation, systemd service daemon, resource telemetry.

---

## Installation

### Prerequisites

- Python **3.11** or newer (Python 3.11, 3.12, 3.13, 3.14).
- OBS Studio **28.0+** (includes native WebSocket v5 support).
- Virtual environment tool (`uv` recommended, or standard `venv`).

### 1. Using `uv` (Fastest)

```bash
# Clone the repository
git clone https://github.com/your-org/stream.git
cd stream

# Create virtual environment and install in editable mode with development tools
uv venv
source .venv/bin/activate  # On Windows: .venv\Scripts\activate
uv pip install -e ".[dev]"
```

### 2. Standard `pip` (Online)

```bash
python -m venv .venv
# On Windows:
.venv\Scripts\activate
# On Linux/macOS:
source .venv/bin/activate

pip install -e ".[dev]"
```

### 3. Offline / Pre-cached Installation

If your environment does not have direct internet access to `pypi.org` or is using pre-cached wheels:

```bash
pip install --no-build-isolation -e ".[dev]"
```

Verify installation:
```bash
stream version
stream --help
```

---

## Headless / Pure CLI OBS WebSocket Configuration

When running OBS on a remote Linux server (Ubuntu VPS) or a headless machine without a desktop monitor, you cannot use the OBS GUI menu (`Tools -> WebSocket Server Settings`). Stream CLI provides two ways to configure and activate the WebSocket server completely via the terminal.

### Method A: Stream CLI Command (Automated)

Run the built-in command:

```bash
stream obs enable-server --port 4455 --password "YourStrongPassword"
```

To enable without password authentication:
```bash
stream obs enable-server --port 4455 --no-auth
```

This command automatically:
1. Detects the correct platform config path for OBS WebSocket.
2. Creates the parent directories if they don't exist yet.
3. Generates or updates `config.json` with `server_enabled = true`.
4. Synchronizes your `stream-cli` config (`config.toml`) and secret store so `stream obs test` connects immediately without manual copying.

> [!NOTE]
> If OBS Studio is already running when you run this command, **restart OBS** so it loads the new configuration file from disk.

---

### Method B: Manual File Configuration

If configuring manually or via configuration management tools (Ansible, Docker, Shell scripts), write directly to the `config.json` file:

#### File Paths by Operating System:
- **Linux (Ubuntu VPS)**: `~/.config/obs-studio/plugin_config/obs-websocket/config.json`
- **Windows**: `%APPDATA%\obs-studio\plugin_config\obs-websocket\config.json`
- **macOS**: `~/Library/Application Support/obs-studio/plugin_config/obs-websocket/config.json`

#### JSON Format:
```json
{
  "alerts_enabled": false,
  "auth_required": true,
  "first_load": false,
  "server_enabled": true,
  "server_password": "YourStrongPassword",
  "server_port": 4455
}
```

---

### Running OBS in Headless Mode on a Linux VPS

On a Linux VPS without an X11 display, run OBS inside a virtual frame buffer (`xvfb`):

```bash
# 1. Install Xvfb
sudo apt-get install -y xvfb obs-studio

# 2. Configure WebSocket using stream-cli
stream obs enable-server --port 4455 --password "MySecretPassword"

# 3. Launch OBS with virtual screen
xvfb-run -a -s "-screen 0 1920x1080x24" obs &

# 4. Test connection
stream obs test
```

For OBS 30+, you can also launch directly with `--headless`:
```bash
obs --headless &
```

---

## OBS Profile Management & Importing

OBS profiles control video resolution, output canvas, FPS, video/audio encoders, bitrates, and streaming services.

### Where OBS Stores Profiles:
- **Windows**: `%APPDATA%\obs-studio\basic\profiles\<ProfileName>\`
- **Linux**: `~/.config/obs-studio/basic/profiles/<ProfileName>/`
- **macOS**: `~/Library/Application Support/obs-studio/basic/profiles/<ProfileName>/`

Inside a profile folder, OBS stores:
- `basic.ini` — Output canvas, base resolution, frame rate, renderer.
- `service.json` — Custom RTMP/RTMPS stream destination settings.
- `streamEncoder.json` — Video encoder settings (bitrate, keyint, preset).
- `recordEncoder.json` — Recording encoder settings.

### Importing an Existing Profile Folder

If you have an exported OBS profile folder (e.g. from a downloads directory such as `D:\Downloads\TangoProfile`):

```bash
# Import the profile folder into OBS and switch to it immediately
stream obs import-profile "D:\Downloads\TangoProfile" --name "TangoProfile" --switch
```

To overwrite an existing profile:
```bash
stream obs import-profile "D:\Downloads\TangoProfile" --name "TangoProfile" --overwrite --switch
```

### Managing OBS Profiles

```bash
# List all installed OBS profiles (* marks the currently active profile)
stream obs profiles

# Switch the active OBS profile
stream obs switch-profile "TangoProfile"
```

---

## Video Sources: Web Stream vs Local Media File

Stream CLI supports two primary video source models inside OBS Studio:

### 1. Local Media File (`ffmpeg_source`)

You can link a local video file (MP4, MKV, TS, MOV) directly to an OBS scene. With `--fit` (default `--scale-mode outer`), OBS zooms the source preserving aspect ratio until both width and height fill the entire canvas with zero black bars (use `--scale-mode inner` if you want letterboxing instead).

```bash
# Add a local video file, zoomed full-screen (--fit / --scale-mode outer) with looping
stream obs add-source --scene "raghood" --name "raghood_video" --type file --target "E:\My Projects\raghood.mp4" --create-scene --fit --loop --hw-decode

# Add without looping, fitted inside canvas (letterbox)
stream obs add-source --scene "MainScene" --name "IntroClip" --type file --target "D:\videos\intro.mp4" --no-loop --scale-mode inner
```

### 2. Web Livestream URL (`browser_source`)

For live web broadcasts (such as **Stripchat**, **Tango**, Twitch, or custom web players), you can inject a browser source into an OBS scene. By default (`--fit` + `--scale-mode outer` + `--clean`), the stream zooms full-screen inside the browser (`object-fit: cover`) and across the OBS canvas (`OBS_BOUNDS_SCALE_OUTER`) so neither width nor height falls short of the frame:

```bash
# Auto-detects Stripchat/Tango, strips UI, and zooms video full-screen
stream obs add-source --scene "nani" --name "nani_browser" --type browser --target "https://ar.stripchat.com/nani" --create-scene --fit --reroute-audio

# Preserve full aspect ratio with black bars instead of zooming/cropping
stream obs add-source --scene "nani" --name "nani_browser" --type browser --target "https://ar.stripchat.com/nani" --scale-mode inner

# Disable automatic clean-capture CSS/JS injection (keep raw page)
stream obs add-source --scene "meral21" --name "meral21_browser" --type browser --target "https://ar.stripchat.com/meral21" --no-clean

# Custom URL with explicit viewport and custom CSS
stream obs add-source --scene "MainScene" --name "WebStream" --type browser --target "https://example.com/live" --width 1920 --height 1080 --css "video { object-fit: cover; }"
```

#### Built-in Clean Capture Profiles (`--clean`, enabled by default):
- **Stripchat** (`stripchat.com`, `ar.stripchat.com`, ...): Automatically sets 1920×1080 viewport, hides `.visitors-agreement-modal` and page chrome via CSS, and fills the `<video>` player full-viewport (`object-fit: cover` in default `--scale-mode outer`, or `contain` with `--scale-mode inner`). When `--cdp-port` is configured (via `stream obs launch --cdp-port 9222`), also executes the JS `MutationObserver` age-agreement auto-clicker (`.btn-visitors-agreement-accept`) and video DOM cleaner directly inside the OBS browser source.
- **Tango** (`tango.me`, `www.tango.me`): Automatically sets 720×1280 portrait viewport, targets `[data-testid="content-stream"] canvas[data-player-type="tango"]`, strips chat/overlays, and scales the stream full-screen. When `--cdp-port` is enabled, also executes the responsive canvas fitter (`__restoreTangoMainCanvas`).

```bash
# Terminal-only full automation: launch OBS with CDP debugging enabled
stream obs launch --cdp-port 9222

# Add source with automatic CSS + live CDP JS cleanup/age-gate click
stream obs add-source --scene "meral21" --name "meral21_browser" --type browser --target "https://ar.stripchat.com/meral21" --cdp-port 9222

# Measure live video/canvas resolution & playback stats inside OBS
stream obs measure-source "meral21_browser" --cdp-port 9222
```

#### How Web Player Extraction Works (DOM Inspection — Phase 2):
In Phase 2, the automated capture pipeline uses headless Playwright:
1. Navigates to the broadcaster's authorized room URL.
2. Inspects the DOM structure (e.g. `video`, `iframe`, canvas player elements).
3. Extracts direct media playback elements or HLS/m3u8 stream manifests.
4. Feeds the clean, un-obstructed video player directly into OBS without page overlays, sidebars, or chat banners.

### Listing and Removing Sources

```bash
# List all inputs/sources currently configured in OBS
stream obs inputs

# Remove a source from OBS
stream obs remove-source "LocalPromo"
```

---

## Stream Profiles & Broadcast Targets

Stream CLI maintains an internal SQLite database linking your target livestream accounts to specific OBS profiles and scenes.

### Creating a Stream Profile

Using a web livestream:
```bash
stream profile create tango-vip \
  --platform tango \
  --url "https://tango.me/stream/example" \
  --priority 1 \
  --scene "Scene_Tango" \
  --obs-profile "TangoProfile" \
  --target "tango-rtmps" \
  --delay 10.0
```

Using a local video file:
```bash
stream profile create local-backup \
  --platform file \
  --file "D:\videos\backup_stream.mp4" \
  --priority 10 \
  --scene "Scene_Backup" \
  --target "tango-rtmps"
```

### Managing Stream Profiles

```bash
stream profile list              # List all profiles sorted by priority
stream profile show tango-vip    # View detailed profile configuration
stream profile disable tango-vip # Temporarily disable profile
stream profile enable tango-vip  # Re-enable profile
stream profile edit tango-vip --priority 5 # Update profile parameters
stream profile delete tango-vip  # Delete profile
```

### Managing Broadcast Targets (RTMP/RTMPS)

```bash
# Create an ingest target
stream target create tango-rtmps --server "rtmps://ingest.rtmp.tango.me:443/app"

# Set the stream key securely (prompt masks the input, never logged)
stream target set-key tango-rtmps

# View target details (stream key is automatically masked)
stream target show tango-rtmps

# List all configured targets
stream target list
```

### Assigning a Different Stream Key per Scene & Starting the Stream

In OBS Studio, a Stream Key (`service.json`) is bound to the active **OBS Profile**, not natively to individual scenes. Stream CLI gives you two clean ways to keep a **separate stream key for every Scene** entirely from the terminal:

#### Method A: Dedicated `stream target` (or `stream profile`) per Scene *(Recommended)*
Store each account's ingest URL and stream key under its own target, then pass `--scene` and `--target` (or `--stream-profile`) to `stream obs start-stream` — it switches to the scene, pushes that scene's exact stream key to OBS, and starts streaming:

```bash
# 1. Define a separate target + stream key for each scene
stream target create raghood-rtmps --server "rtmps://ingest.rtmp.tango.me/"
stream target set-key raghood-rtmps

stream target create nani-rtmps --server "rtmps://ingest.rtmp.tango.me/"
stream target set-key nani-rtmps

# 2. (Optional) Bind scene + OBS profile + target in a stream profile
stream profile create raghood-live --platform file --file "E:\My Projects\raghood.mp4" --scene "raghood" --obs-profile "TangoProfile" --target "raghood-rtmps"
stream profile create nani-live --platform stripchat --url "https://ar.stripchat.com/nani" --scene "nani" --obs-profile "TangoProfile" --target "nani-rtmps"

# 3. Start streaming scene 'raghood' with raghood's stream key
stream obs start-stream --scene raghood --target raghood-rtmps
# Or using the saved stream profile:
# stream obs start-stream --stream-profile raghood-live

# 4. Inspect active OBS stream configuration (key stays masked) & live stats
stream obs stream-info
stream obs status

# 5. Stop streaming before switching to 'nani' with a different stream key
stream obs stop-stream
stream obs start-stream --scene nani --target nani-rtmps
```

#### Method B: Dedicated OBS Profile per Scene
If you prefer OBS to persist each account's key directly inside its own OBS `service.json` profile folder:

```bash
# Clone/import a profile per account and save its stream key inside OBS
stream obs import-profile "D:\Downloads\TangoProfile" --name "Tango_Raghood" --overwrite
stream obs set-stream --obs-profile "Tango_Raghood" --target raghood-rtmps

stream obs import-profile "D:\Downloads\TangoProfile" --name "Tango_Nani" --overwrite
stream obs set-stream --obs-profile "Tango_Nani" --target nani-rtmps

# Start streaming any scene with its matching OBS profile
stream obs start-stream --obs-profile "Tango_Nani" --scene nani
```

> [!WARNING]
> OBS Studio rejects changes to stream keys, RTMP servers, or OBS profiles while a broadcast is actively live. Always run `stream obs stop-stream` before switching to a different stream key or OBS profile.

---

## Full Command Reference

### General Commands
| Command | Description |
|---|---|
| `stream setup` | Interactive wizard to initialize directories, config, and database |
| `stream setup --auto` | Non-interactive headless setup that auto-detects OBS WebSocket config |
| `stream status` | Overview of system status, database, config, and OBS connectivity |
| `stream version` | Print current package version |

### `stream config`
| Command | Description |
|---|---|
| `stream config show` | Display current active TOML configuration |
| `stream config get <KEY>` | Read a specific configuration value (e.g. `obs.host`) |
| `stream config set <KEY> <VAL>` | Update a specific configuration value |
| `stream config validate` | Validate configuration syntax and constraints |

### `stream obs`
| Command | Description |
|---|---|
| `stream obs test` | Test connection to OBS and print version & active scene count |
| `stream obs connect` | Quick handshake test against OBS WebSocket |
| `stream obs status` | Live performance metrics (FPS, CPU, memory, dropped frames) |
| `stream obs profiles` | List all available OBS profiles |
| `stream obs switch-profile <NAME>` | Switch the active OBS profile |
| `stream obs scenes` | List all scenes in OBS Studio |
| `stream obs switch-scene <NAME>` | Switch program scene |
| `stream obs server-info [OPTIONS]` | Read OBS WebSocket port/password from disk (no GUI needed) |
| `stream obs enable-server [OPTIONS]` | Enable & configure OBS WebSocket server on disk |
| `stream obs create-profile <NAME> [OPTIONS]` | Create a new OBS profile (online via WebSocket or offline on disk) |
| `stream obs import-profile <PATH> [OPTIONS]` | Import profile directory into OBS profiles store |
| `stream obs remove-profile <NAME>` | Remove an OBS profile |
| `stream obs create-scene <NAME>` | Create a scene in OBS (idempotent) |
| `stream obs remove-scene <NAME>` | Remove a scene from OBS |
| `stream obs launch [OPTIONS]` | Launch OBS Studio from CLI with `--remote-debugging-port` for JS/CDP automation |
| `stream obs add-source [OPTIONS]` | Add/update `file` or `browser` source (default full-screen zoom `--scale-mode outer` + clean CSS/CDP JS) |
| `stream obs measure-source <SRC>` | Measure live video/canvas resolution and playback telemetry via OBS CDP |
| `stream obs set-stream [OPTIONS]` | Configure OBS RTMP server & stream key (from `--target`, `--server`/`--key`, or prompt) |
| `stream obs stream-info` | Show active OBS profile, scene, RTMP server, masked stream key, and live state |
| `stream obs start-stream [OPTIONS]` | Switch scene/OBS profile, apply target stream key, and start streaming |
| `stream obs stop-stream` | Stop the active OBS broadcast |
| `stream obs remove-source <NAME>` | Remove a source/input from OBS |
| `stream obs inputs` | List all OBS inputs and their input kinds |

### `stream profile`
| Command | Description |
|---|---|
| `stream profile create <NAME> [OPTIONS]` | Create a new stream profile (`--url` or `--file`) |
| `stream profile list [--enabled]` | List stream profiles ordered by priority |
| `stream profile show <NAME>` | Display full configuration for a single profile |
| `stream profile enable <NAME>` | Enable a stream profile |
| `stream profile disable <NAME>` | Disable a stream profile |
| `stream profile edit <NAME> [OPTIONS]` | Edit profile priority, URLs, or target settings |
| `stream profile delete <NAME> [--yes]` | Delete a stream profile from database |

### `stream target`
| Command | Description |
|---|---|
| `stream target create <NAME> [OPTIONS]` | Register an RTMP/RTMPS broadcast target |
| `stream target list` | List all broadcast targets |
| `stream target show <NAME>` | View broadcast target details (masked key) |
| `stream target set-key <NAME>` | Set stream key securely via password prompt |
| `stream target delete <NAME> [--yes]` | Delete broadcast target |

---

## End-to-End Walkthrough

See **[WALKTHROUGH.md](WALKTHROUGH.md)** for a complete, copy-paste-ready
scenario that covers: discovering OBS WebSocket config from disk →
enabling the server → importing a TangoProfile → creating a browser
source scene (web livestream) → creating a local media source scene —
all from the terminal without opening OBS GUI.

---

## Development & Testing

Stream CLI maintains 100% type annotations, strict ruff linting, and comprehensive async unit/integration tests.

```bash
# Run test suite with pytest
pytest

# Run tests with code coverage report
pytest --cov=stream --cov-report=term-missing

# Lint codebase with Ruff
ruff check .

# Type check codebase with Mypy (strict mode)
mypy src/ tests/
```

---

## License

MIT License. See [LICENSE](LICENSE) for details.
