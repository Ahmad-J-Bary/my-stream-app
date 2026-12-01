# Stream CLI — End-to-End Walkthrough

> **Real scenario**: Configure OBS WebSocket from the terminal, import the
> TangoProfile, then create two scenes — one with a web browser source
> (Stripchat livestream) and one with a local media file — all without
> touching the OBS GUI.

## Prerequisites

| Item | Value used in this guide |
|------|--------------------------|
| OS | Windows 10/11 |
| OBS Studio | 33.0.3 (WebSocket v5.7.6 built-in) |
| OBS host | `10.102.75.87` (remote) or `127.0.0.1` (local) |
| WebSocket port | `4455` |
| WebSocket password | *(auto-generated or user-chosen)* |
| TangoProfile folder | `D:\Downloads\TangoProfile` |
| Local video file | `E:\My Projects\raghood.mp4` |

---

## Step 0 — Install & Verify

```powershell
cd E:\My Projects\stream
.venv\Scripts\activate
stream version
# → stream-cli 0.1.0
```

---

## Step 1 — Read the OBS WebSocket config from disk

Before connecting, discover the port and password OBS is already using.
No OBS GUI needed — this reads `%APPDATA%\obs-studio\plugin_config\obs-websocket\config.json`.

```powershell
stream obs server-info --show-password
```

Expected output:

```
┌─── OBS WebSocket Server Settings (On Disk) ───┐
│ Server Enabled  │ yes                          │
│ Server Port     │ 4455                         │
│ Auth Required   │ yes                          │
│ Server Password │ YourStrongPassword           │
└────────────────────────────────────────────────┘
```

> [!TIP]
> Add `--sync` to automatically update `stream-cli` config and secrets
> so all subsequent `stream obs` commands use the detected
> port/password:
>
> ```powershell
> stream obs server-info --show-password --sync
> ```

---

## Step 2 — Enable the WebSocket server (if not already enabled)

