"""Platform-specific browser source profiles for clean OBS video capture.

Each platform profile provides:
1. Custom **CSS** injected natively into OBS ``browser_source`` settings
   (works immediately over ``obs-websocket`` v5 with zero extra OBS flags).
2. Embedded **JavaScript** scripts (``clean_js`` and ``probe_js``) derived
   from browser inspection probes for optional execution via OBS CEF remote
   debugging (CDP ``--remote-debugging-port``) or Phase 2 Playwright capture:
   - Age-verification clickers (e.g. ``.btn-visitors-agreement-accept``).
   - Non-destructive DOM cleanup preserving the primary stream element.
   - Real-time video/canvas measurement probes (native resolution, display
     dimensions, aspect ratio, tracks, dropped frames, stream classification).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import urlparse


@dataclass(frozen=True)
class PlatformProfile:
    """Browser source configuration and capture scripts for a streaming platform."""

    name: str
    display_name: str
    css: str
    clean_js: str = ""
    probe_js: str = ""
    suggested_width: int = 1920
    suggested_height: int = 1080
    suggested_fps: int = 30


# ── Stripchat ──────────────────────────────────────────────────────────────

_STRIPCHAT_CSS = """\
/* ── stream-cli: Stripchat clean capture ─────────────────────────────── */

/* 1. Hide age-verification overlay */
.visitors-agreement-modal,
div[class*="VisitorsAgreement"],
div[class*="visitors-agreement"],
div[class*="AgeVerification"],
div[class*="age-verification"] {
  display: none !important;
}

/* 2. Reset page and remove body scroll-lock set by modal */
html, body {
  overflow: hidden !important;
  margin: 0 !important;
  padding: 0 !important;
  width: 100% !important;
  height: 100% !important;
  background: #000 !important;
}

/* 3. Hide everything (visibility keeps layout intact for the video subtree) */
body * {
  visibility: hidden !important;
}

/* 4. Break containing-block creators so position:fixed on video works */
body *:has(video) {
  transform: none !important;
  filter: none !important;
  backdrop-filter: none !important;
  perspective: none !important;
  contain: none !important;
  will-change: auto !important;
}

/* 5. Show and fullscreen video elements (prefer main stage player on top) */
video {
  visibility: visible !important;
  position: fixed !important;
  inset: 0 !important;
  width: 100vw !important;
  height: 100vh !important;
  max-width: none !important;
  max-height: none !important;
  object-fit: cover !important;
  z-index: 2147483646 !important;
  background: #000 !important;
}

