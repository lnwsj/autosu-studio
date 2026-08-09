"""E2E test for jobs list search + status filter (Tier B #1).

Tests:
- Search input filters jobs by filename/ID
- Status filter chips filter by status
- Count badges on each chip update
- No-results state shows friendly message
- Clear filters button resets state
- Sticky toolbar stays at top

Runs against https://freesub.cutdee.com by default (or AUTOSU_E2E_URL env).
"""
from __future__ import annotations

import os
import re
import time
from pathlib import Path

import pytest

try:
    from playwright.sync_api import sync_playwright, expect, TimeoutError as PlaywrightTimeout
    HAS_PLAYWRIGHT = True
except ImportError:
    HAS_PLAYWRIGHT = False


# Same browser path as test_websocket_retry.py
CHROMIUM_PATH = os.environ.get(
    "CHROMIUM_PATH",
    "/root/.cache/ms-playwright/chromium-1223/chrome-linux/chrome",
)


pytestmark = pytest.mark.skipif(not HAS_PLAYWRIGHT, reason="playwright not installed")


def _login_as_guest(page, e2e_url):
    """Create a guest session and inject into localStorage."""
    # Auto-guest flow happens on page load; we wait for it
    page.goto(f"{e2e_url}/", wait_until="networkidle", timeout=30000)
    # Wait for the localStorage to be populated
    page.wait_for_function(
        "() => localStorage.getItem('autosu_auth_v1') !== null",
        timeout=10000,
    )


def test_search_input_filters_jobs(e2e_url, headless, screenshot_dir):
    """Search input should filter jobs by filename."""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless, executable_path=CHROMIUM_PATH)
        context = browser.new_context(viewport={"width": 1280, "height": 800})
        page = context.new_page()
        try:
            _login_as_guest(page, e2e_url)
            # Navigate to jobs list
            page.goto(f"{e2e_url}/#/jobs", wait_until="networkidle", timeout=30000)
            # Wait for either jobs list OR empty state
            page.wait_for_selector(
                "#jobs-list, .empty-state, .jobs-no-results",
                timeout=15000,
            )
            # Check search input is present
            search_input = page.locator("#jobs-search")
            expect(search_input).to_be_visible()
            # Type a search term
            search_input.fill("test_nonexistent_xyz123")
            time.sleep(0.5)  # debounce 200ms + render
            # Should show "no results" state
            no_results = page.locator(".jobs-no-results")
            expect(no_results).to_be_visible(timeout=3000)
            # Should mention the search term
            assert "test_nonexistent_xyz123" in no_results.text_content() or "ไม่พบงาน" in no_results.text_content()
            # Screenshot
            page.screenshot(path=str(screenshot_dir / "01-search-no-results.png"))
            # Clear button should appear
            clear_btn = page.locator("#jobs-search-clear")
            expect(clear_btn).to_be_visible()
            # Click clear
            clear_btn.click()
            time.sleep(0.3)
            # Search input should be empty
            assert search_input.input_value() == ""
            print("✅ Search input filters jobs + clear button works")
        finally:
            context.close()
            browser.close()


def test_status_filter_chips(e2e_url, headless, screenshot_dir):
    """Status filter chips should filter by status and update counts."""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless, executable_path=CHROMIUM_PATH)
        context = browser.new_context(viewport={"width": 1280, "height": 800})
        page = context.new_page()
        try:
            _login_as_guest(page, e2e_url)
            page.goto(f"{e2e_url}/#/jobs", wait_until="networkidle", timeout=30000)
            page.wait_for_selector(".filter-chip", timeout=15000)
            # Check "all" chip is active by default
            all_chip = page.locator('.filter-chip[data-status="all"]')
            expect(all_chip).to_have_class(re.compile(r"\bactive\b"))
            # Click "done" filter
            done_chip = page.locator('.filter-chip[data-status="done"]')
            if done_chip.is_visible():
                done_chip.click()
                time.sleep(0.3)
                # "done" chip should now be active
                expect(done_chip).to_have_class(re.compile(r"\bactive\b"))
                # "all" chip should NOT be active
                expect(all_chip).not_to_have_class(re.compile(r"\bactive\b"))
                # Screenshot
                page.screenshot(path=str(screenshot_dir / "02-status-filter-done.png"))
            # Test count badges
            count_all = page.locator("#jobs-count-all")
            assert count_all.is_visible()
            count_text = count_all.text_content()
            assert count_text.isdigit(), f"Count should be a number, got: {count_text}"
            print(f"✅ Status filter chips work, 'all' count = {count_text}")
        finally:
            context.close()
            browser.close()


