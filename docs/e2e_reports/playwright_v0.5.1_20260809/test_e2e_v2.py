import sys
sys.stdout = open(sys.stdout.fileno(), 'w', buffering=1)
"""Playwright E2E test for AutoSu Studio v0.5.1 - focused on WebSocket + Retry UI

This version:
1. Creates a job via API (skip the wizard form)
2. Auto-guest login via the site
3. Navigate to /#/jobs/{id} (job detail)
4. Verify WS badge "live" appears
5. Verify progress shows in real-time
6. Wait for job done
7. Verify 3 retry buttons appear
8. Click Re-burn
9. Verify new WS connection + new job done
"""
import asyncio
import json
import time
import urllib.request
from pathlib import Path
from playwright.async_api import async_playwright

SCREENSHOTS_DIR = Path("/tmp/e2e_test/screenshots_v2")
SCREENSHOTS_DIR.mkdir(parents=True, exist_ok=True)

API_BASE = "https://freesub.cutdee.com/api"

def create_test_job():
    """Create a job via API and return the job_id + token"""
    # Guest login
    auth_req = urllib.request.Request(f"{API_BASE}/auth/guest", method="POST")
    with urllib.request.urlopen(auth_req, timeout=10) as r:
        auth = json.loads(r.read())
        token = auth["access_token"]
        user_id = auth["user"]["id"]
    print(f"  Auth: user_id={user_id}, token={token[:30]}...")

    # Init upload
    init_req = urllib.request.Request(
        f"{API_BASE}/uploads/init",
        data=json.dumps({"filename": "e2e_test.mp4", "size": 1000, "chunks": 1}).encode(),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"},
        method="POST"
    )
    with urllib.request.urlopen(init_req, timeout=10) as r:
        upload_id = json.loads(r.read())["upload_id"]

    # Upload chunk
    with open("/tmp/e2e_test/test.mp4", "rb") as f:
        chunk_data = f.read()
    chunk_req = urllib.request.Request(
        f"{API_BASE}/uploads/{upload_id}/chunk?index=0",
        data=chunk_data,
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/octet-stream"},
        method="POST"
    )
    with urllib.request.urlopen(chunk_req, timeout=30) as r:
        pass

    # Complete
    complete_data = json.dumps({
        "filename": "e2e_test.mp4",
        "settings": {"model_name": "pathumma", "language": "th", "burn_in": True}
    })
    complete_req = urllib.request.Request(
        f"{API_BASE}/uploads/{upload_id}/complete",
        data=complete_data.encode(),
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        method="POST"
    )
    with urllib.request.urlopen(complete_req, timeout=30) as r:
        job = json.loads(r.read())
    job_id = job["job_id"]
    print(f"  Job: {job_id}")
    return job_id, token

