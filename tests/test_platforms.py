"""Tests for the platform detection and CSS injection module."""

from __future__ import annotations

from stream.obs.platforms import (
    GENERIC_CLEAN_CSS,
    detect_platform,
    get_clean_css,
    get_clean_js,
    get_probe_js,
    list_platforms,
)


class TestPlatformDetection:
    """Verify URL-to-platform matching."""

    def test_stripchat_model_url(self) -> None:
        p = detect_platform("https://ar.stripchat.com/meral21")
        assert p is not None
        assert p.name == "stripchat"
        assert p.suggested_width == 1920
        assert p.suggested_height == 1080

    def test_stripchat_bare_domain(self) -> None:
        p = detect_platform("https://stripchat.com/live")
        assert p is not None
        assert p.name == "stripchat"

    def test_tango_stream_url(self) -> None:
        p = detect_platform("https://www.tango.me/stream/example")
        assert p is not None
        assert p.name == "tango"
        assert p.suggested_width == 720
        assert p.suggested_height == 1280

    def test_tango_bare_domain(self) -> None:
        p = detect_platform("https://tango.me/live/12345")
        assert p is not None
        assert p.name == "tango"

    def test_unknown_url_returns_none(self) -> None:
        assert detect_platform("https://example.com/page") is None

    def test_malformed_url_returns_none(self) -> None:
        assert detect_platform("not-a-url") is None

    def test_empty_string_returns_none(self) -> None:
        assert detect_platform("") is None


class TestCleanCSS:
    """Verify CSS generation."""

    def test_stripchat_css_hides_age_gate(self) -> None:
        css = get_clean_css("https://ar.stripchat.com/model1")
        assert "visitors-agreement-modal" in css
        assert "display: none" in css

    def test_stripchat_css_fullscreens_video(self) -> None:
        css_cover = get_clean_css("https://stripchat.com/model1")
        assert "100vw" in css_cover
        assert "100vh" in css_cover
        assert "object-fit: cover" in css_cover
        assert "backdrop-filter: none" in css_cover

        css_contain = get_clean_css("https://stripchat.com/model1", fill=False)
        assert "object-fit: contain" in css_contain

    def test_tango_css_targets_canvas(self) -> None:
        css = get_clean_css("https://www.tango.me/stream/x")
        assert '[data-testid="content-stream"] canvas[data-player-type="tango"]' in css
        assert "visibility: visible" in css
        assert "object-fit: cover" in css
        assert "backdrop-filter: none" in css

    def test_unknown_url_returns_generic_css(self) -> None:
        css = get_clean_css("https://example.com")
        assert css == GENERIC_CLEAN_CSS
        assert "video" in css

    def test_generic_css_contains_video_isolation(self) -> None:
        assert "object-fit: cover" in GENERIC_CLEAN_CSS
        assert "visibility: hidden" in GENERIC_CLEAN_CSS


class TestListPlatforms:
    """Verify platform registry listing."""

    def test_at_least_two_platforms(self) -> None:
        platforms = list_platforms()
        assert len(platforms) >= 2

    def test_all_platforms_have_css(self) -> None:
        for p in list_platforms():
            assert p.css.strip(), f"Platform {p.name} has empty CSS"
            assert p.clean_js.strip(), f"Platform {p.name} has empty clean_js"
            assert p.probe_js.strip(), f"Platform {p.name} has empty probe_js"
            assert p.display_name, f"Platform {p.name} has empty display_name"


class TestPlatformScripts:
    """Verify embedded JS cleaner and probe scripts."""

    def test_stripchat_clean_js_includes_age_agreement_observer(self) -> None:
        p = detect_platform("https://ar.stripchat.com/meral21")
        assert p is not None
        assert ".btn-visitors-agreement-accept" in p.clean_js
        assert "MutationObserver" in p.clean_js

    def test_tango_clean_js_targets_content_stream_and_restore(self) -> None:
        p = detect_platform("https://www.tango.me/stream/xyz")
        assert p is not None
        assert '[data-testid="content-stream"]' in p.clean_js
        assert "__restoreTangoMainCanvas" in p.clean_js
        assert "Math.max(" in get_clean_js("https://www.tango.me/stream/xyz", fill=True)
        assert "Math.min(" in get_clean_js("https://www.tango.me/stream/xyz", fill=False)

    def test_probe_js_for_platforms_and_generic(self) -> None:
        assert "videoWidth" in get_probe_js("https://ar.stripchat.com/meral21")
        assert "CANVAS RENDERING" in get_probe_js("https://www.tango.me/stream/xyz")
        assert "ACTIVE VIDEO ELEMENT" in get_probe_js("https://example.com/stream")
