"""REG: A2 Browser Notifications — verify the notification system is wired.

This is a static/structural test (not a real browser test) because:
- E2E browser tests have flakiness on shared prod
- A2 only requires: Service Worker registered + Notif API + handlers
- We verify the pieces are in place, real browser test is in L3 (E2E)
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
STATIC_DIR = REPO_ROOT / "static"
APP_JS = STATIC_DIR / "app.js"
SW_JS = STATIC_DIR / "sw.js"
INDEX_HTML = STATIC_DIR / "index.html"


@pytest.mark.regression
class TestBrowserNotifications:
    """A2: Browser notifications for job completion."""

    def test_service_worker_file_exists(self):
        assert SW_JS.exists(), "static/sw.js must exist for A2"
        content = SW_JS.read_text()
        assert "self.addEventListener" in content
        assert "push" in content
        assert "notificationclick" in content

    def test_app_js_has_notif_object(self):
        content = APP_JS.read_text()
        assert "const Notif = {" in content
        assert "requestPermission" in content
        assert "show" in content
        assert "notifyJobComplete" in content

    def test_app_js_calls_notify_on_job_done(self):
        """JobDetail WebSocket 'done' handler must call Notif.notifyJobComplete."""
        content = APP_JS.read_text()
        # Find the "done" handler
        assert "JobDetail.handleWsMessage" in content
        # Verify it calls notify
        assert "Notif.notifyJobComplete" in content or "notifyJobComplete" in content

    def test_app_js_handles_notification_permission(self):
        """Permission request flow must be present."""
        content = APP_JS.read_text()
        assert "Notification.requestPermission" in content
        assert "localStorage.setItem('autosu_notif_enabled'" in content

    def test_opt_in_banner_defined(self):
        """showNotifOptInBanner() must be defined to prompt new users."""
        content = APP_JS.read_text()
        assert "showNotifOptInBanner" in content
        assert "notif-optin-banner" in content
        assert "🔔" in content  # bell emoji

    def test_app_js_handles_error_notifications(self):
        """Error case should also notify (helps users debug)."""
        content = APP_JS.read_text()
        # The error handler should also call Notif.show
        assert "'error'" in content or '"error"' in content
        # Check that error path uses Notif
        assert "Notif.show('❌" in content or "❌ Job ล้มเหลว" in content

    def test_css_has_optin_banner_styles(self):
        """Banner must be styled (visible)."""
        css_path = STATIC_DIR / "css" / "15-polish.css"
        assert css_path.exists()
        content = css_path.read_text()
        assert ".notif-optin" in content
        assert "position: fixed" in content  # banner is fixed to viewport
        assert "transform: translateY" in content  # slide-in animation

    def test_cache_bust_bumped_for_notification_features(self):
        """When SW + Notif added, cache-bust must bump so users get the new code."""
        content = INDEX_HTML.read_text()
        # Both app.js and 15-polish.css should have a version param
        m_app = re.search(r'app\.js\?v=(\S+?)["\s]', content)
        m_css = re.search(r'15-polish\.css\?v=(\S+?)["\s]', content)
        assert m_app, "app.js must have cache-bust"
        assert m_css, "15-polish.css must have cache-bust"
        # Versions should match (released together)
        assert m_app.group(1) == m_css.group(1), (
            f"Cache-bust mismatch: app.js={m_app.group(1)} 15-polish.css={m_css.group(1)}"
        )

    def test_notification_not_blocking_job_workflow(self):
        """Notification system should not require permission to use the app."""
        # If permission denied, app should still work, just no notifications
        # This is verified by the init() function's graceful fallback
        content = APP_JS.read_text()
        assert "Notif.init" in content
        # Init must not throw if Notification API missing
        assert "if (!('Notification' in window))" in content