If OBS WebSocket is disabled (or the JSON config doesn't exist yet):

```powershell
stream obs enable-server --port 4455 --password "YourStrongPassword"
```

This will:
1. Write/update `config.json` with `server_enabled: true`.
2. Sync stream-cli's `config.toml` host/port and stored password
   automatically.

> [!NOTE]
> If OBS Studio was already running, **restart OBS** so it picks up
> the new `config.json`.

---

## Step 3 — Test the connection

```powershell
stream obs test
```

Expected output:

```
✓ Connected to OBS Studio 33.0.3
✓ WebSocket v5.7.6 (windows)
✓ Active profile: Untitled
✓ 2 scene(s) available
```

---

## Step 4 — Import and activate TangoProfile

The TangoProfile folder (`D:\Downloads\TangoProfile`) contains:
- `basic.ini` — 720×1280 portrait canvas, 30 fps, x264
- `service.json` — `rtmps://ingest.rtmp.tango.me/`
- `streamEncoder.json` — encoder bitrate/preset

Import it into OBS and switch to it in one command:

```powershell
stream obs import-profile "D:\Downloads\TangoProfile" --name "TangoProfile" --overwrite --switch
```

Verify it appears in the profile list:

```powershell
stream obs profiles
```

Expected output:

```
 OBS Profiles
┌──────────────┬────────┐
│ Profile      │ Active │
├──────────────┼────────┤
│ Untitled     │        │
│ TangoProfile │ ✓      │
└──────────────┴────────┘
```

---

## Step 5 — Create browser source scene (`nani` / `meral21`) with full-screen zoom

> [!NOTE]
> In OBS Studio, a scene and an input/source **cannot** share the exact same
> name. Either pass a distinct `--name` (like `nani_browser`), omit
> `--name` (auto-defaults to `<scene>_<type>`), or pass `--name nani`
> and `stream-cli` will automatically assign `nani_source`.
>
> For known platforms like **Stripchat** and **Tango**, `--clean` (enabled by
> default) automatically injects CSS that hides the age gate, chat, headers,
> and all page UI. And with `--fit` (default `--scale-mode outer`), both the
> browser player (`object-fit: cover`) and OBS canvas (`OBS_BOUNDS_SCALE_OUTER`)
> zoom cleanly until width and height fill the entire canvas — zero black bars.

```powershell
# Create the scene and add the browser source zoomed full-screen
stream obs add-source --scene nani --name nani_browser --type browser --target "https://ar.stripchat.com/nani" --create-scene --fit --reroute-audio --fps 30
```

What happens:
1. Scene `nani` is created (or reused if it already exists).
2. **Stripchat detected** → clean-capture CSS injected automatically.
3. Age-verification overlay hidden, all page chrome stripped.
4. A `browser_source` input named `nani_browser` with viewport 1920×1080.
5. The `<video>` element fills the viewport (`object-fit: cover`) and OBS zooms it (`OBS_BOUNDS_SCALE_OUTER`) cleanly across the 720×1280 canvas without black bars.
6. Browser audio is rerouted through the OBS Audio Mixer.

> [!TIP]
> Add `--scale-mode inner` if you prefer seeing the full uncropped video with black bars (letterbox).
> To skip CSS/JS cleanup and show the full page as-is, add `--no-clean`.
> For full **terminal-only JS automation** (auto-clicking Stripchat's 18+
> age-agreement button and running live DOM measurements), start OBS via
> `stream obs launch --cdp-port 9222` and pass `--cdp-port 9222` (or let
> `obs.cdp_port` sync automatically). You can also inspect live stream stats
> anytime with `stream obs measure-source nani_browser`.

---

## Step 6 — Create scene `raghood` with a zoomed local media source

```powershell
stream obs add-source --scene raghood --name raghood_video --type file --target "E:\My Projects\raghood.mp4" --create-scene --fit --loop --hw-decode
```

What happens:
1. Scene `raghood` is created (or reused if it already exists).
2. An `ffmpeg_source` input named `raghood_video` is created pointing to the
   local MP4 file.
3. Hardware decoding and looping are enabled.
4. `--fit` (default `--scale-mode outer`) zooms the video proportionally until both width and height fill the canvas edges cleanly with zero black bars.

---

## Step 7 — Verify scenes and sources

### List all scenes

```powershell
stream obs scenes
```

Expected output:

```
 OBS Scenes
┌────────┬────────────┐
│ Active │ Scene Name │
├────────┼────────────┤
│   *    │ raghood    │
│        │ nani       │
└────────┴────────────┘
```

### List all inputs/sources

```powershell
stream obs inputs
```

Expected output:

```
 OBS Inputs
┌───────────────┬────────────────┐
│ Input         │ Kind           │
├───────────────┼────────────────┤
│ nani_browser  │ browser_source │
│ raghood_video │ ffmpeg_source  │
└───────────────┴────────────────┘
```

---

## Step 8 — Configure a separate Stream Key for each Scene

OBS binds `service.json` (RTMP server + stream key) to the active **OBS Profile**, not to individual scenes. To broadcast `raghood` and `nani` to **two different Stream Keys**, choose either workflow below:

### Option A — Saved `stream target` per Scene *(Recommended)*

Register one broadcast target per scene and store each stream key encrypted in `stream-cli`:

```powershell
# Target + stream key for scene 'raghood'
stream target create raghood-target --server "rtmps://ingest.rtmp.tango.me/"
stream target set-key raghood-target
# (Prompt hides your input — key is never logged)

# Target + stream key for scene 'nani'
stream target create nani-target --server "rtmps://ingest.rtmp.tango.me/"
stream target set-key nani-target

# Inspect saved targets (only last 4 characters are shown)
stream target list
```

*(Optional)* Link each scene, OBS profile, and target into a reusable **Stream Profile**:

```powershell
stream profile create raghood-vip --platform file --file "E:\My Projects\raghood.mp4" --scene raghood --obs-profile TangoProfile --target raghood-target
stream profile create nani-vip --platform stripchat --url "https://ar.stripchat.com/nani" --scene nani --obs-profile TangoProfile --target nani-target
```

### Option B — Dedicated OBS Profile per Scene

If you want OBS to keep each key stored inside its own `service.json` profile folder:

```powershell
stream obs import-profile "D:\Downloads\TangoProfile" --name "Tango_Raghood" --overwrite
stream obs set-stream --obs-profile "Tango_Raghood" --target raghood-target

stream obs import-profile "D:\Downloads\TangoProfile" --name "Tango_Nani" --overwrite
stream obs set-stream --obs-profile "Tango_Nani" --target nani-target
```

Verify what OBS currently has configured (key is always masked):

```powershell
stream obs stream-info
```

---

## Step 9 — Start & Stop Streaming (`Start Streaming`)

> [!IMPORTANT]
> You **cannot** modify the stream key or switch OBS profiles while a broadcast
> is live. Always run `stream obs stop-stream` before starting with a different
> scene's stream key.

### Start streaming `raghood` with its own stream key

```powershell
# Using scene + target directly:
stream obs start-stream --scene raghood --target raghood-target

# Or using the linked stream profile (switches profile + pushes key + switches scene + starts):
# stream obs start-stream --stream-profile raghood-vip
```

### Monitor the live broadcast

```powershell
stream obs stream-info
stream obs status
```

### Switch cleanly to `nani` with `nani`'s own stream key

```powershell
# 1. Stop current broadcast
stream obs stop-stream

# 2. Start streaming scene 'nani' with nani's stream key
stream obs start-stream --scene nani --target nani-target
# Or if using Option B:
# stream obs start-stream --obs-profile "Tango_Nani" --scene nani
```

### Stop streaming when finished

```powershell
stream obs stop-stream
```

---

## Step 10 — Cleanup (optional)

```powershell
# Remove a source
stream obs remove-source raghood_video

# Remove a scene
stream obs remove-scene raghood

# Remove a profile
stream obs remove-profile TangoProfile
```

---

## Quick Reference — Full command chain (copy-paste for PowerShell)

```powershell
# 1. Discover & sync WebSocket config
stream obs server-info --show-password --sync

# 2. Launch OBS with CDP debugging (or test existing OBS instance)
stream obs launch --cdp-port 9222
stream obs test

# 3. Import TangoProfile
stream obs import-profile "D:\Downloads\TangoProfile" --name "TangoProfile" --overwrite --switch

# 4. Add zoomed full-screen sources per scene
stream obs add-source --scene nani --name nani_browser --type browser --target "https://ar.stripchat.com/nani" --create-scene --fit --reroute-audio
stream obs add-source --scene raghood --name raghood_video --type file --target "E:\My Projects\raghood.mp4" --create-scene --fit --loop --hw-decode

# 5. Store distinct stream keys per scene
stream target create raghood-target --server "rtmps://ingest.rtmp.tango.me/"
stream target set-key raghood-target
stream target create nani-target --server "rtmps://ingest.rtmp.tango.me/"
stream target set-key nani-target

# 6. Start streaming 'raghood', check status, then switch to 'nani'
stream obs start-stream --scene raghood --target raghood-target
stream obs status
stream obs stop-stream
stream obs start-stream --scene nani --target nani-target
```
