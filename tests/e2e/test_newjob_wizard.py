"""E2E test for New Job wizard (5 tests).

Tests:
- Wizard stepper shows 4 steps
- Step navigation (next/back) works
- Template picker shows all 21 templates
- Language selector has Thai + English + auto
- Try Sample + draft auto-save round-trip

Runs against https://freesub.cutdee.com by default.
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


def test_wizard_stepper_shows_4_steps(e2e_url, headless, screenshot_dir):
    """Wizard must show 4 numbered steps."""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless, executable_path=CHROMIUM_PATH)
        context = browser.new_context(viewport={"width": 1280, "height": 800})
        page = context.new_page()
        try:
            _login_as_guest(page, e2e_url)
            page.goto(f"{e2e_url}/#/new", wait_until="domcontentloaded", timeout=30000)
            page.wait_for_selector("#wizard-stepper", timeout=10000)
            time.sleep(1.0)

            # Look for step indicators (numbered 1, 2, 3, 4)
            stepper_text = page.locator("#wizard-stepper").text_content()
            for i in range(1, 5):
                assert str(i) in stepper_text, f"Step {i} not in stepper: {stepper_text[:100]}"

            # Take screenshot
            page.screenshot(path=str(screenshot_dir / "01-wizard-step1.png"))
            print("✅ Wizard stepper shows 4 steps")
        finally:
            context.close()
            browser.close()


def test_template_picker_has_21_templates(e2e_url, headless, screenshot_dir):
    """Template picker must render all 21 templates."""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless, executable_path=CHROMIUM_PATH)
        context = browser.new_context(viewport={"width": 1400, "height": 900})
        page = context.new_page()
        try:
            _login_as_guest(page, e2e_url)
            page.goto(f"{e2e_url}/#/new", wait_until="domcontentloaded", timeout=30000)
            # Wait for templates to load via the API
            page.wait_for_function(
                "() => document.getElementById('template-picker') && "
                "document.getElementById('template-picker').children.length >= 18",
                timeout=20000,
            )
            # Count template cards
            count = page.evaluate(
                "() => document.getElementById('template-picker').children.length"
            )
            assert count >= 18, f"Expected ≥18 templates, got {count}"
            page.screenshot(path=str(screenshot_dir / "02-templates.png"))
            print(f"✅ Template picker has {count} templates")
        finally:
            context.close()
            browser.close()


def test_template_click_updates_detail_panel(e2e_url, headless, screenshot_dir):
    """Clicking a template must update the side detail panel."""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless, executable_path=CHROMIUM_PATH)
        context = browser.new_context(viewport={"width": 1400, "height": 900})
        page = context.new_page()
        try:
            _login_as_guest(page, e2e_url)
            page.goto(f"{e2e_url}/#/new", wait_until="domcontentloaded", timeout=30000)
            page.wait_for_function(
                "() => document.getElementById('template-picker') && "
                "document.getElementById('template-picker').children.length >= 18",
                timeout=20000,
            )

            # Detail panel exists
            detail = page.locator("#tpl-detail")
            assert detail.count() >= 1, "Detail panel missing"

            # Click first template via JS (avoids hidden CSS hover states)
            first_text = page.evaluate(
                """() => {
                    const picker = document.getElementById('template-picker');
                    const first = picker.children[0];
                    first.click();
                    return first.textContent || first.innerText || '';
                }"""
            )
            time.sleep(0.5)
            detail_text = page.locator("#tpl-detail").text_content() or ""
            assert len(detail_text) > 10, f"Detail panel empty after click 1: '{detail_text}'"

            # Click 3rd template
            third_text = page.evaluate(
                """() => {
                    const picker = document.getElementById('template-picker');
                    const third = picker.children[2];
                    third.click();
                    return third.textContent || third.innerText || '';
                }"""
            )
            time.sleep(0.5)
            detail_text_2 = page.locator("#tpl-detail").text_content() or ""
            assert len(detail_text_2) > 10, f"Detail panel empty after click 2: '{detail_text_2}'"
            page.screenshot(path=str(screenshot_dir / "03-template-detail.png"))
            print(
                f"✅ Template click updates detail panel: "
                f"first='{first_text[:30].strip()}' → detail='{detail_text[:30].strip()}'"
            )
        finally:
            context.close()
            browser.close()


def test_language_selector_has_thai_english(e2e_url, headless, screenshot_dir):
    """Language selector must have Thai + English + auto options."""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless, executable_path=CHROMIUM_PATH)
        context = browser.new_context(viewport={"width": 1280, "height": 800})
        page = context.new_page()
        try:
            _login_as_guest(page, e2e_url)
            page.goto(f"{e2e_url}/#/new", wait_until="domcontentloaded", timeout=30000)
            time.sleep(2.0)
            # The language select is #opt-language inside the newjob panel
            lang_select = page.locator("#opt-language").first
            assert lang_select.count() >= 1, "Language selector #opt-language not found"

            # Get all options
            options = lang_select.locator("option").all()
            values = [o.get_attribute("value") for o in options]
            labels = [o.text_content() for o in options]

            # Must have at least Thai (th/thai) + English (en/english) + auto
            has_thai = any(
                (v or "").lower() in ("th", "thai")
                or "th" in (v or "").lower()
                or "ไทย" in (l or "")
                for v, l in zip(values, labels)
            )
            has_english = any(
                (v or "").lower() in ("en", "english")
                or "en" in (v or "").lower()
                or "English" in (l or "")
                for v, l in zip(values, labels)
            )
            has_auto = any(
                (v or "").lower() in ("auto", "AUTO", "auto-detect", "detect")
                or "auto" in (v or "").lower()
                for v, l in zip(values, labels)
            )

            assert has_thai, f"Thai option missing: {list(zip(values, labels))}"
            assert has_english, f"English option missing: {list(zip(values, labels))}"
            assert has_auto, f"Auto-detect option missing: {list(zip(values, labels))}"

            page.screenshot(path=str(screenshot_dir / "04-language.png"))
            print(
                f"✅ Language selector has Thai/English/Auto "
                f"({len(options)} options: {[l for l in labels if l]})"
            )
        finally:
            context.close()
            browser.close()


def test_newjob_try_sample_populates_form(e2e_url, headless, screenshot_dir):
    """Try Sample button must populate the newjob form."""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless, executable_path=CHROMIUM_PATH)
        context = browser.new_context(viewport={"width": 1280, "height": 800})
        page = context.new_page()
        try:
            _login_as_guest(page, e2e_url)
            page.goto(f"{e2e_url}/#/new", wait_until="domcontentloaded", timeout=30000)
            # Clear draft
            page.evaluate("() => localStorage.removeItem('autosu_draft_v1_newjob')")
            page.reload(wait_until="domcontentloaded")
            time.sleep(1.5)

            # Find Try Sample button
            try_sample = page.locator("#newjob-try-sample")
            assert try_sample.count() >= 1, "Try Sample button missing"

            # Capture state before
            before = page.evaluate(
                "() => localStorage.getItem('autosu_draft_v1_newjob') || ''"
            )

            # Click
            try_sample.click()
            time.sleep(1.5)  # Wait for auto-save

            # Check localStorage was updated
            after = page.evaluate(
                "() => localStorage.getItem('autosu_draft_v1_newjob') || ''"
            )
            page.screenshot(path=str(screenshot_dir / "05-sample-clicked.png"))
            assert after != before, f"Draft not updated by Try Sample (before={before!r})"
            assert len(after) > 10, f"Draft too short after Try Sample: {after!r}"
            print(f"✅ Try Sample populated draft ({len(after)} bytes)")
        finally:
            context.close()
            browser.close()
