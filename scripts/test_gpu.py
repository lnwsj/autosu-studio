from playwright.sync_api import sync_playwright
import sys, time, json, os, subprocess

sys.stdout.reconfigure(encoding='utf-8', errors='replace')

OUT_DIR = r"C:\Users\admin\Documents\codex\autosu-studio\screenshots"
os.makedirs(OUT_DIR, exist_ok=True)
URL = "http://100.120.135.44:35555"
MP4 = r"C:\Users\admin\AppData\Local\Temp\kilo\thai_test.mp4"

# upload thai_test.mp4 via API as demo user
results = {"ts_start": time.strftime("%Y-%m-%d %H:%M:%S")}

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    context = browser.new_context(viewport={"width": 1440, "height": 900})
    page = context.new_page()

    print("[1] goto UI")
    page.goto(URL + "/", wait_until="networkidle", timeout=30000)
    time.sleep(2)
    page.screenshot(path=f"{OUT_DIR}\\gpu_01_landing.png", full_page=True)

    print("[2] login")
    headers = {"Content-Type": "application/json"}
    r = context.request.post(URL + "/api/auth/login",
        data=json.dumps({"email": "demo@example.com", "password": "demo12345"}),
        headers=headers, timeout=15000)
    results["login_status"] = r.status
    token = r.json().get("access_token") if r.status == 200 else None
    print(f"    login -> {r.status}, token: {bool(token)}")
    if token:
        context.set_extra_http_headers({"Authorization": f"Bearer {token}"})

    print("[3] init + chunk + complete upload")
    size = os.path.getsize(MP4)
    print(f"    file size: {size}")
    ri = context.request.post(URL + "/api/uploads/init",
        data=json.dumps({"filename": "thai_test.mp4", "size": size}),
        headers=headers, timeout=15000)
    results["init_status"] = ri.status
    print(f"    init -> {ri.status}")
    if ri.status != 200:
        print("    init body:", ri.text()[:200])
        browser.close()
        sys.exit(1)
    upload_id = ri.json().get("upload_id")

    with open(MP4, "rb") as f:
        data = f.read()
    rc = context.request.post(f"{URL}/api/uploads/{upload_id}/chunk?index=0",
        data=data, headers={"Content-Type": "application/octet-stream"}, timeout=120000)
    results["chunk_status"] = rc.status
    print(f"    chunk -> {rc.status}")

    rcomp = context.request.post(f"{URL}/api/uploads/{upload_id}/complete",
        data=json.dumps({"filename": "thai_test.mp4",
                          "settings": {"subtitle_template_id": "yellow_pop",
                                        "model_name": "medium",
                                        "language": "th",
                                        "ai_spellfix_before_burn": False}}),
        headers=headers, timeout=30000)
    results["complete_status"] = rcomp.status
    print(f"    complete -> {rcomp.status}: {rcomp.text()[:300]}")

    if rcomp.status != 200:
        browser.close()
        sys.exit(1)

    job_id = rcomp.json().get("job_id")
    results["job_id"] = job_id

    print(f"[4] poll job {job_id}")
    final = None
    for i in range(120):  # poll up to 6 minutes
        time.sleep(3)
        rj = context.request.get(f"{URL}/api/jobs/{job_id}", timeout=10000)
        if rj.status == 200:
            j = rj.json()
            results[f"job_poll_{i}"] = j.get("status")
            msg = j.get("progress_msg", "")
            prog = j.get("progress_pct", 0)
            print(f"    poll {i:02d}: status={j.get('status')} prog={prog}% msg={msg[:80]}")
            if j.get("status") in ("done","completed","failed","error"):
                final = j
                break

    results["final_job"] = final
    results["ts_end"] = time.strftime("%Y-%m-%d %H:%M:%S")

    # Screenshot UI
    page.goto(URL + "/", wait_until="networkidle", timeout=20000)
    time.sleep(2)
    page.screenshot(path=f"{OUT_DIR}\\gpu_02_after.png", full_page=True)

    browser.close()

# write report
report_path = os.path.join(OUT_DIR, "gpu_test_report.json")
with open(report_path, "w", encoding="utf-8") as f:
    json.dump(results, f, indent=2, ensure_ascii=False)

print()
print("=== FINAL ===")
if final:
    print(f"  status: {final.get('status')}")
    print(f"  progress: {final.get('progress_pct')}%")
    print(f"  msg: {final.get('progress_msg','')[:150]}")
    print(f"  error: {final.get('error','')}")
    if final.get('output_paths'):
        print(f"  outputs: {final['output_paths']}")
print(f"  report: {report_path}")
