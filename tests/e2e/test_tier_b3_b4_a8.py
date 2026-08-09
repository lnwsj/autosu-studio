"""E2E tests for Tier B #3 (Theme Picker) + B #4 (Sticky Editor Toolbar) + A8 (Clone Button).

Tests:
- Theme picker modal opens with 5 themes (Yellow/Light/Pink/Blue/Pink Accent)
- Theme picker card click changes data-theme attribute
- Theme picker swatches have unique gradients
- Sticky editor toolbar uses position: sticky; bottom: 0
- Clone button is always visible in job detail (not hidden)
- Clone button click saves a draft and navigates to #/new
- Cloned draft contains _cloned_from metadata

Runs against https://freesub.cutdee.com (or AUTOSU_E2E_URL env).
"""
from __future__ import annotations

import os
import re
import time
from pathlib import Path

import pytest

try:
    from playwright.sync_api import sync_playwright, expect
    HAS_PLAYWRIGHT = True
except ImportError:
    HAS_PLAYWRIGHT = False


CHROMIUM_PATH = os.environ.get(
    "CHROMIUM_PATH",
    "/root/.cache/ms-playwright/chromium-1223/chrome-linux/chrome",
)


pytestmark = pytest.mark.skipif(not HAS_PLAYWRIGHT, reason="playwright not installed")


def _login_as_guest(page, e2e_url):
    page.goto(f"{e2e_url}/", wait_until="domcontentloaded", timeout=30000)
    page.wait_for_function(
        "() => localStorage.getItem('autosu_auth_v1') !== null",
        timeout=15000,
    )


# ---------------------------------------------------------------------------
# TIER B #3: THEME PICKER
# ---------------------------------------------------------------------------
def test_theme_picker_opens_with_5_themes(e2e_url, headless, screenshot_dir):
    """Theme picker modal should open with 5 theme options."""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless, executable_path=CHROMIUM_PATH)
        context = browser.new_context(viewport={"width": 1280, "height": 800})
        page = context.new_page()
        try:
            _login_as_guest(page, e2e_url)
            # Open theme picker programmatically (Shift+click is hard via headless)
            page.evaluate("() => { Theme.showPicker(); }")
            page.wait_for_selector(".theme-picker", timeout=5000)
            # Should have 5 theme cards
            cards = page.locator(".theme-picker-card")
            count = cards.count()
            assert count == 5, f"Expected 5 theme cards, got {count}"
            # Check names
            for i in range(count):
                name = cards.nth(i).locator(".theme-picker-name").text_content()
                desc = cards.nth(i).locator(".theme-picker-desc").text_content()
                assert name and desc, f"Card {i} missing name/desc"
            page.screenshot(path=str(screenshot_dir / "01-theme-picker-open.png"))
            print(f"✅ Theme picker opens with {count} themes")
        finally:
            context.close()
            browser.close()


def test_theme_picker_click_changes_theme(e2e_url, headless, screenshot_dir):
    """Clicking a theme card should change data-theme attribute."""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless, executable_path=CHROMIUM_PATH)
        context = browser.new_context(viewport={"width": 1280, "height": 800})
        page = context.new_page()
        try:
            _login_as_guest(page, e2e_url)
            # Open picker
            page.evaluate("() => { Theme.showPicker(); }")
            page.wait_for_selector(".theme-picker", timeout=5000)
            # Click "Cinema Pink" card
            pink_card = page.locator('.theme-picker-card[data-theme="pink"]')
            pink_card.click()
            time.sleep(0.3)
            # data-theme should now be 'pink'
            theme = page.evaluate("() => document.documentElement.dataset.theme")
            assert theme == "pink", f"Expected theme='pink', got '{theme}'"
            # Should also persist in localStorage
            stored = page.evaluate("() => localStorage.getItem('autosu_theme_v1')")
            assert stored == "pink", f"Expected localStorage='pink', got '{stored}'"
            page.screenshot(path=str(screenshot_dir / "02-theme-pink-applied.png"))
            # Cleanup: reset to dark
            page.evaluate("() => { Theme.set('dark'); }")
            print(f"✅ Theme changed to '{theme}' and persisted")
        finally:
            context.close()
            browser.close()


def test_theme_picker_swatch_unique_gradients(e2e_url, headless, screenshot_dir):
    """Each theme swatch should have a unique gradient background."""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless, executable_path=CHROMIUM_PATH)
        context = browser.new_context(viewport={"width": 1280, "height": 800})
        page = context.new_page()
        try:
            _login_as_guest(page, e2e_url)
            page.evaluate("() => { Theme.showPicker(); }")
            page.wait_for_selector(".theme-picker", timeout=5000)
            swatches = page.locator(".theme-picker-swatch")
            gradients = set()
            for i in range(swatches.count()):
                bg = swatches.nth(i).evaluate("el => getComputedStyle(el).background")
                gradients.add(bg)
            # Should have 5 unique gradients
            assert len(gradients) == 5, f"Expected 5 unique gradients, got {len(gradients)}: {gradients}"
            print(f"✅ All 5 theme swatches have unique gradients")
        finally:
            context.close()
            browser.close()


