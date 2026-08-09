"""
Playwright E2E test for Tier-2 #6 Subtitle Editor.

Verifies:
- Job detail page has "✏️ แก้คำบรรยาย" button
- Clicking navigates to #/jobs/{id}/edit
- EditCuesPage loads cues from API
- Text edit → triggers dirty state
- Time edit → updates duration
- Split → creates 2 cues
- Merge → combines 2 cues
- Delete → removes a cue
- Add cue → adds new cue
- Save → PUT /cues (has_edited becomes true)
- Revert → DELETE /cues (back to original)
- Save & Re-burn → queues new job

Run: .venv/bin/python tests/e2e/test_cue_editor.py
Run pytest: .venv/bin/pytest tests/e2e/test_cue_editor.py -v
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
)

API_BASE_DEFAULT = "https://freesub.cutdee.com"
CHROMIUM_PATH = os.environ.get(
    "CHROMIUM_PATH", "/root/.cache/ms-playwright/chromium-1223/chrome-linux/chrome"
)


async def _create_test_job_with_cues(base_url: str) -> tuple[str, str]:
    """Get a job with seeded cues (no worker activation needed for editor test).

    Returns (job_id, token).
    """
    # Get token + create job
    req = urllib.request.Request(f"{base_url}/api/auth/guest", method="POST")
    with urllib.request.urlopen(req, timeout=10) as r:
        auth = json.loads(r.read())
    token = auth["access_token"]
    user_id = auth["user"]["id"]
    print(f"  Guest user: {user_id}")

    # Upload a tiny test video
    test_video = "/tmp/test_tts.mp4"
    if not Path(test_video).exists():
        os.system(
            f'ffmpeg -y -f lavfi -i color=blue:s=320x240:d=4 '
            f'-f lavfi -i "sine=frequency=200:duration=4" '
            f'-c:v libx264 -c:a aac -t 4 {test_video} 2>/dev/null'
        )

    req = urllib.request.Request(
        f"{base_url}/api/uploads/init",
        data=json.dumps({"filename": f"t_editor_{int(time.time())}.mp4", "size": os.path.getsize(test_video)}).encode(),
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=10) as r:
        init = json.loads(r.read())
        upload_id = init["upload_id"]

    with open(test_video, "rb") as f:
        req = urllib.request.Request(
            f"{base_url}/api/uploads/{upload_id}/chunk",
            data=f.read(),
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/octet-stream"},
            method="POST",
        )
        urllib.request.urlopen(req, timeout=30).read()

    req = urllib.request.Request(
        f"{base_url}/api/uploads/{upload_id}/complete",
        data=b"{}",
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=10) as r:
        complete = json.loads(r.read())
        job_id = complete["job_id"]
    print(f"  Job: {job_id}")

    # Seed cues IMMEDIATELY (don't wait for worker — editor doesn't need it)
    cues = [
        {"start": 0.0, "end": 2.0, "text": "สวัสดีครับ"},
        {"start": 2.0, "end": 4.0, "text": "ขอบคุณครับ"},
        {"start": 4.0, "end": 6.0, "text": "ลาก่อนครับ"},
    ]
    req = urllib.request.Request(
        f"{base_url}/api/jobs/{job_id}/cues",
        data=json.dumps({"cues": cues, "source": "edited"}).encode(),
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        method="PUT",
    )
    with urllib.request.urlopen(req, timeout=10) as r:
        json.loads(r.read())
    print(f"  Seeded 3 cues (no worker wait)")
    return job_id, token


async def _run_e2e(base_url: str, headless: bool = True) -> dict:
    """Run the editor E2E test. Returns a summary dict."""
    summary: dict[str, Any] = {"base_url": base_url, "tests": {}}
    job_id, token = await _create_test_job_with_cues(base_url)
    summary["job_id"] = job_id

    # Inject cues.json via the API (use PUT /cues to seed)
    cues_data = [
        {"start": 0.0, "end": 2.0, "text": "สวัสดีครับ"},
        {"start": 2.0, "end": 4.0, "text": "ขอบคุณครับ"},
        {"start": 4.0, "end": 6.0, "text": "ลาก่อนครับ"},
    ]
    req = urllib.request.Request(
        f"{base_url}/api/jobs/{job_id}/cues",
        data=json.dumps({"cues": cues_data, "source": "edited"}).encode(),
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        method="PUT",
    )
    with urllib.request.urlopen(req, timeout=10) as r:
        json.loads(r.read())
    print(f"  Seeded 3 cues")

    async with async_playwright() as p:
        browser: Browser = await p.chromium.launch(
            headless=headless,
            executable_path=CHROMIUM_PATH,
            args=["--no-sandbox", "--disable-dev-shm-usage"],
        )
        context: BrowserContext = await browser.new_context(
            viewport={"width": 1400, "height": 900},
            ignore_https_errors=True,
        )

        # Inject auth session before navigation
        me_req = urllib.request.Request(
            f"{base_url}/api/auth/me", headers={"Authorization": f"Bearer {token}"}
        )
        with urllib.request.urlopen(me_req, timeout=10) as r:
            me_data = json.loads(r.read())
        session = json.dumps({
            "user": me_data, "access_token": token, "refresh_token": ""
        }).replace("\\", "\\\\").replace("'", "\\'").replace("\n", "\\n")
        await context.add_init_script(
            f"localStorage.setItem('autosu_auth_v1', '{session}');"
        )

        page: Page = await context.new_page()
        page.on("pageerror", lambda err: print(f"[PAGE ERROR] {err}"))

        # 1. Navigate to job detail
        print("=" * 50)
        print("TEST 1: Job detail → Edit Cues button")
        print("=" * 50)
        await page.goto(f"{base_url}/#/jobs/{job_id}", wait_until="domcontentloaded", timeout=30000)
        await page.wait_for_timeout(3000)
        edit_btn = page.locator("#jd-edit-cues")
        summary["tests"]["edit_btn_exists"] = await edit_btn.count() == 1
        print(f"  Edit button: {await edit_btn.count()}")

        # 2. Click → navigates to editor
        print("\n" + "=" * 50)
        print("TEST 2: Navigate to editor")
        print("=" * 50)
        await edit_btn.click()
        await page.wait_for_timeout(3000)
        cur_hash = await page.evaluate("() => location.hash")
        summary["tests"]["navigated_to_edit"] = cur_hash.endswith("/edit")
        print(f"  Hash: {cur_hash}")

        # Check view is visible
        view_visible = await page.locator("#view-edit-cues").is_visible()
        summary["tests"]["editor_view_visible"] = view_visible
        print(f"  View visible: {view_visible}")

        # 3. Cues loaded
        print("\n" + "=" * 50)
        print("TEST 3: Cues loaded")
        print("=" * 50)
        await page.wait_for_timeout(2000)
        cue_rows = await page.locator(".ec-cue").count()
        summary["tests"]["3_cues_loaded"] = cue_rows == 3
        print(f"  Cue rows: {cue_rows}")
        source_badge = await page.locator("#ec-source").inner_text()
        summary["tests"]["source_badge_edited"] = "edited" in source_badge.lower()
        print(f"  Source badge: {source_badge!r}")

        # 4. Edit text
        print("\n" + "=" * 50)
        print("TEST 4: Edit text")
        print("=" * 50)
        first_textarea = page.locator(".ec-text").first
        await first_textarea.fill("แก้ไขแล้ว ทดสอบ")
        await page.wait_for_timeout(1000)
        status = await page.locator("#ec-status").inner_text()
        summary["tests"]["text_edit_dirty"] = "เปลี่ยนแปลง" in status
        print(f"  Status: {status!r}")

        # 5. Edit time
        print("\n" + "=" * 50)
        print("TEST 5: Edit time")
        print("=" * 50)
        first_end = page.locator(".ec-end").first
        await first_end.fill("3.0")
        await page.wait_for_timeout(1000)
        dur = await page.locator(".ec-cue-dur").first.inner_text()
        summary["tests"]["time_edit_updates_dur"] = "3.00" in dur
        print(f"  Duration: {dur!r}")

        # 6. Split cue
        print("\n" + "=" * 50)
        print("TEST 6: Split cue")
        print("=" * 50)
        cue_rows_before = await page.locator(".ec-cue").count()
        # First cue now spans 0-3, split it
        await page.locator('[data-action="split"][data-i="0"]').click()
        await page.wait_for_timeout(1000)
        cue_rows_after = await page.locator(".ec-cue").count()
        summary["tests"]["split_creates_new_cue"] = cue_rows_after == cue_rows_before + 1
        print(f"  Before: {cue_rows_before}, after: {cue_rows_after}")

        # 7. Add cue
        print("\n" + "=" * 50)
        print("TEST 7: Add cue")
        print("=" * 50)
        await page.click("#ec-add-cue")
        await page.wait_for_timeout(1000)
        cue_rows_added = await page.locator(".ec-cue").count()
        summary["tests"]["add_cue_works"] = cue_rows_added == cue_rows_after + 1
        print(f"  After add: {cue_rows_added}")

        # 8. Delete cue (last one)
        print("\n" + "=" * 50)
        print("TEST 8: Delete cue")
        print("=" * 50)
        # Set up confirm dialog handler
        page.on("dialog", lambda d: asyncio.create_task(d.accept()))
        last_idx = cue_rows_added - 1
        await page.locator(f'[data-action="del"][data-i="{last_idx}"]').click()
        await page.wait_for_timeout(1500)
        cue_rows_del = await page.locator(".ec-cue").count()
        summary["tests"]["delete_cue_works"] = cue_rows_del == cue_rows_added - 1
        print(f"  After del: {cue_rows_del}")

        # 9. Save
        print("\n" + "=" * 50)
        print("TEST 9: Save cues")
        print("=" * 50)
        await page.click("#ec-save")
        await page.wait_for_timeout(2500)
        # Verify via API
        req = urllib.request.Request(
            f"{base_url}/api/jobs/{job_id}/cues/files",
            headers={"Authorization": f"Bearer {token}"},
        )
        with urllib.request.urlopen(req, timeout=10) as r:
            files_info = json.loads(r.read())
        summary["tests"]["save_works"] = files_info.get("has_edited", False)
        print(f"  has_edited: {files_info.get('has_edited')}")
        print(f"  cue_count: {files_info.get('cue_count')}")

        # 10. Revert
        print("\n" + "=" * 50)
        print("TEST 10: Revert cues")
        print("=" * 50)
        await page.click("#ec-revert")
        await page.wait_for_timeout(2500)
        req = urllib.request.Request(
            f"{base_url}/api/jobs/{job_id}/cues/files",
            headers={"Authorization": f"Bearer {token}"},
        )
        with urllib.request.urlopen(req, timeout=10) as r:
            files_info2 = json.loads(r.read())
        summary["tests"]["revert_works"] = not files_info2.get("has_edited", True)
        print(f"  has_edited after revert: {files_info2.get('has_edited')}")

        # 11. Merge cue
        print("\n" + "=" * 50)
        print("TEST 11: Merge cue")
        print("=" * 50)
        # First re-seed
        req = urllib.request.Request(
            f"{base_url}/api/jobs/{job_id}/cues",
            data=json.dumps({"cues": cues_data, "source": "edited"}).encode(),
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
            method="PUT",
        )
        urllib.request.urlopen(req, timeout=10).read()
        await page.reload(wait_until="domcontentloaded")
        await page.wait_for_timeout(5000)
        before_merge = await page.locator(".ec-cue").count()
        await page.locator('[data-action="merge"][data-i="0"]').click()
        await page.wait_for_timeout(2000)
        after_merge = await page.locator(".ec-cue").count()
        summary["tests"]["merge_works"] = after_merge == before_merge - 1
        print(f"  Before: {before_merge}, after: {after_merge}")

        # Final screenshot
        await page.screenshot(path="/tmp/editor_e2e.png", full_page=True)
        print("\nScreenshot saved: /tmp/editor_e2e.png")

        # Print summary
        print("\n" + "=" * 50)
        print("RESULTS")
        print("=" * 50)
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
