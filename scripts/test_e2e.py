from playwright.sync_api import sync_playwright
import sys, time, json, os, glob

sys.stdout.reconfigure(encoding='utf-8', errors='replace')

OUT_DIR = r"C:\Users\admin\Documents\codex\autosu-studio\screenshots"
os.makedirs(OUT_DIR, exist_ok=True)
URL = "http://100.120.135.44:35555"

# Clean previous failed screenshots
for f in glob.glob(os.path.join(OUT_DIR, "*.png")):
    if "_ERR" in os.path.basename(f) or f.endswith(("01_home.png","03_login_filled.png","04_final.png","11_final.png")):
        try: os.remove(f)
        except: pass

results = {"url": URL, "ts_start": time.strftime("%Y-%m-%d %H:%M:%S")}

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    context = browser.new_context(viewport={"width": 1440, "height": 900})
    page = context.new_page()

    console_msgs = []
    page.on("console", lambda m: console_msgs.append(f"[{m.type}] {m.text}"))
    page.on("pageerror", lambda e: console_msgs.append(f"[pageerror] {e}"))

    # 1) Landing
    print("[1] landing")
    resp = page.goto(URL + "/", wait_until="networkidle", timeout=30000)
    results["home_status"] = resp.status
    time.sleep(2.0)
    page.screenshot(path=f"{OUT_DIR}\\01_landing.png", full_page=True)
    print("    saved 01_landing.png")

    # 2) Register + login API to get a real token
    print("[2] register & login as demo@example.com")
    headers = {"Content-Type": "application/json"}
    r = context.request.post(URL + "/api/auth/register",
        data=json.dumps({"email": "demo@example.com", "password": "demo12345", "display_name": "Demo User"}),
        headers=headers, timeout=15000)
    results["register_status"] = r.status
    if r.status == 200:
        token = r.json().get("access_token")
    else:
        # user may exist; try login
        r = context.request.post(URL + "/api/auth/login",
            data=json.dumps({"email": "demo@example.com", "password": "demo12345"}),
            headers=headers, timeout=15000)
        results["login_status"] = r.status
        token = r.json().get("access_token") if r.status == 200 else None
    results["token_present"] = bool(token)
    print(f"    token? {bool(token)}")

    # Set the bearer token in browser via cookie/localStorage if applicable
    # Easier: use API context to do real work
    if token:
        context.set_extra_http_headers({"Authorization": f"Bearer {token}"})

        # 3) Upload a test mp4 via API (skip UI bug with radio null)
        print("[3] create test mp4")
        mp4 = r"C:\Users\admin\AppData\Local\Temp\kilo\test_input.mp4"
        if not os.path.exists(mp4):
            os.system(f'ffmpeg -y -f lavfi -i testsrc=duration=3:size=640x360:rate=25 -f lavfi -i sine=frequency=440:duration=3 -c:v libx264 -pix_fmt yuv420p -c:a aac -shortest "{mp4}" 2>nul')
        size = os.path.getsize(mp4)
        print(f"    mp4 size: {size}")

        # init
        ri = context.request.post(URL + "/api/uploads/init",
            data=json.dumps({"filename": "test_input.mp4", "size": size}),
            headers=headers, timeout=15000)
        results["init_status"] = ri.status
        print(f"    init -> {ri.status}: {ri.text()[:200]}")
        if ri.status == 200:
            upload_id = ri.json().get("upload_id")
            results["upload_id"] = upload_id
            with open(mp4, "rb") as f:
                data = f.read()
            rc = context.request.post(f"{URL}/api/uploads/{upload_id}/chunk?index=0",
                data=data, headers={"Content-Type": "application/octet-stream"}, timeout=120000)
            results["chunk_status"] = rc.status
            print(f"    chunk -> {rc.status}")
            rcomp = context.request.post(f"{URL}/api/uploads/{upload_id}/complete",
                data=json.dumps({"filename": "test_input.mp4",
                                  "settings": {"subtitle_template_id": "yellow_pop",
                                                "model_name": "tiny",
                                                "language": "en",
                                                "ai_spellfix_before_burn": False}}),
                headers=headers, timeout=30000)
            results["complete_status"] = rcomp.status
            results["complete_body"] = rcomp.text()[:500]
            print(f"    complete -> {rcomp.status}: {rcomp.text()[:200]}")
            if rcomp.status == 200:
                job_id = rcomp.json().get("job_id")
                results["job_id"] = job_id
                # poll job
                print(f"[4] polling job {job_id}")
                for i in range(20):
                    time.sleep(3)
                    rj = context.request.get(f"{URL}/api/jobs/{job_id}", timeout=10000)
                    if rj.status == 200:
                        j = rj.json()
                        results[f"job_poll_{i}"] = j.get("status")
                        print(f"    poll {i}: {j.get('status')} (progress={j.get('progress',0)})")
                        if j.get("status") in ("done","completed","failed","error"):
                            results["final_status"] = j.get("status")
                            results["final_job"] = j
                            break

    # 5) Re-open page as authenticated user via UI (token in localStorage?)
    # Easier: navigate with bearer in URL params is not supported. Use API context.
    # Take screenshots of static UI states

    print("[5] navigate UI tabs")
    # Clear extra headers for UI (so we see guest-mode UI is OK)
    context.clear_cookies()
    page.goto(URL + "/", wait_until="networkidle", timeout=30000)
    time.sleep(2)

    # Dashboard tab
    try:
        page.get_by_role("button", name="แดชบอร์ด").first.click(timeout=5000)
        time.sleep(1.5)
        page.screenshot(path=f"{OUT_DIR}\\02_dashboard.png", full_page=True)
        print("    saved 02_dashboard.png")
    except Exception as e:
        print(f"    dashboard err: {e}")

    # New Job
    try:
        page.get_by_role("button", name="งานใหม่").first.click(timeout=5000)
        time.sleep(1.5)
        page.screenshot(path=f"{OUT_DIR}\\03_newjob.png", full_page=True)
        print("    saved 03_newjob.png")
    except Exception as e:
        print(f"    newjob err: {e}")

    # My Jobs
    try:
        page.get_by_role("button", name="งานของฉัน").first.click(timeout=5000)
        time.sleep(1.5)
        page.screenshot(path=f"{OUT_DIR}\\04_myjobs.png", full_page=True)
        print("    saved 04_myjobs.png")
    except Exception as e:
        print(f"    myjobs err: {e}")

    # Customize video
    try:
        page.get_by_role("button", name="ปรับแต่งวิดีโอ").first.click(timeout=5000)
        time.sleep(1.5)
        page.screenshot(path=f"{OUT_DIR}\\05_customize.png", full_page=True)
        print("    saved 05_customize.png")
    except Exception as e:
        print(f"    customize err: {e}")

    # Settings
    try:
        page.get_by_role("button", name="ตั้งค่า").first.click(timeout=5000)
        time.sleep(1.5)
        page.screenshot(path=f"{OUT_DIR}\\06_settings.png", full_page=True)
        print("    saved 06_settings.png")
    except Exception as e:
        print(f"    settings err: {e}")

    # Developer
    try:
        page.get_by_role("button", name="นักพัฒนา").first.click(timeout=5000)
        time.sleep(1.5)
        page.screenshot(path=f"{OUT_DIR}\\07_developer.png", full_page=True)
        print("    saved 07_developer.png")
    except Exception as e:
        print(f"    developer err: {e}")

    # Gallery
    try:
        page.get_by_role("button", name="แกลเลอรี").first.click(timeout=5000)
        time.sleep(1.5)
        page.screenshot(path=f"{OUT_DIR}\\08_gallery.png", full_page=True)
        print("    saved 08_gallery.png")
    except Exception as e:
        print(f"    gallery err: {e}")

    # Final
    page.goto(URL + "/", wait_until="networkidle", timeout=20000)
    time.sleep(2)
    page.screenshot(path=f"{OUT_DIR}\\09_final.png", full_page=True)
    print("    saved 09_final.png")

    browser.close()

results["ts_end"] = time.strftime("%Y-%m-%d %H:%M:%S")
results["console_errors"] = console_msgs[:20]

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
for k in sorted(results.keys()):
    if k.startswith("job_poll"): continue
    v = results[k]
    if isinstance(v, str) and len(v) > 100:
        v = v[:100] + "..."
    print(f"  {k}: {v}")
print()
print("DONE ->", report_path)