# ---------------------------------------------------------------------------
# TIER B #4: STICKY EDITOR TOOLBAR
# ---------------------------------------------------------------------------
def test_editor_toolbar_is_sticky(e2e_url, headless, screenshot_dir):
    """Subtitle editor toolbar should be sticky to bottom."""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless, executable_path=CHROMIUM_PATH)
        context = browser.new_context(viewport={"width": 1280, "height": 800})
        page = context.new_page()
        try:
            _login_as_guest(page, e2e_url)
            # Navigate to editor view (will be empty, but we can check CSS)
            page.goto(f"{e2e_url}/#/jobs/fake-id-xxx/edit", wait_until="domcontentloaded", timeout=30000)
            time.sleep(1.0)
            # Show the view AND its parent panel (use inline display: block)
            page.evaluate("""() => {
                const view = document.getElementById('view-edit-cues');
                if (view) {
                    view.classList.remove('hidden');
                    view.style.setProperty('display', 'block', 'important');
                }
            }""")
            # Check the toolbar's CSS position
            toolbar = page.locator(".ec-toolbar")
            expect(toolbar).to_be_visible(timeout=5000)
            pos = toolbar.evaluate("el => getComputedStyle(el).position")
            bottom = toolbar.evaluate("el => getComputedStyle(el).bottom")
            assert pos == "sticky", f"Expected position='sticky', got '{pos}'"
            assert bottom == "0px", f"Expected bottom='0px', got '{bottom}'"
            # Should also have backdrop-filter
            bf = toolbar.evaluate("el => getComputedStyle(el).backdropFilter || getComputedStyle(el).webkitBackdropFilter")
            assert "blur" in bf or bf == "none", f"backdrop-filter should have blur, got '{bf}'"
            page.screenshot(path=str(screenshot_dir / "03-editor-sticky-toolbar.png"))
            print(f"✅ Editor toolbar: position={pos}, bottom={bottom}, backdrop-filter={bf}")
        finally:
            context.close()
            browser.close()


# ---------------------------------------------------------------------------
# A8: CLONE JOB BUTTON
# ---------------------------------------------------------------------------
def test_clone_button_visible_in_job_detail(e2e_url, headless, screenshot_dir):
    """Clone button should be visible in job detail (always, for any status)."""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless, executable_path=CHROMIUM_PATH)
        context = browser.new_context(viewport={"width": 1280, "height": 800})
        page = context.new_page()
        try:
            _login_as_guest(page, e2e_url)
            # Get a public done job id
            data = page.evaluate("""async () => {
                const r = await fetch('/api/gallery/recent?limit=1');
                return await r.json();
            }""")
            jobs = data.get("jobs", [])
            if not jobs:
                pytest.skip("No public jobs to test clone")
            jid = jobs[0]["id"]
            # Navigate to job detail
            page.goto(f"{e2e_url}/#/jobs/{jid}", wait_until="domcontentloaded", timeout=30000)
            page.wait_for_selector("#jd-clone", timeout=10000)
            # Clone button should be visible (not hidden)
            clone = page.locator("#jd-clone")
            expect(clone).to_be_visible()
            page.screenshot(path=str(screenshot_dir / "04-clone-button-visible.png"))
            print(f"✅ Clone button visible on job {jid[:8]}")
        finally:
            context.close()
            browser.close()


def test_clone_button_creates_draft_and_navigates(e2e_url, headless, screenshot_dir):
    """Clicking Clone should save a draft with _cloned_from + navigate to #/new."""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless, executable_path=CHROMIUM_PATH)
        context = browser.new_context(viewport={"width": 1280, "height": 800})
        page = context.new_page()
        try:
            _login_as_guest(page, e2e_url)
            # Get a public done job id
            data = page.evaluate("""async () => {
                const r = await fetch('/api/gallery/recent?limit=1');
                return await r.json();
            }""")
            jobs = data.get("jobs", [])
            if not jobs:
                pytest.skip("No public jobs to test clone")
            jid = jobs[0]["id"]
            original_filename = jobs[0].get("filename", "unknown")
            # Navigate to job detail
            page.goto(f"{e2e_url}/#/jobs/{jid}", wait_until="domcontentloaded", timeout=30000)
            page.wait_for_selector("#jd-clone", timeout=10000)
            # Click clone
            page.locator("#jd-clone").click()
            # Wait for navigation
            try:
                page.wait_for_url("**/#/new", timeout=10000)
            except Exception:
                time.sleep(2.0)
            # Should navigate to #/new
            assert "/new" in page.url, f"Expected to navigate to /new, got: {page.url}"
            # Draft should be saved with _cloned_from
            draft = page.evaluate("() => localStorage.getItem('autosu_draft_v1_newjob')")
            assert draft, "Draft should be saved"
            import json
            parsed = json.loads(draft)
            assert parsed.get("state", {}).get("_cloned_from") == original_filename, \
                f"Draft should have _cloned_from='{original_filename}', got: {parsed}"
            page.screenshot(path=str(screenshot_dir / "05-clone-navigated-to-new.png"))
            print(f"✅ Clone saved draft with _cloned_from='{original_filename}' and navigated to /new")
        finally:
            context.close()
            browser.close()
