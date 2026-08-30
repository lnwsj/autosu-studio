from playwright.sync_api import sync_playwright
import time, os, sys
sys.stdout.reconfigure(encoding='utf-8', errors='replace')

OUT = r"C:\Users\admin\Documents\codex\autosu-studio\screenshots"
URL = "http://100.120.135.44:35555"

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    context = browser.new_context(viewport={"width": 1440, "height": 900})
    page = context.new_page()

    # Login first
    r = context.request.post(URL + "/api/auth/login",
        data='{"email":"demo@example.com","password":"demo12345"}',
        headers={"Content-Type": "application/json"}, timeout=15000)
    token = r.json().get("access_token")
    context.set_extra_http_headers({"Authorization": f"Bearer {token}"})

    # Find the completed job
    rj = context.request.get(f"{URL}/api/jobs/7b7968d6-fe86-40ad-a0f6-6b78192db0dd")
    j = rj.json()
    print(f"Job: {j['id']} status={j['status']} progress={j['progress_pct']}")
    print(f"Outputs: {j.get('output_paths')}")

    # Get dashboard view
    page.goto(URL + "/", wait_until="networkidle", timeout=30000)
    time.sleep(2)

    # Click "My Jobs" tab
    try:
        btns = page.locator("button").all()
        for b in btns:
            txt = b.inner_text() if b.is_visible() else ""
            if "งานของฉัน" in txt:
                b.click()
                print("clicked My Jobs")
                break
        time.sleep(2)
        page.screenshot(path=f"{OUT}\\gpu_myjobs.png", full_page=True)
        print(f"saved gpu_myjobs.png")
    except Exception as e:
        print(f"err: {e}")

    browser.close()
print("done")
