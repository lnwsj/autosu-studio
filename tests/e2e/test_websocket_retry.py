"""
Playwright E2E test for AutoSu Studio v0.5.1
- WebSocket real-time progress (/ws/jobs/{id}?token=...)
- Per-phase retry (Re-transcribe / Re-burn / Full re-run)

Run standalone:
    .venv/bin/python tests/e2e/test_websocket_retry.py [--url=URL] [--no-headless]

Run with pytest:
    .venv/bin/pytest tests/e2e/test_websocket_retry.py -v

Environment:
    AUTOSU_E2E_URL      Base URL (default: https://freesub.cutdee.com)
    AUTOSU_E2E_HEADLESS Run headless (default: true)
    AUTOSU_E2E_KEEP     Keep browser open on failure (default: false)
    AUTOSU_E2E_VIDEO    Record video (default: false)
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
import urllib.request
from pathlib import Path

from playwright.async_api import (
    Browser,
    BrowserContext,
    Page,
    async_playwright,
    expect,
)

# Project-level
API_BASE_DEFAULT = "https://freesub.cutdee.com"
SCREENSHOTS_DIR = Path(__file__).parent / "screenshots" / "ws_retry"


def _create_test_job(base_url: str) -> tuple[str, str, str]:
    """Create a test job via API. Returns (user_id, token, job_id)."""
    base = base_url.rstrip("/")
    # 1. Guest login
    auth_req = urllib.request.Request(f"{base}/api/auth/guest", method="POST")
    with urllib.request.urlopen(auth_req, timeout=10) as r:
        auth = json.loads(r.read())
    token = auth["access_token"]
    user_id = str(auth["user"]["id"])
    print(f"  [setup] user_id={user_id}, token={token[:20]}...")

    # 2. Init upload
    init_req = urllib.request.Request(
        f"{base}/api/uploads/init",
        data=json.dumps({"filename": "e2e_ws_retry.mp4", "size": 1000, "chunks": 1}).encode(),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"},
        method="POST",
    )
    with urllib.request.urlopen(init_req, timeout=10) as r:
        upload_id = json.loads(r.read())["upload_id"]

    # 3. Create a tiny mp4 (3-second testsrc 320x240)
    test_video = SCREENSHOTS_DIR.parent / "fixtures" / "test.mp4"
    test_video.parent.mkdir(parents=True, exist_ok=True)
    if not test_video.exists():
        import subprocess
        subprocess.run(
            [
                "ffmpeg", "-y", "-f", "lavfi",
                "-i", "testsrc=duration=3:size=320x240:rate=15",
                "-c:v", "libx264", "-pix_fmt", "yuv420p",
                str(test_video),
            ],
            capture_output=True, check=True, timeout=15,
        )

    # 4. Upload chunk
    with open(test_video, "rb") as f:
        chunk_data = f.read()
    chunk_req = urllib.request.Request(
        f"{base}/api/uploads/{upload_id}/chunk?index=0",
        data=chunk_data,
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/octet-stream"},
        method="POST",
    )
    with urllib.request.urlopen(chunk_req, timeout=30) as r:
        pass

    # 5. Complete (creates the autosu job)
    complete_data = json.dumps({
        "filename": "e2e_ws_retry.mp4",
        "settings": {"model_name": "pathumma", "language": "th", "burn_in": True},
    })
    complete_req = urllib.request.Request(
        f"{base}/api/uploads/{upload_id}/complete",
        data=complete_data.encode(),
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(complete_req, timeout=30) as r:
        job = json.loads(r.read())
    job_id = job["job_id"]
    print(f"  [setup] job_id={job_id}")
    return user_id, token, job_id


async def _run_e2e(base_url: str, headless: bool, record_video: bool) -> dict:
    """Run the full E2E test. Returns a summary dict."""
    SCREENSHOTS_DIR.mkdir(parents=True, exist_ok=True)
    print("=" * 60)
    print("PRE: Create test job via API")
    print("=" * 60)
    user_id, token, job_id = _create_test_job(base_url)

    summary = {
        "base_url": base_url,
        "user_id": user_id,
        "job_id": job_id,
        "ws_connections": [],
        "ws_frames_total": 0,
        "live_badge_seen": False,
        "retry_buttons": {},
        "reburn_clicked": False,
        "errors": [],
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
            record_video_dir=str(SCREENSHOTS_DIR) if record_video else None,
        )
        page: Page = await context.new_page()

        # Inject full auth session into localStorage so browser uses the SAME user
        me_req = urllib.request.Request(f"{base_url.rstrip('/')}/api/auth/me", headers={"Authorization": f"Bearer {token}"})
        with urllib.request.urlopen(me_req, timeout=10) as r:
            me_data = json.loads(r.read())
        session_data = json.dumps({"user": me_data, "access_token": token, "refresh_token": ""})
        session_escaped = session_data.replace("\\", "\\\\").replace("'", "\\'").replace("\n", "\\n")
        await context.add_init_script(
            f"localStorage.setItem('autosu_auth_v1', '{session_escaped}');"
        )

        # Track WebSocket frames
        def on_ws(ws):
            entry = {"url": ws.url, "opened_at": time.time(), "frames": []}
            summary["ws_connections"].append(entry)

            def on_frame(payload):
                text = payload if isinstance(payload, str) else (payload.payload if hasattr(payload, "payload") else str(payload))
                entry["frames"].append(str(text)[:200])
                summary["ws_frames_total"] += 1

            def on_close():
                entry["closed_at"] = time.time()

            ws.on("framereceived", on_frame)
            ws.on("close", on_close)
        page.on("websocket", on_ws)

        # Track console errors
        console_errors = []
        page.on("pageerror", lambda err: console_errors.append(str(err)))
        page.on("console", lambda msg: console_errors.append(f"[{msg.type}] {msg.text}") if msg.type in ("error",) else None)

        # STEP 1: Load landing
        print("\n" + "=" * 60)
        print("STEP 1: Load landing (auto-guest + injected session)")
        print("=" * 60)
        await page.goto(f"{base_url}/", wait_until="domcontentloaded", timeout=30000)
        await page.wait_for_timeout(2000)
        await page.screenshot(path=str(SCREENSHOTS_DIR / "01_landing.png"))
        assert page.url.startswith(base_url), f"Unexpected URL: {page.url}"

        # STEP 2: Navigate to job detail
        print("\n" + "=" * 60)
        print(f"STEP 2: Navigate to /#/jobs/{job_id[:8]}...")
        print("=" * 60)
        await page.goto(f"{base_url}/#/jobs/{job_id}", wait_until="domcontentloaded", timeout=30000)
        await page.wait_for_timeout(5000)  # Give WS time to connect
        await page.screenshot(path=str(SCREENSHOTS_DIR / "02_job_detail.png"), full_page=True)

        # Verify WS connection
        ws_for_jobs = [c for c in summary["ws_connections"] if "/ws/" in c["url"]]
        assert len(ws_for_jobs) >= 1, f"No WebSocket connection to /ws/ (got {len(summary['ws_connections'])} total)"
        print(f"  ✅ WebSocket connected: {len(ws_for_jobs)} connections")

        # STEP 3: Verify live badge
        print("\n" + "=" * 60)
        print("STEP 3: Verify WebSocket badge")
        print("=" * 60)
        # Look for the connection state indicator
        try:
            live_span = page.locator('span[title*="WebSocket"], span[title*="live"], span[title*="No live"]').first
            await expect(live_span).to_be_visible(timeout=5000)
            title = await live_span.get_attribute("title")
            text = (await live_span.inner_text()).strip()
            print(f"  ✅ Badge visible: '{text}' (title='{title}')")
            summary["live_badge_seen"] = True
            summary["live_badge"] = {"text": text, "title": title}
        except Exception as e:
            summary["errors"].append(f"live badge: {e}")
            print(f"  ❌ Live badge not found: {e}")

        # STEP 4: Wait for job done
        print("\n" + "=" * 60)
        print("STEP 4: Wait for job done (max 120s)")
        print("=" * 60)
        done = False
        for i in range(120):
            await page.wait_for_timeout(1000)
            # Check for the status text
            for txt in ["done", "เสร็จสิ้น", "เสร็จ", "สำเร็จ"]:
                loc = page.locator(f"text=/{txt}/i")
                if await loc.count() > 0:
                    visible_count = sum(1 for j in range(await loc.count()) if await loc.nth(j).is_visible())
                    if visible_count > 0:
                        print(f"  ✅ Job DONE detected after {i+1}s ('{txt}')")
                        done = True
                        break
            if done:
                break
            if i % 15 == 14:
                print(f"  {i+1}s elapsed (ws frames so far: {summary['ws_frames_total']})")
        await page.screenshot(path=str(SCREENSHOTS_DIR / "04_done.png"), full_page=True)
        summary["done_detected"] = done
        summary["ws_frames_total"] = sum(len(c["frames"]) for c in summary["ws_connections"])

        # STEP 5: Verify retry buttons
        print("\n" + "=" * 60)
        print("STEP 5: Verify 3 retry buttons")
        print("=" * 60)
        # Wait for buttons to be rendered (they appear only for done jobs)
        for i in range(30):
            try:
                rb = page.locator('#jd-retry-burn').first
                if await rb.count() > 0 and await rb.is_visible():
                    break
            except:
                pass
            await page.wait_for_timeout(1000)

        for label, btn_id in [
            ("Re-transcribe", "jd-retry-transcribe"),
            ("Re-burn", "jd-retry-burn"),
            ("Full re-run", "jd-retry-all"),
        ]:
            try:
                btn = page.locator(f"#{btn_id}").first
                count = await page.locator(f"#{btn_id}").count()
                if count > 0:
                    visible = await btn.is_visible()
                    disabled = await btn.is_disabled()
                    text = (await btn.inner_text()).strip() if visible else ""
                    summary["retry_buttons"][label] = {"id": btn_id, "count": count, "visible": visible, "disabled": disabled, "text": text}
                    print(f"  ✅ #{btn_id}: visible={visible}, disabled={disabled}, text='{text}'")
                else:
                    summary["errors"].append(f"#{btn_id} not found")
                    print(f"  ❌ #{btn_id} not found")
            except Exception as e:
                summary["errors"].append(f"#{btn_id}: {e}")
                print(f"  ❌ #{btn_id}: {e}")

        # STEP 6: Click Re-burn (safest, no model re-load)
        print("\n" + "=" * 60)
        print("STEP 6: Click Re-burn button (if enabled)")
        print("=" * 60)
        try:
            rb = page.locator("#jd-retry-burn").first
            if await rb.count() > 0 and await rb.is_visible() and not await rb.is_disabled():
                ws_before = sum(len(c["frames"]) for c in summary["ws_connections"])
                await rb.click()
                summary["reburn_clicked"] = True
                print(f"  ✅ Clicked Re-burn")
                # Wait for new activity
                await page.wait_for_timeout(3000)
                ws_after = sum(len(c["frames"]) for c in summary["ws_connections"])
                print(f"  WS frames: {ws_before} → {ws_after} (delta: {ws_after - ws_before})")
                await page.screenshot(path=str(SCREENSHOTS_DIR / "06_reburn.png"), full_page=True)
            else:
                print(f"  ⚠ Re-burn not clickable (likely no cues from synthetic test video)")
        except Exception as e:
            summary["errors"].append(f"reburn click: {e}")
            print(f"  ❌ Re-burn click failed: {e}")

        await page.wait_for_timeout(2000)
        await page.screenshot(path=str(SCREENSHOTS_DIR / "07_final.png"), full_page=True)

        if console_errors:
            summary["console_errors"] = console_errors[:10]
            print(f"\n  Console errors ({len(console_errors)}):")
            for e in console_errors[:5]:
                print(f"    {e[:200]}")

        await context.close()
        await browser.close()

    return summary


def main():
    parser = argparse.ArgumentParser(description="AutoSu Studio v0.5.1 WebSocket + Retry E2E test")
    parser.add_argument("--url", default=os.environ.get("AUTOSU_E2E_URL", API_BASE_DEFAULT), help="Base URL")
    parser.add_argument("--no-headless", action="store_true", default=not os.environ.get("AUTOSU_E2E_HEADLESS", "1") == "1")
    parser.add_argument("--video", action="store_true", default=os.environ.get("AUTOSU_E2E_VIDEO", "0") == "1")
    parser.add_argument("--json", action="store_true", help="Print JSON summary only")
    args = parser.parse_args()

    print(f"Running E2E test against: {args.url}")
    print(f"Headless: {not args.no_headless}, Video: {args.video}")

    summary = asyncio.run(_run_e2e(args.url, headless=not args.no_headless, record_video=args.video))

    if args.json:
        print(json.dumps(summary, indent=2, default=str))
    else:
        print("\n" + "=" * 60)
        print("SUMMARY")
        print("=" * 60)
        print(json.dumps(summary, indent=2, default=str))

    # Exit code
    if summary.get("errors"):
        print(f"\n❌ {len(summary['errors'])} errors")
        sys.exit(1)
    if not summary.get("live_badge_seen"):
        print(f"\n❌ Live badge not seen")
        sys.exit(1)
    if not summary.get("retry_buttons"):
        print(f"\n❌ No retry buttons found")
        sys.exit(1)
    print("\n✅ All checks passed")


if __name__ == "__main__":
    main()
