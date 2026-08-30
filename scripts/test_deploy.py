from playwright.sync_api import sync_playwright
import sys, time, json, os

sys.stdout.reconfigure(encoding='utf-8', errors='replace')

OUT_DIR = r"C:\Users\admin\Documents\codex\autosu-studio\screenshots"
os.makedirs(OUT_DIR, exist_ok=True)
URL = "http://100.120.135.44:35555"

results = {"url": URL}

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    context = browser.new_context(viewport={"width": 1440, "height": 900})
    page = context.new_page()

    console_msgs = []
    page.on("console", lambda m: console_msgs.append(f"[{m.type}] {m.text}"))
    page.on("pageerror", lambda e: console_msgs.append(f"[pageerror] {e}"))

    # 1) home page (landing)
    print("[1] goto /")
    resp = page.goto(URL + "/", wait_until="networkidle", timeout=30000)
    results["home_status"] = resp.status
    print("    status:", resp.status)
    time.sleep(1.5)
    page.screenshot(path=f"{OUT_DIR}\\01_landing.png", full_page=True)
    print("    saved 01_landing.png")

    title = page.title()
    results["title"] = title
    print("    title:", title)

    # Find all visible buttons text
    btns = page.locator("button:visible").all()
    btn_texts = []
    for b in btns[:30]:
        try:
            t = b.inner_text().strip()
            if t:
                btn_texts.append(t[:50])
        except: pass
    results["visible_buttons"] = btn_texts
    print(f"    visible buttons: {btn_texts}")

    # 2) Click "Sign In"
    print("[2] click Sign In")
    try:
        signin = page.get_by_role("button", name="Sign In").first
        signin.click(timeout=5000)
        time.sleep(1.5)
        page.screenshot(path=f"{OUT_DIR}\\02_login_modal.png", full_page=True)
        print("    saved 02_login_modal.png")
    except Exception as e:
        print("    err:", e)

    # 3) Find email + password fields visible
    print("[3] fill login form")
    try:
        email_input = page.locator('input[type="email"]:visible').first
        pw_input = page.locator('input[type="password"]:visible').first
        email_input.fill("demo@example.com")
        pw_input.fill("demo12345")
        time.sleep(0.5)
        page.screenshot(path=f"{OUT_DIR}\\03_login_filled.png", full_page=True)
        print("    saved 03_login_filled.png")

        # Find and click submit in modal
        submit_btn = page.locator('form button[type="submit"]:visible, button:has-text("Sign In"):visible, button:has-text("Login"):visible').first
        submit_btn.click()
        time.sleep(3)
        page.screenshot(path=f"{OUT_DIR}\\04_after_login_attempt.png", full_page=True)
        print("    saved 04_after_login_attempt.png")
    except Exception as e:
        print("    err:", e)
        page.screenshot(path=f"{OUT_DIR}\\03_login_filled_ERR.png", full_page=True)

    # 4) If login failed because user doesn't exist, register first
    print("[4] check current state")
    body_now = page.locator("body").inner_text()[:500]
    results["body_after_login"] = body_now
    print("    body[:300]:", body_now[:300].replace("\n", " | "))

    # Try registration via API
    print("[5] register user via API")
    reg_payload = {"email": "demo@example.com", "password": "demo12345", "display_name": "Demo"}
    try:
        r = context.request.post(URL + "/api/auth/register", data=json.dumps(reg_payload),
                                  headers={"Content-Type": "application/json"}, timeout=15000)
        results["register_status"] = r.status
        results["register_body"] = (r.text() or "")[:500]
        print(f"    POST /api/auth/register -> {r.status}: {r.text()[:200]}")
    except Exception as e:
        results["register_error"] = str(e)

    # 6) Login via API
    print("[6] login via API")
    try:
        r = context.request.post(URL + "/api/auth/login",
                                  data=json.dumps({"email": "demo@example.com", "password": "demo12345"}),
                                  headers={"Content-Type": "application/json"},
                                  timeout=15000)
        results["login_status"] = r.status
        results["login_body"] = (r.text() or "")[:500]
        print(f"    POST /api/auth/login -> {r.status}: {r.text()[:200]}")
        token = None
        if r.status == 200:
            try:
                j = r.json()
                token = j.get("access_token") or j.get("token") or j.get("access")
                results["token_present"] = bool(token)
            except: pass
    except Exception as e:
        results["login_error"] = str(e)
        token = None

    # 7) UI login with the credentials
    print("[7] UI login as demo")
    page.goto(URL + "/", wait_until="networkidle", timeout=30000)
    time.sleep(1.0)
    try:
        signin = page.get_by_role("button", name="Sign In").first
        signin.click(timeout=5000)
        time.sleep(1.0)
        page.locator('input[type="email"]:visible').first.fill("demo@example.com")
        page.locator('input[type="password"]:visible').first.fill("demo12345")
        time.sleep(0.3)
        page.screenshot(path=f"{OUT_DIR}\\05_signin_filled.png", full_page=True)
        page.locator('button:has-text("Sign In"):visible').last.click()
        time.sleep(3)
        page.screenshot(path=f"{OUT_DIR}\\06_signed_in.png", full_page=True)
        print("    saved signed-in screenshots")
    except Exception as e:
        print("    ui login err:", e)
        page.screenshot(path=f"{OUT_DIR}\\06_signed_in_ERR.png", full_page=True)

    # 8) Navigate to upload section
    print("[8] find upload page")
    try:
        # look for "New" or "Upload" or sidebar
        for label in ["Upload", "New Job", "New", "Transcribe"]:
            try:
                btn = page.get_by_role("button", name=label).first
                if btn.count():
                    btn.click()
                    time.sleep(1.5)
                    break
            except: pass
        page.screenshot(path=f"{OUT_DIR}\\07_upload_page.png", full_page=True)
        print("    saved 07_upload_page.png")
    except Exception as e:
        print("    err:", e)

    # 9) Create test mp4
    print("[9] generate test mp4")
    local_mp4 = r"C:\Users\admin\AppData\Local\Temp\kilo\test_input.mp4"
    if not os.path.exists(local_mp4):
        ret = os.system(f'ffmpeg -y -f lavfi -i testsrc=duration=3:size=320x240:rate=25 -f lavfi -i sine=frequency=440:duration=3 -c:v libx264 -pix_fmt yuv420p -c:a aac -shortest "{local_mp4}" 2>nul')
    print(f"    mp4 size: {os.path.getsize(local_mp4) if os.path.exists(local_mp4) else 'MISSING'}")

    # 10) Upload via UI
    print("[10] upload file via UI")
    try:
        file_input = page.locator('input[type="file"]').first
        if file_input.count():
            file_input.set_input_files(local_mp4)
            time.sleep(2)
            page.screenshot(path=f"{OUT_DIR}\\08_upload_attached.png", full_page=True)
            print("    saved 08_upload_attached.png")
    except Exception as e:
        print("    err:", e)

    # 11) final dashboard screenshot
    print("[11] dashboard")
    try:
        for label in ["Dashboard", "Home", "Jobs"]:
            try:
                page.get_by_role("button", name=label).first.click(timeout=2000)
                time.sleep(1)
                break
            except: pass
        page.screenshot(path=f"{OUT_DIR}\\09_dashboard.png", full_page=True)
        print("    saved 09_dashboard.png")
    except Exception as e:
        print("    err:", e)

    # 12) settings
    print("[12] settings")
    try:
        for label in ["Settings", "Developer", "API Keys"]:
            try:
                page.get_by_role("button", name=label).first.click(timeout=2000)
                time.sleep(1)
                page.screenshot(path=f"{OUT_DIR}\\10_settings.png", full_page=True)
                print(f"    saved 10_settings ({label})")
                break
            except: pass
    except Exception as e:
        print("    err:", e)

    # 13) info dump
    page.goto(URL + "/", wait_until="networkidle", timeout=20000)
    time.sleep(1.5)
    page.screenshot(path=f"{OUT_DIR}\\11_final.png", full_page=True)

    browser.close()

report_path = os.path.join(OUT_DIR, "test_report.json")
with open(report_path, "w", encoding="utf-8") as f:
    json.dump(results, f, indent=2, ensure_ascii=False)

print()
print("=== CONSOLE / ERRORS ===")
print(f"  total: {len(console_msgs)}")
for m in console_msgs[:10]:
    print(" ", m)

print()
print("=== RESULTS SUMMARY ===")
for k, v in results.items():
    if isinstance(v, str) and len(v) > 100:
        v = v[:100] + "..."
    print(f"  {k}: {v}")
print()
print("DONE ->", report_path)