[class*="player" i] video,
[id*="player" i] video,
main video {
  z-index: 2147483647 !important;
}
"""

_STRIPCHAT_CLEAN_JS = r"""(async () => {
    if (!/(^|\.)stripchat\.com$/i.test(location.hostname)) {
        return { platform: "stripchat", skipped: true, reason: "wrong_host" };
    }

    const selector = ".visitors-agreement-modal .btn-visitors-agreement-accept";
    let acceptedClick = false;
    const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

    function clickAcceptButton() {
        const button = document.querySelector(selector);
        if (!button || button.dataset.autoClicked === "true") {
            return false;
        }
        if (button.disabled || button.getClientRects().length === 0) {
            return false;
        }
        button.dataset.autoClicked = "true";
        button.click();
        acceptedClick = true;
        return true;
    }

    // Wait briefly if SPA hasn't mounted body / modal / video yet.
    const deadline = Date.now() + 3500;
    while (Date.now() < deadline) {
        if (document.body) {
            clickAcceptButton();
            if (document.querySelector("video")) break;
        }
        await sleep(200);
    }

    if (window.__stripchatAgreementObserver) {
        window.__stripchatAgreementObserver.disconnect();
    }
    const observer = new MutationObserver((mutations) => {
        const relevant = mutations.some((mutation) => {
            const target = mutation.target.nodeType === 1
                ? mutation.target
                : mutation.target.parentElement;
            return (
                target?.closest?.(".visitors-agreement-modal") ||
                [...mutation.addedNodes].some((node) =>
                    node.nodeType === 1 && (
                        node.matches?.(".visitors-agreement-modal") ||
                        node.querySelector?.(selector)
                    )
                )
            );
        });
        if (relevant) {
            clickAcceptButton();
        }
    });
    observer.observe(document.documentElement, {
        childList: true,
        subtree: true,
        attributes: true,
        attributeFilter: ["class", "style", "hidden"]
    });
    window.__stripchatAgreementObserver = observer;

    const videos = [...document.querySelectorAll("video")]
        .map((video) => ({ video, rect: video.getBoundingClientRect() }))
        .sort((a, b) => (b.rect.width * b.rect.height) - (a.rect.width * a.rect.height));

    const primary = videos[0]?.video || null;
    if (primary && document.body) {
        document.documentElement.style.setProperty("overflow", "hidden", "important");
        document.documentElement.style.setProperty("background", "#000", "important");
        document.body.style.setProperty("overflow", "hidden", "important");
        document.body.style.setProperty("background", "#000", "important");
        primary.style.setProperty("visibility", "visible", "important");
        primary.style.setProperty("position", "fixed", "important");
        primary.style.setProperty("inset", "0", "important");
        primary.style.setProperty("width", "100vw", "important");
        primary.style.setProperty("height", "100vh", "important");
        primary.style.setProperty("max-width", "none", "important");
        primary.style.setProperty("max-height", "none", "important");
        primary.style.setProperty("object-fit", "cover", "important");
        primary.style.setProperty("background", "#000", "important");
        primary.style.setProperty("z-index", "2147483647", "important");
    }

    const modalBtn = document.querySelector(selector);
    return {
        platform: "stripchat",
        url: location.href,
        acceptedClick,
        agreementModalVisible: Boolean(modalBtn && modalBtn.getClientRects().length > 0),
        videoFound: Boolean(primary),
        nativeWidth: primary ? primary.videoWidth : 0,
        nativeHeight: primary ? primary.videoHeight : 0,
        readyState: primary ? primary.readyState : 0,
        paused: primary ? primary.paused : true
    };
})();"""

_STRIPCHAT_PROBE_JS = r"""(() => {
    const videos = [...document.querySelectorAll("video")]
        .map((video, index) => ({ video, index, rect: video.getBoundingClientRect() }))
        .sort((a, b) => (b.rect.width * b.rect.height) - (a.rect.width * a.rect.height));

    function report({ video, index, rect }) {
        const vw = video.videoWidth;
        const vh = video.videoHeight;
        const tracks = video.srcObject?.getVideoTracks().map((track) => ({
            label: track.label,
            settings: track.getSettings()
        })) ?? [];
        const quality = video.getVideoPlaybackQuality?.();
        const parents = [];
        let el = video.parentElement;
        for (let i = 0; el && i < 4; i++, el = el.parentElement) {
            const r = el.getBoundingClientRect();
            parents.push({
                element: el.tagName,
                className: String(el.className || "").slice(0, 100),
                width: Math.round(r.width),
                height: Math.round(r.height)
            });
        }
        return {
            index,
            nativeWidth: vw,
            nativeHeight: vh,
            nativeResolution: `${vw}x${vh}`,
            aspectRatio: vh ? Number((vw / vh).toFixed(3)) : null,
            displayWidth: Number(rect.width.toFixed(2)),
            displayHeight: Number(rect.height.toFixed(2)),
            displayAspectRatio: rect.height ? Number((rect.width / rect.height).toFixed(3)) : null,
            objectFit: getComputedStyle(video).objectFit,
            readyState: video.readyState,
            paused: video.paused,
            currentTime: Number((video.currentTime || 0).toFixed(2)),
            sourceType: video.currentSrc.startsWith("blob:")
                ? "MediaSource/blob"
                : video.srcObject
                    ? "MediaStream"
                    : video.currentSrc
                        ? "Direct media source"
                        : "Not available",
            devicePixelRatio: window.devicePixelRatio,
            frames: quality ? {
                total: quality.totalVideoFrames,
                dropped: quality.droppedVideoFrames
            } : null,
            tracks,
            parents
        };
    }

    const reported = videos.map(report);
    const active = reported.filter((v) => v.nativeWidth > 0 && v.nativeHeight > 0);
    const modalBtn = document.querySelector(
        ".visitors-agreement-modal .btn-visitors-agreement-accept"
    );
    const agreementModalVisible = Boolean(modalBtn && modalBtn.getClientRects().length > 0);

    let classification = "NO ACTIVE VIDEO DETECTED";
    if (agreementModalVisible && !active.length) {
        classification = "BLOCKED BY AGE AGREEMENT MODAL";
    } else if (active.length >= 2) {
        classification = "MULTIPLE ACTIVE VIDEOS DETECTED";
    } else if (active.length === 1) {
        classification = "ONE ACTIVE VIDEO STREAM";
    }

    return {
        platform: "stripchat",
        url: location.href,
        classification,
        agreementModalVisible,
        videoCount: reported.length,
        primary: active[0] || reported[0] || null,
        videos: reported
    };
})();"""


# ── Tango ──────────────────────────────────────────────────────────────────

_TANGO_CSS = """\
/* ── stream-cli: Tango clean capture ─────────────────────────────────── */