async def main():
    print("=" * 60)
    print("PRE: Create test job via API")
    print("=" * 60)
    job_id, token = create_test_job()

    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=True,
            executable_path='/root/.cache/ms-playwright/chromium-1223/chrome-linux/chrome',
            args=['--no-sandbox', '--disable-dev-shm-usage']
        )
        context = await browser.new_context(
            viewport={'width': 1400, 'height': 900},
            ignore_https_errors=True,
        )
        page = await context.new_page()

        # Set auth via cookies/localStorage? The site uses session cookies
        # Easier: log in as guest through the UI first
        console_logs = []
        page.on("console", lambda msg: console_logs.append(f"[{msg.type}] {msg.text}"))
        page.on("pageerror", lambda err: console_logs.append(f"[PAGE ERROR] {err}"))

        # WebSocket tracking
        ws_connections = []
        def on_ws(ws):
            entry = {"url": ws.url, "opened_at": time.time()}
            ws_connections.append(entry)
            ws.on("close", lambda: entry.update({"closed_at": time.time()}))
            ws.on("framereceived", lambda payload: entry.setdefault("frames", []).append(str(payload)[:200] if isinstance(payload, str) else (payload.payload if hasattr(payload, 'payload') else str(payload))[:200]))
        page.on("websocket", on_ws)

        # Track all requests
        api_requests = []
        def on_request(req):
            if "freesub.cutdee.com" in req.url and "/api/" in req.url:
                api_requests.append(f"{req.method} {req.url.split('/api/')[-1]}")
        page.on("request", on_request)

        # Inject full auth session into localStorage so browser uses the SAME user
        import json as _json
        # Get the full auth data with user object
        auth_req2 = urllib.request.Request(f"{API_BASE}/auth/guest", method="POST")
        with urllib.request.urlopen(auth_req2, timeout=10) as r:
            _auth2 = _json.loads(r.read())
        # But we need the user from the ORIGINAL auth (user 432)
        # The auth response includes user object - let me use a different approach
        # Use the original token's user by calling /api/auth/me
        me_req = urllib.request.Request(f"{API_BASE}/auth/me", headers={"Authorization": f"Bearer {token}"})
        with urllib.request.urlopen(me_req, timeout=10) as r:
            me_data = _json.loads(r.read())

        # Now inject the full session using the ORIGINAL token
        session_data = _json.dumps({
            "user": me_data,
            "access_token": token,
            "refresh_token": "",  # we don't have it from the original call - that's OK
        })
        # Escape for JS
        session_escaped = session_data.replace("\\", "\\\\").replace("'", "\\'").replace("\n", "\\n")
        await context.add_init_script(f"""
            localStorage.setItem('autosu_auth_v1', '{session_escaped}');
        """)

        print("\n" + "=" * 60)
        print("STEP 1: Load landing (with API token injected)")
        print("=" * 60)
        await page.goto("https://freesub.cutdee.com/", wait_until="domcontentloaded", timeout=30000)
        await page.wait_for_timeout(3000)
        await page.screenshot(path=str(SCREENSHOTS_DIR / "01_landing.png"))
        print(f"  URL: {page.url}")
        print(f"  API requests: {len(api_requests)}")
        for r in api_requests[-5:]:
            print(f"    {r}")

        print("\n" + "=" * 60)
        print(f"STEP 2: Navigate to /#/jobs/{job_id[:8]}...")
        print("=" * 60)
        await page.goto(f"https://freesub.cutdee.com/#/jobs/{job_id}", wait_until="domcontentloaded", timeout=30000)
        await page.wait_for_timeout(5000)  # Give it time to load + start WS
        await page.screenshot(path=str(SCREENSHOTS_DIR / "02_job_detail.png"), full_page=True)
        print(f"  URL: {page.url}")
        print(f"  WS connections: {len(ws_connections)}")
        for w in ws_connections:
            print(f"    {w['url'][:120]}")

        print("\n" + "=" * 60)
        print("STEP 3: Verify WebSocket badge / live indicator")
        print("=" * 60)
        # Look for badges/titles that indicate WS state
        for selector in [
            '[title*="WebSocket"]',
            '[title*="live"]',
            '[class*="live"]',
            '[class*="connected"]',
            'text=/live|connected|connected|เชื่อมต่อ/i',
        ]:
            try:
                count = await page.locator(selector).count()
                if count > 0:
                    print(f"  '{selector}': {count} matches")
                    for i in range(min(3, count)):
                        el = page.locator(selector).nth(i)
                        if await el.is_visible():
                            text = await el.inner_text() if await el.inner_text() else ""
                            title = await el.get_attribute("title") or ""
                            print(f"    {i}: text='{text[:60]}', title='{title[:60]}'")
            except Exception as e:
                pass

        # Check connection state via JS
        ws_state = await page.evaluate("""
            () => {
                const result = {};
                // Check for any element with connection-related text
                const all = document.querySelectorAll('*');
                const found = [];
                for (const el of all) {
                    const text = el.textContent || '';
                    const title = el.title || '';
                    if (title.includes('WebSocket') || title.includes('connected') || title.includes('live') || title.includes('SSE')) {
                        found.push({tag: el.tagName, title: title, text: text.slice(0, 60)});
                    }
                }
                return {found: found.slice(0, 10), total: all.length};
            }
        """)
        print(f"  JS search: {len(ws_state.get('found', []))} elements")
        for f in ws_state.get('found', [])[:5]:
            print(f"    {f}")

        print("\n" + "=" * 60)
        print("STEP 4: Wait for job done (max 120s)")
        print("=" * 60)
        done = False
        for i in range(120):
            await page.wait_for_timeout(1000)
            try:
                # Look for done state in various ways
                done_text = page.locator('text=/done|เสร็จสิ้น|เสร็จ|สำเร็จ/i')
                if await done_text.count() > 0:
                    for j in range(min(3, await done_text.count())):
                        el = done_text.nth(j)
                        if await el.is_visible():
                            print(f"  ✅ Found 'done' text after {i+1}s: '{await el.inner_text()[:50]}'")
                            done = True
                            break
                    if done:
                        break
            except:
                pass
            if i % 15 == 14:
                print(f"  {i+1}s... (ws frames so far: {sum(len(w.get('frames', [])) for w in ws_connections)})")
                await page.screenshot(path=str(SCREENSHOTS_DIR / f"03_progress_{i+1}s.png"))

        await page.screenshot(path=str(SCREENSHOTS_DIR / "04_done.png"), full_page=True)
        print(f"  Done detected: {done}")
        print(f"  Total WS frames received: {sum(len(w.get('frames', [])) for w in ws_connections)}")

        print("\n" + "=" * 60)
        print("STEP 5: Look for retry buttons (3 buttons expected)")
        print("=" * 60)
        retry_buttons = {}
        # Method 1: by text
        for label in ["Re-transcribe", "Re-burn", "Full re-run", "🎙", "🔥", "🔄", "รีทราน", "รีเบิร์น"]:
            try:
                btns = page.locator(f'button:has-text("{label}")')
                count = await btns.count()
                if count > 0:
                    for j in range(count):
                        el = btns.nth(j)
                        if await el.is_visible():
                            retry_buttons[label] = {"count": count, "visible": True}
                            text = await el.inner_text()
                            print(f"  ✅ '{label}' visible: '{text[:60]}'")
                            break
            except Exception as e:
                pass
        # Method 2: by ID
        for btn_id in ['jd-retry-transcribe', 'jd-retry-burn', 'jd-retry-all']:
            try:
                btn = page.locator(f'#{btn_id}')
                count = await btn.count()
                if count > 0:
                    el = btn.first
                    visible = await el.is_visible() if count > 0 else False
                    print(f"  ID '{btn_id}': count={count}, visible={visible}")
            except Exception as e:
                pass

        print("\n" + "=" * 60)
        print("STEP 6: Click Re-burn button (safest)")
        print("=" * 60)
        reburn_clicked = False
        for selector in [
            '#jd-retry-burn',
            'button:has-text("Re-burn")',
            'button:has-text("🔥")',
            'button:has-text("รีเบิร์น")',
        ]:
            try:
                btn = page.locator(selector).first
                if await btn.count() > 0 and await btn.is_visible():
                    ws_before = len(ws_connections)
                    print(f"  Clicking {selector}...")
                    await btn.click()
                    reburn_clicked = True
                    await page.wait_for_timeout(3000)
                    ws_after = len(ws_connections)
                    print(f"  WS connections: before={ws_before}, after={ws_after}")
                    print(f"  New WS opened: {ws_after > ws_before}")
                    await page.screenshot(path=str(SCREENSHOTS_DIR / "05_after_reburn.png"), full_page=True)
                    break
            except Exception as e:
                print(f"  {selector}: {e}")

        if reburn_clicked:
            print("\n  Waiting for re-burn to complete (max 30s)...")
            for i in range(30):
                await page.wait_for_timeout(1000)
                try:
                    done_text = page.locator('text=/done|เสร็จ/i')
                    if await done_text.count() > 0:
                        for j in range(min(2, await done_text.count())):
                            el = done_text.nth(j)
                            if await el.is_visible():
                                print(f"  ✅ Re-burn done after {i+1}s")
                                break
                        break
                except:
                    pass
            await page.screenshot(path=str(SCREENSHOTS_DIR / "06_reburn_done.png"), full_page=True)

        # Save summary
        summary = {
            "job_id": job_id,
            "ws_connections": [{"url": c["url"], "frame_count": len(c.get("frames", [])), "first_frames": c.get("frames", [])[:3]} for c in ws_connections],
            "retry_buttons_found": list(retry_buttons.keys()),
            "reburn_clicked": reburn_clicked,
        }
        with open("/tmp/e2e_test/summary_v2.json", "w") as f:
            json.dump(summary, f, indent=2, default=str)

        print("\n" + "=" * 60)
        print("SUMMARY")
        print("=" * 60)
        print(json.dumps(summary, indent=2, default=str))

        if console_logs:
            print("\n" + "=" * 60)
            print("Console errors/warnings (last 20):")
            print("=" * 60)
            for log in [l for l in console_logs if 'error' in l.lower() or 'warn' in l.lower()][-20:]:
                print(f"  {log[:200]}")

        await context.close()
        await browser.close()

asyncio.run(main())
