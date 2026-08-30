from playwright.sync_api import sync_playwright
import sys, time, json, os, subprocess
sys.stdout.reconfigure(encoding='utf-8', errors='replace')

OUT = r"C:\Users\admin\Documents\codex\autosu-studio\screenshots"
URL = "http://100.120.135.44:35555"

# Use the existing thai_test.mp4 with real Thai audio
MP4 = r"C:\Users\admin\AppData\Local\Temp\kilo\thai_test.mp4"
if not os.path.exists(MP4):
    # Build a fresh one with longer Thai audio + real video
    subprocess.run(['ffmpeg', '-y', '-i', r'C:\Users\admin\Documents\codex\autosu-studio\samples\test_video.mp4',
                    '-i', r'C:\Users\admin\Documents\codex\autosu-studio\samples\thai_sample.mp3',
                    '-map', '0:v', '-map', '1:a', '-c:v', 'copy', '-c:a', 'aac', '-shortest', MP4],
                   capture_output=True)
    print(f"Created {MP4}: {os.path.getsize(MP4)} bytes")

results = {"url": URL, "mp4_size": os.path.getsize(MP4)}

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    context = browser.new_context(viewport={"width": 1440, "height": 900})
    page = context.new_page()

    # Login
    r = context.request.post(URL + "/api/auth/login",
        data=json.dumps({"email": "demo@example.com", "password": "demo12345"}),
        headers={"Content-Type": "application/json"}, timeout=15000)
    token = r.json().get("access_token")
    context.set_extra_http_headers({"Authorization": f"Bearer {token}"})
    print(f"[1] login: {r.status}, token: {bool(token)}")

    # Init upload
    size = os.path.getsize(MP4)
    r = context.request.post(URL + "/api/uploads/init",
        data=json.dumps({"filename": "thai_test.mp4", "size": size}),
        headers={"Content-Type": "application/json"}, timeout=15000)
    print(f"[2] init: {r.status}")
    upload_id = r.json()["upload_id"]

    # Upload chunk
    with open(MP4, "rb") as f:
        data = f.read()
    r = context.request.post(f"{URL}/api/uploads/{upload_id}/chunk?index=0",
        data=data, headers={"Content-Type": "application/octet-stream"}, timeout=120000)
    print(f"[3] chunk: {r.status}")

    # Complete - use medium model for better Thai accuracy
    r = context.request.post(f"{URL}/api/uploads/{upload_id}/complete",
        data=json.dumps({"filename": "thai_test.mp4",
                          "settings": {"subtitle_template_id": "yellow_pop",
                                        "model_name": "medium",
                                        "language": "th",
                                        "ai_spellfix_before_burn": False}}),
        headers={"Content-Type": "application/json"}, timeout=30000)
    job = r.json()
    job_id = job["job_id"]
    print(f"[4] complete: {r.status}, job_id: {job_id}")

    # Poll
    print(f"[5] polling job...")
    final = None
    for i in range(120):
        time.sleep(3)
        r = context.request.get(f"{URL}/api/jobs/{job_id}", timeout=10000)
        if r.status == 200:
            j = r.json()
            print(f"    poll {i:02d}: status={j.get('status')} prog={j.get('progress_pct')}% msg={j.get('progress_msg','')[:80]}")
            if j.get("status") in ("done","completed","failed","error"):
                final = j
                break

    results["final_status"] = final.get("status") if final else "timeout"
    results["error"] = final.get("error", "") if final else ""
    results["outputs"] = final.get("output_paths", []) if final else []
    results["cue_count"] = 0

    # Read SRT for verification
    if final and final.get("output_paths"):
        srt_path = next((p for p in final["output_paths"] if p.endswith(".srt")), None)
        if srt_path:
            # Download via API
            r = context.request.get(f"{URL}/api/gallery/jobs/{job_id}/download/{os.path.basename(srt_path)}", timeout=30000)
            if r.status == 200:
                local_srt = os.path.join(OUT, "final_test.srt")
                with open(local_srt, "wb") as f:
                    f.write(r.body())
                with open(local_srt, "r", encoding="utf-8") as f:
                    srt_content = f.read()
                results["srt"] = srt_content[:3000]
                # Count cues
                results["cue_count"] = srt_content.count("-->")
                print(f"[6] SRT downloaded: {local_srt}, {results['cue_count']} cues")
                print(f"    First 800 chars:\n{srt_content[:800]}")

            # Download MP4
            mp4_name = os.path.basename(next((p for p in final["output_paths"] if p.endswith(".mp4")), ""))
            if mp4_name:
                r = context.request.get(f"{URL}/api/gallery/jobs/{job_id}/download/{mp4_name}", timeout=60000)
                if r.status == 200:
                    local_mp4 = os.path.join(OUT, "final_test.mp4")
                    with open(local_mp4, "wb") as f:
                        f.write(r.body())
                    print(f"[7] MP4 downloaded: {local_mp4}, size={os.path.getsize(local_mp4)}")

    # Take screenshot
    page.goto(URL + "/", wait_until="networkidle", timeout=20000)
    time.sleep(2)
    page.screenshot(path=os.path.join(OUT, "final_landing.png"), full_page=True)

    browser.close()

# Save report
with open(os.path.join(OUT, "test_final.json"), "w", encoding="utf-8") as f:
    json.dump(results, f, indent=2, ensure_ascii=False)

print("\n=== FINAL ===")
print(f"  status: {results.get('final_status')}")
print(f"  cues:   {results.get('cue_count')}")
print(f"  outputs: {len(results.get('outputs', []))}")
print(f"  error:  {results.get('error', '')[:150]}")