/* 1. Reset page */
html, body {
  overflow: hidden !important;
  margin: 0 !important;
  padding: 0 !important;
  width: 100% !important;
  height: 100% !important;
  background: #000 !important;
}

/* 2. Hide everything */
body * {
  visibility: hidden !important;
}

/* 3. Break containing-block creators on primary stream ancestors */
body *:has(canvas[data-player-type="tango"]),
body *:has([data-testid="content-stream"] video) {
  transform: none !important;
  filter: none !important;
  backdrop-filter: none !important;
  perspective: none !important;
  contain: none !important;
  will-change: auto !important;
}

/* 4. Show and fit primary Tango canvas (ignoring secondary preview canvases),
      with fallback to any Tango canvas or in-stream video if DOM changes */
[data-testid="content-stream"] canvas[data-player-type="tango"],
body:not(:has([data-testid="content-stream"] canvas[data-player-type="tango"]))
  canvas[data-player-type="tango"],
body:not(:has(canvas[data-player-type="tango"])) [data-testid="content-stream"] video {
  visibility: visible !important;
  position: fixed !important;
  inset: 0 !important;
  width: 100vw !important;
  height: 100vh !important;
  max-width: none !important;
  max-height: none !important;
  margin: 0 !important;
  padding: 0 !important;
  object-fit: cover !important;
  z-index: 2147483647 !important;
  background: #000 !important;
}
"""

_TANGO_CLEAN_JS = r"""(async () => {
    "use strict";

    if (typeof window.__restoreTangoMainCanvas === "function") {
        window.__restoreTangoMainCanvas();
    }

    const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
    const deadline = Date.now() + 3500;
    let streamRoot = null;
    let canvas = null;
    let fallbackVideo = null;
    while (Date.now() < deadline) {
        streamRoot = document.querySelector('[data-testid="content-stream"]');
        canvas = streamRoot?.querySelector('canvas[data-player-type="tango"]')
            || document.querySelector('canvas[data-player-type="tango"]');
        fallbackVideo = !canvas ? streamRoot?.querySelector("video") : null;
        if (streamRoot && (canvas || fallbackVideo)) break;
        await sleep(200);
    }

    const player = canvas || fallbackVideo;

    if (!streamRoot || !player) {
        return {
            platform: "tango",
            url: location.href,
            found: false,
            hasStreamRoot: Boolean(streamRoot),
            canvases: document.querySelectorAll('canvas[data-player-type="tango"]').length
        };
    }

    const savedStyles = new Map();
    function save(element) {
        if (!savedStyles.has(element)) {
            savedStyles.set(element, element.getAttribute("style"));
        }
    }
    function setStyles(element, styles) {
        save(element);
        for (const [property, value] of Object.entries(styles)) {
            element.style.setProperty(
                property.replace(/[A-Z]/g, (m) => "-" + m.toLowerCase()),
                value,
                "important"
            );
        }
    }
    function hide(element) {
        save(element);
        element.style.setProperty("display", "none", "important");
    }

    let current = streamRoot;
    while (current && current !== document.body) {
        const parent = current.parentElement;
        if (!parent) break;
        [...parent.children].forEach((child) => {
            if (child !== current) hide(child);
        });
        current = parent;
    }

    current = streamRoot.parentElement;
    while (current && current !== document.body) {
        setStyles(current, {
            transform: "none",
            filter: "none",
            backdropFilter: "none",
            perspective: "none",
            contain: "none",
            willChange: "auto",
            overflow: "visible"
        });
        current = current.parentElement;
    }

    setStyles(document.documentElement, {
        margin: "0",
        padding: "0",
        width: "100%",
        height: "100%",
        overflow: "hidden",
        background: "#000"
    });
    setStyles(document.body, {
        margin: "0",
        padding: "0",
        width: "100%",
        height: "100%",
        overflow: "hidden",
        background: "#000"
    });
    setStyles(streamRoot, {
        position: "fixed",
        inset: "0",
        width: "100vw",
        height: "100vh",
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        overflow: "hidden",
        background: "#000",
        zIndex: "2147483646",
        margin: "0",
        padding: "0"
    });

    const nativeWidth = canvas ? canvas.width : fallbackVideo.videoWidth;
    const nativeHeight = canvas ? canvas.height : fallbackVideo.videoHeight;
    const ratio = nativeWidth > 0 && nativeHeight > 0 ? nativeWidth / nativeHeight : 9 / 16;

    function fitCanvas() {
        const availableWidth = window.innerWidth;
        const availableHeight = window.innerHeight;
        const w = player.tagName === "CANVAS" ? player.width : player.videoWidth;
        const h = player.tagName === "CANVAS" ? player.height : player.videoHeight;
        const r = w > 0 && h > 0 ? w / h : ratio;
        const displayWidth = Math.max(availableWidth, availableHeight * r);
        const displayHeight = displayWidth / r;
        setStyles(player, {
            display: "block",
            position: "fixed",
            left: "50%",
            top: "50%",
            transform: "translate(-50%, -50%)",
            width: `${displayWidth}px`,
            height: `${displayHeight}px`,
            maxWidth: "none",
            maxHeight: "none",
            objectFit: "cover",
            background: "#000",
            zIndex: "2147483647",
            margin: "0",
            padding: "0"
        });
    }

    fitCanvas();
    window.addEventListener("resize", fitCanvas);

    window.__restoreTangoMainCanvas = () => {
        window.removeEventListener("resize", fitCanvas);
        for (const [element, originalStyle] of savedStyles) {
            if (originalStyle === null) {
                element.removeAttribute("style");
            } else {
                element.setAttribute("style", originalStyle);
            }
        }
        delete window.__restoreTangoMainCanvas;
    };

    const otherTangoCanvases = document.querySelectorAll(
        'canvas[data-player-type="tango"]:not([data-testid="content-stream"] canvas)'
    ).length;

    return {
        platform: "tango",
        url: location.href,
        found: true,
        targetKind: player.tagName.toLowerCase(),
        nativeWidth,
        nativeHeight,
        aspectRatio: Number(ratio.toFixed(4)),
        otherTangoCanvases
    };
})();"""

_TANGO_PROBE_JS = r"""(() => {
    const round = (n) => Math.round(n * 100) / 100;
    const visible = (el) => {
        const r = el.getBoundingClientRect();
        const s = getComputedStyle(el);
        return (
            r.width > 40 &&
            r.height > 40 &&
            s.display !== "none" &&
            s.visibility !== "hidden" &&
            Number(s.opacity) > 0
        );
    };

    const videos = [...document.querySelectorAll("video")].map((v, index) => {
        const r = v.getBoundingClientRect();
        const stream = v.srcObject;
        const tracks = stream?.getTracks?.() || [];
        let sourceType = "Unknown";
        if (stream) sourceType = "MediaStream";
        else if (v.currentSrc.startsWith("blob:")) sourceType = "Blob / MediaSource";
        else if (v.currentSrc) sourceType = "Direct URL";

        return {
            index,
            visible: visible(v),
            playing: !v.paused && !v.ended,
            nativeWidth: v.videoWidth,
            nativeHeight: v.videoHeight,
            nativeResolution: `${v.videoWidth}x${v.videoHeight}`,
            aspectRatio: v.videoHeight ? round(v.videoWidth / v.videoHeight) : null,
            displayWidth: round(r.width),
            displayHeight: round(r.height),
            sourceType,
            videoTracks: tracks.filter((t) => t.kind === "video").length,
            audioTracks: tracks.filter((t) => t.kind === "audio").length,
            readyState: v.readyState,
            objectFit: getComputedStyle(v).objectFit
        };
    });

    const canvases = [...document.querySelectorAll("canvas")]
        .filter(visible)
        .map((c, index) => {
            const r = c.getBoundingClientRect();
            return {
                index,
                playerType: c.getAttribute("data-player-type"),
                inContentStream: Boolean(c.closest('[data-testid="content-stream"]')),
                nativeWidth: c.width,
                nativeHeight: c.height,
                nativeResolution: `${c.width}x${c.height}`,
                aspectRatio: c.height ? round(c.width / c.height) : null,
                displayWidth: round(r.width),
                displayHeight: round(r.height)
            };
        });

    const activeVideos = videos.filter((v) => v.visible && v.nativeWidth > 0 && v.nativeHeight > 0);
    let classification;
    if (activeVideos.length >= 2) {
        classification = "LIKELY MULTI-VIDEO / MULTI-GUEST";
    } else if (activeVideos.length === 1) {
        classification = "ONE ACTIVE VIDEO ELEMENT: SINGLE OR COMPOSITED MULTI-STREAM";
    } else if (canvases.length > 0) {
        classification = "CANVAS RENDERING: VIDEO ELEMENTS NOT SUFFICIENT";
    } else {
        classification = "NO ACTIVE VIDEO DETECTED: WAIT FOR STREAM";
    }

    const primaryCanvas = canvases.find((c) => c.inContentStream) || canvases[0] || null;
    const primary = activeVideos[0] || primaryCanvas || null;
    const otherTangoCanvases = document.querySelectorAll(
        'canvas[data-player-type="tango"]:not([data-testid="content-stream"] canvas)'
    ).length;

    return {
        platform: "tango",
        url: location.href,
        classification,
        videoCount: videos.length,
        activeVideoCount: activeVideos.length,
        canvasCount: canvases.length,
        otherTangoCanvases,
        primary,
        videos,
        canvases
    };
})();"""


# ── Generic (opt-in fallback for unrecognised URLs) ────────────────────

GENERIC_CLEAN_CSS = """\
/* ── stream-cli: generic video isolation ─────────────────────────────── */