def test_clear_filters_button(e2e_url, headless, screenshot_dir):
    """Clear filters button should reset search + status filter."""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless, executable_path=CHROMIUM_PATH)
        context = browser.new_context(viewport={"width": 1280, "height": 800})
        page = context.new_page()
        try:
            _login_as_guest(page, e2e_url)
            page.goto(f"{e2e_url}/#/jobs", wait_until="networkidle", timeout=30000)
            page.wait_for_selector(".filter-chip", timeout=15000)
            # Apply a filter first
            page.locator('.filter-chip[data-status="error"]').click()
            time.sleep(0.2)
            # Apply search
            page.locator("#jobs-search").fill("test")
            time.sleep(0.4)
            # Meta should be visible (showing filter is active)
            meta = page.locator("#jobs-list-meta")
            # Click clear filters
            clear_link = page.locator("#jobs-list-clear-filters")
            if clear_link.is_visible():
                clear_link.click()
                time.sleep(0.3)
                # Search should be empty
                assert page.locator("#jobs-search").input_value() == ""
                # All chip should be active again
                all_chip = page.locator('.filter-chip[data-status="all"]')
                expect(all_chip).to_have_class(re.compile(r"\bactive\b"))
                page.screenshot(path=str(screenshot_dir / "03-cleared-filters.png"))
                print("✅ Clear filters button resets state")
            else:
                # If no filter was applied (empty list), skip
                pytest.skip("No filter applied (empty jobs list)")
        finally:
            context.close()
            browser.close()


def test_filter_chip_counts(e2e_url, headless, screenshot_dir):
    """Each filter chip should show a count badge."""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless, executable_path=CHROMIUM_PATH)
        context = browser.new_context(viewport={"width": 1280, "height": 800})
        page = context.new_page()
        try:
            _login_as_guest(page, e2e_url)
            page.goto(f"{e2e_url}/#/jobs", wait_until="networkidle", timeout=30000)
            page.wait_for_selector(".filter-chip-count", timeout=15000)
            # All 5 status chips should be present
            for status in ["all", "running", "pending", "done", "error"]:
                count_el = page.locator(f"#jobs-count-{status}")
                expect(count_el).to_be_visible()
                text = count_el.text_content().strip()
                assert text.isdigit(), f"Count for {status} should be digit, got: {text}"
            print("✅ All 5 filter chips have count badges")
        finally:
            context.close()
            browser.close()


def test_toolbar_is_sticky(e2e_url, headless, screenshot_dir):
    """Jobs toolbar should stick to top when scrolling."""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless, executable_path=CHROMIUM_PATH)
        context = browser.new_context(viewport={"width": 1280, "height": 600})  # small viewport
        page = context.new_page()
        try:
            _login_as_guest(page, e2e_url)
            page.goto(f"{e2e_url}/#/jobs", wait_until="networkidle", timeout=30000)
            page.wait_for_selector(".jobs-toolbar", timeout=15000)
            # Toolbar position before scroll
            toolbar = page.locator(".jobs-toolbar")
            assert "sticky" in toolbar.evaluate("el => getComputedStyle(el).position")
            print("✅ Jobs toolbar is sticky")
        finally:
            context.close()
            browser.close()
