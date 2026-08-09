"""
Playwright E2E test for AutoSu Studio v0.5.2
- Auto-save drafts for new-job + normalize forms
- localStorage persistence
- Try sample / Clear draft buttons
- Reload restores state

Run standalone:
    .venv/bin/python tests/e2e/test_drafts.py

Run with pytest:
    .venv/bin/pytest tests/e2e/test_drafts.py -v
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import time
import urllib.request
from pathlib import Path
from typing import Any

from playwright.async_api import (
    Browser,
    BrowserContext,
    Page,
    async_playwright,
    expect,
)

API_BASE_DEFAULT = "https://freesub.cutdee.com"


async def _run_e2e(base_url: str, headless: bool = True) -> dict:
    """Run the drafts E2E test. Returns a summary dict."""
    summary: dict[str, Any] = {
        "base_url": base_url,
        "tests": {},
    }

    async with async_playwright() as p:
        browser: Browser = await p.chromium.launch(
            headless=headless,
            executable_path=os.environ.get("CHROMIUM_PATH", "/root/.cache/ms-playwright/chromium-1223/chrome-linux/chrome"),
            args=["--no-sandbox", "--disable-dev-shm-usage"],
        )
        context: BrowserContext = await browser.new_context(
            viewport={"width": 1400, "height": 900},
            ignore_https_errors=True,
        )
        page: Page = await context.new_page()

        # ============================================================
        # TEST 1: Normalize - Try sample → save → reload → restore
        # ============================================================
        print("=" * 60)
        print("TEST 1: Normalize draft save/restore")
        print("=" * 60)

        await page.goto(f"{base_url}/#/normalize", wait_until="domcontentloaded", timeout=30000)
        await page.wait_for_timeout(3000)

        # Clear any existing draft
        await page.evaluate("() => localStorage.removeItem('autosu_draft_v1_normalize')")
        await page.reload(wait_until="domcontentloaded")
        await page.wait_for_timeout(3000)

        # Verify the buttons exist
        for btn_id in ["normalize-try-sample", "normalize-clear-draft", "normalize-draft-indicator"]:
            count = await page.locator(f"#{btn_id}").count()
            summary["tests"][f"normalize_{btn_id}_exists"] = count == 1
            print(f"  #{btn_id}: {count}")

        # Click Try sample
        await page.click("#normalize-try-sample", timeout=10000)
        await page.wait_for_timeout(1500)
        lufs = await page.locator("#norm-lufs").input_value()
        silence = await page.locator("#norm-remove-silence").is_checked()
        crf = await page.locator("#norm-crf").input_value()
        print(f"  After Try sample: lufs={lufs}, silence={silence}, crf={crf}")
        summary["tests"]["normalize_try_sample_fills"] = (
            lufs == "-16" and silence and crf == "20"
        )

        # Check localStorage
        draft_data = await page.evaluate(
            "() => JSON.parse(localStorage.getItem('autosu_draft_v1_normalize') || 'null')"
        )
        if draft_data and draft_data.get("state"):
            s = draft_data["state"]
            summary["tests"]["normalize_draft_saved"] = (
                s.get("audio_lufs") == "-16"
                and s.get("remove_silence") is True
                and s.get("video_crf") == "20"
            )
            print(f"  Draft: {s}")
        else:
            summary["tests"]["normalize_draft_saved"] = False

        # Check indicator visible
        ind_visible = await page.locator("#normalize-draft-indicator").is_visible()
        ind_text = await page.locator("#normalize-draft-indicator").inner_text() if ind_visible else ""
        summary["tests"]["normalize_indicator_visible"] = ind_visible
        print(f"  Indicator: visible={ind_visible}, text='{ind_text}'")

        # Hard reload
        print("  Reloading...")
        await page.reload(wait_until="domcontentloaded")
        await page.wait_for_timeout(4000)

        # Verify draft restored
        lufs_after = await page.locator("#norm-lufs").input_value()
        silence_after = await page.locator("#norm-remove-silence").is_checked()
        crf_after = await page.locator("#norm-crf").input_value()
        print(f"  After reload: lufs={lufs_after}, silence={silence_after}, crf={crf_after}")
        summary["tests"]["normalize_draft_restored"] = (
            lufs_after == "-16" and silence_after and crf_after == "20"
        )

        await page.screenshot(path="/tmp/drafts_normalize.png", full_page=True)

        # Clear draft via button
        await page.click("#normalize-clear-draft", timeout=10000)
        await page.wait_for_timeout(1500)
        after_clear = await page.evaluate(
            "() => localStorage.getItem('autosu_draft_v1_normalize')"
        )
        summary["tests"]["normalize_draft_cleared"] = after_clear is None
        print(f"  After clear: {after_clear}")

        # ============================================================
        # TEST 2: NewJob - Try sample → save → reload → restore
        # ============================================================
        print("\n" + "=" * 60)
        print("TEST 2: NewJob draft save/restore")
        print("=" * 60)

        await page.goto(f"{base_url}/#/new", wait_until="domcontentloaded", timeout=30000)
        await page.wait_for_timeout(3000)
        await page.evaluate("() => localStorage.removeItem('autosu_draft_v1_newjob')")
        await page.reload(wait_until="domcontentloaded")
        await page.wait_for_timeout(3000)

        # Verify buttons
        for btn_id in ["newjob-try-sample", "newjob-clear-draft", "newjob-draft-indicator"]:
            count = await page.locator(f"#{btn_id}").count()
            summary["tests"][f"newjob_{btn_id}_exists"] = count == 1
            print(f"  #{btn_id}: {count}")

        # Try sample
        await page.click("#newjob-try-sample", timeout=10000)
        await page.wait_for_timeout(1500)
        model = await page.locator("#opt-model").input_value()
        lang = await page.locator("#opt-language").input_value()
        print(f"  After Try sample: model={model}, lang={lang}")
        summary["tests"]["newjob_try_sample_fills"] = (model == "pathumma" and lang == "th")

        # Check localStorage
        nj_draft = await page.evaluate(
            "() => JSON.parse(localStorage.getItem('autosu_draft_v1_newjob') || 'null')"
        )
        if nj_draft and nj_draft.get("state"):
            s = nj_draft["state"]
            summary["tests"]["newjob_draft_saved"] = (
                s.get("model_name") == "pathumma" and s.get("language") == "th"
            )
            print(f"  Draft: {s}")
        else:
            summary["tests"]["newjob_draft_saved"] = False

        # Reload
        print("  Reloading...")
        await page.reload(wait_until="domcontentloaded")
        await page.wait_for_timeout(4000)

        model_after = await page.locator("#opt-model").input_value()
        lang_after = await page.locator("#opt-language").input_value()
        print(f"  After reload: model={model_after}, lang={lang_after}")
        summary["tests"]["newjob_draft_restored"] = (model_after == "pathumma" and lang_after == "th")

        await page.screenshot(path="/tmp/drafts_newjob.png", full_page=True)

        # ============================================================
        # Summary
        # ============================================================
        print("\n" + "=" * 60)
        print("RESULTS")
        print("=" * 60)
        for k, v in summary["tests"].items():
            print(f"  {'✅' if v else '❌'} {k}: {v}")

        all_pass = all(summary["tests"].values())
        print(f"\n{'✅ ALL PASS' if all_pass else '❌ Some failed'}")

        await context.close()
        await browser.close()

    return summary


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default=os.environ.get("AUTOSU_E2E_URL", API_BASE_DEFAULT))
    parser.add_argument("--no-headless", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    summary = asyncio.run(_run_e2e(args.url, headless=not args.no_headless))
    if args.json:
        print(json.dumps(summary, indent=2))

    sys.exit(0 if all(summary["tests"].values()) else 1)


if __name__ == "__main__":
    main()