html, body {
  overflow: hidden !important;
  margin: 0 !important;
  padding: 0 !important;
  width: 100% !important;
  height: 100% !important;
  background: #000 !important;
}

body * {
  visibility: hidden !important;
}

body *:has(video) {
  transform: none !important;
  filter: none !important;
  backdrop-filter: none !important;
  perspective: none !important;
  contain: none !important;
  will-change: auto !important;
}

video {
  visibility: visible !important;
  position: fixed !important;
  inset: 0 !important;
  width: 100vw !important;
  height: 100vh !important;
  max-width: none !important;
  max-height: none !important;
  object-fit: cover !important;
  z-index: 2147483647 !important;
  background: #000 !important;
}
"""

GENERIC_CLEAN_JS = r"""(() => {
    const videos = [...document.querySelectorAll("video")]
        .map((v) => ({ v, r: v.getBoundingClientRect() }))
        .sort((a, b) => (b.r.width * b.r.height) - (a.r.width * a.r.height));
    const primary = videos[0]?.v || null;
    if (primary && document.body) {
        document.documentElement.style.setProperty("overflow", "hidden", "important");
        document.body.style.setProperty("overflow", "hidden", "important");
        primary.style.setProperty("visibility", "visible", "important");
        primary.style.setProperty("position", "fixed", "important");
        primary.style.setProperty("inset", "0", "important");
        primary.style.setProperty("width", "100vw", "important");
        primary.style.setProperty("height", "100vh", "important");
        primary.style.setProperty("object-fit", "cover", "important");
        primary.style.setProperty("z-index", "2147483647", "important");
    }
    return { platform: "generic", videoFound: Boolean(primary) };
})();"""

GENERIC_PROBE_JS = r"""(() => {
    const videos = [...document.querySelectorAll("video")]
        .map((v, index) => {
            const r = v.getBoundingClientRect();
            return {
                index,
                nativeWidth: v.videoWidth,
                nativeHeight: v.videoHeight,
                nativeResolution: `${v.videoWidth}x${v.videoHeight}`,
                aspectRatio: v.videoHeight
                    ? Number((v.videoWidth / v.videoHeight).toFixed(3))
                    : null,
                displayWidth: Number(r.width.toFixed(2)),
                displayHeight: Number(r.height.toFixed(2)),
                objectFit: getComputedStyle(v).objectFit,
                readyState: v.readyState,
                paused: v.paused
            };
        })
        .sort((a, b) => (b.displayWidth * b.displayHeight) - (a.displayWidth * a.displayHeight));
    const active = videos.filter((v) => v.nativeWidth > 0 && v.nativeHeight > 0);
    return {
        platform: "generic",
        url: location.href,
        classification: active.length ? "ACTIVE VIDEO ELEMENT" : "NO ACTIVE VIDEO DETECTED",
        videoCount: videos.length,
        primary: active[0] || videos[0] || null,
        videos
    };
})();"""


# ── Platform registry ──────────────────────────────────────────────────

_PLATFORM_PATTERNS: list[tuple[re.Pattern[str], PlatformProfile]] = [
    (
        re.compile(r"(^|\.)stripchat\.com$", re.IGNORECASE),
        PlatformProfile(
            name="stripchat",
            display_name="Stripchat",
            css=_STRIPCHAT_CSS,
            clean_js=_STRIPCHAT_CLEAN_JS,
            probe_js=_STRIPCHAT_PROBE_JS,
            suggested_width=1920,
            suggested_height=1080,
            suggested_fps=30,
        ),
    ),
    (
        re.compile(r"(^|\.)tango\.me$", re.IGNORECASE),
        PlatformProfile(
            name="tango",
            display_name="Tango",
            css=_TANGO_CSS,
            clean_js=_TANGO_CLEAN_JS,
            probe_js=_TANGO_PROBE_JS,
            suggested_width=720,
            suggested_height=1280,
            suggested_fps=30,
        ),
    ),
]


def detect_platform(url: str) -> PlatformProfile | None:
    """Return the :class:`PlatformProfile` matching *url*, or ``None``."""
    try:
        hostname = urlparse(url).hostname or ""
    except Exception:  # noqa: BLE001
        return None

    for pattern, profile in _PLATFORM_PATTERNS:
        if pattern.search(hostname):
            return profile
    return None


def get_clean_css(url: str, *, fill: bool = True) -> str:
    """Return platform-specific CSS for *url*, falling back to generic.

    When *fill* is True (default), uses ``object-fit: cover`` so the video or
    canvas zooms cleanly to fill the full viewport without black bars.
    When *fill* is False, switches to ``object-fit: contain`` for letterboxing.
    """
    profile = detect_platform(url)
    css = profile.css if profile else GENERIC_CLEAN_CSS
    if not fill:
        css = css.replace("object-fit: cover", "object-fit: contain")
    return css


def get_clean_js(url: str, *, fill: bool = True) -> str:
    """Return platform-specific cleanup JS for *url*, respecting *fill* mode."""
    profile = detect_platform(url)
    js = profile.clean_js if (profile and profile.clean_js) else GENERIC_CLEAN_JS
    if not fill:
        js = (
            js.replace('"object-fit", "cover"', '"object-fit", "contain"')
            .replace('objectFit: "cover"', 'objectFit: "contain"')
            .replace(
                "Math.max(availableWidth, availableHeight * r)",
                "Math.min(availableWidth, availableHeight * r)",
            )
            .replace('maxWidth: "none"', 'maxWidth: "100vw"')
            .replace('maxHeight: "none"', 'maxHeight: "100vh"')
        )
    return js


def get_probe_js(url: str) -> str:
    """Return platform-specific DOM measurement script for *url*."""
    profile = detect_platform(url)
    return profile.probe_js if (profile and profile.probe_js) else GENERIC_PROBE_JS


def list_platforms() -> list[PlatformProfile]:
    """Return all registered platform profiles."""
    return [profile for _, profile in _PLATFORM_PATTERNS]
