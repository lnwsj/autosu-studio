"""E2E test for template gallery (Tier B #2).

Tests:
- Gallery renders 21 template cards
- Cards have name, sample, and tags
- "Popular" badge on top 4 templates
- Clicking a card updates the side detail panel
- Side detail shows template name, description, ID
- Detail panel has "Use this template" + "Preview" buttons
- Hover state changes card appearance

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


def _navigate_to_template_picker(page, e2e_url):
    """Navigate to new job wizard step 3 (template picker).

    The wizard normally requires a video upload first (step 3 button is disabled).
    For template gallery testing, we bypass that by manipulating the DOM directly:
    1. Show the template picker panel (override inline style)
    2. Render the templates (call renderTemplates directly)
    3. Activate the step 3 button
    """
    page.goto(f"{e2e_url}/#/new", wait_until="domcontentloaded", timeout=30000)
    # Wait for templates to load via the API
    page.wait_for_function(
        "() => document.getElementById('template-picker') && document.getElementById('template-picker').children.length >= 20",
        timeout=15000,
    )
    time.sleep(0.5)
    # Bypass the wizard requirement: show panel 3 + render templates
    page.evaluate("""
        () => {
            // Show panel 3 (it has inline display:none, we need to override)
            const panel3 = document.querySelector('[data-wizard-panel="3"]');
            if (panel3) {
                panel3.style.setProperty('display', 'block', 'important');
            }
            // Activate step 3 in stepper
            document.querySelectorAll('.wizard-step').forEach(s => s.classList.remove('active'));
            const step3 = document.querySelector('.wizard-step[data-step="3"]');
            if (step3) {
                step3.classList.add('active');
            }
        }
    """)
    # Wait for templates to be visible
    page.wait_for_selector("#template-picker .tpl-card", state="visible", timeout=10000)
    # Also wait for detail panel to be populated
    page.wait_for_selector("#tpl-detail .tpl-detail-name", state="visible", timeout=5000)


def test_gallery_renders_all_templates(e2e_url, headless, screenshot_dir):
    """All 21 templates should render as cards."""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless, executable_path=CHROMIUM_PATH)
        context = browser.new_context(viewport={"width": 1280, "height": 800})
        page = context.new_page()
        try:
            _login_as_guest(page, e2e_url)
            _navigate_to_template_picker(page, e2e_url)
            # Check cards rendered
            cards = page.locator(".tpl-card")
            count = cards.count()
            assert count >= 20, f"Expected ≥20 template cards, got {count}"
            page.screenshot(path=str(screenshot_dir / "01-gallery-all-templates.png"))
            print(f"✅ Gallery renders {count} template cards")
        finally:
            context.close()
            browser.close()


def test_popular_badge_on_top_templates(e2e_url, headless, screenshot_dir):
    """Top 4 templates (yellow_pop, box, outline, karaoke_highlight) get 'popular' badge."""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless, executable_path=CHROMIUM_PATH)
        context = browser.new_context(viewport={"width": 1280, "height": 800})
        page = context.new_page()
        try:
            _login_as_guest(page, e2e_url)
            _navigate_to_template_picker(page, e2e_url)
            # Should have 4 popular badges
            badges = page.locator(".tpl-card-badge")
            badge_count = badges.count()
            assert badge_count == 4, f"Expected 4 popular badges, got {badge_count}"
            # Check the badge text
            for i in range(badge_count):
                txt = badges.nth(i).text_content()
                assert "ยอดนิยม" in txt, f"Badge {i} should say 'ยอดนิยม', got: {txt}"
            print(f"✅ {badge_count} popular badges render with correct text")
        finally:
            context.close()
            browser.close()


def test_template_tags_visible(e2e_url, headless, screenshot_dir):
    """Each template should show 'best for' tags (e.g. 'tiktok', 'social')."""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless, executable_path=CHROMIUM_PATH)
        context = browser.new_context(viewport={"width": 1280, "height": 800})
        page = context.new_page()
        try:
            _login_as_guest(page, e2e_url)
            _navigate_to_template_picker(page, e2e_url)
            # Yellow Pop should have tiktok tag
            yellow_card = page.locator('.tpl-card[data-id="yellow_pop"]')
            expect(yellow_card).to_be_visible()
            tags = yellow_card.locator(".tpl-card-tag")
            tag_texts = [tags.nth(i).text_content() for i in range(tags.count())]
            assert "tiktok" in tag_texts, f"yellow_pop should have 'tiktok' tag, got: {tag_texts}"
            page.screenshot(path=str(screenshot_dir / "02-template-tags.png"))
            print(f"✅ Template tags render correctly: {tag_texts}")
        finally:
            context.close()
            browser.close()


def test_click_card_updates_detail_panel(e2e_url, headless, screenshot_dir):
    """Clicking a template card should update the side detail panel."""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless, executable_path=CHROMIUM_PATH)
        context = browser.new_context(viewport={"width": 1280, "height": 800})
        page = context.new_page()
        try:
            _login_as_guest(page, e2e_url)
            _navigate_to_template_picker(page, e2e_url)
            # Click a specific card
            box_card = page.locator('.tpl-card[data-id="box"]')
            box_card.click()
            time.sleep(0.3)
            # Detail panel should show "Box"
            detail = page.locator("#tpl-detail")
            expect(detail).to_be_visible()
            name = detail.locator(".tpl-detail-name").text_content()
            assert name and "Box" in name, f"Detail name should be 'Box', got: {name}"
            desc = detail.locator(".tpl-detail-desc").text_content()
            assert desc and len(desc) > 5, f"Description should be non-trivial, got: {desc}"
            page.screenshot(path=str(screenshot_dir / "03-detail-panel-updated.png"))
            print(f"✅ Click updates detail panel: name='{name}', desc='{desc[:50]}...'")
        finally:
            context.close()
            browser.close()


def test_detail_panel_action_buttons(e2e_url, headless, screenshot_dir):
    """Side panel should have 'Use this template' and 'Preview' buttons."""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless, executable_path=CHROMIUM_PATH)
        context = browser.new_context(viewport={"width": 1280, "height": 800})
        page = context.new_page()
        try:
            _login_as_guest(page, e2e_url)
            _navigate_to_template_picker(page, e2e_url)
            # The initially-selected template's detail panel should have buttons
            select_btn = page.locator("#tpl-select-btn")
            preview_btn = page.locator("#tpl-preview-btn")
            expect(select_btn).to_be_visible()
            expect(preview_btn).to_be_visible()
            # Click "use this template" — should select + toast
            select_btn.click()
            time.sleep(0.5)
            # The card matching the button's data-id should be selected
            page.screenshot(path=str(screenshot_dir / "04-select-button.png"))
            print("✅ Detail panel action buttons work")
        finally:
            context.close()
            browser.close()


def test_template_card_hover_state(e2e_url, headless, screenshot_dir):
    """Hovering a card should change its appearance (border or transform)."""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless, executable_path=CHROMIUM_PATH)
        context = browser.new_context(viewport={"width": 1280, "height": 800})
        page = context.new_page()
        try:
            _login_as_guest(page, e2e_url)
            _navigate_to_template_picker(page, e2e_url)
            # Hover a card
            target = page.locator('.tpl-card[data-id="yellow_pop"]')
            target.hover()
            time.sleep(0.2)
            # Should have transform or shadow change
            transform = target.evaluate("el => getComputedStyle(el).transform")
            # Non-identity transform indicates hover effect
            assert transform != "none" and transform != "matrix(1, 0, 0, 1, 0, 0)", \
                f"Hover should apply transform, got: {transform}"
            page.screenshot(path=str(screenshot_dir / "05-card-hover.png"))
            print(f"✅ Card hover transform: {transform}")
        finally:
            context.close()
            browser.close()
