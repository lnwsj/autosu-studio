#!/usr/bin/env python3
"""Playwright UI E2E test for AutoSu Studio on sj88ai."""
import os
import sys
import time
import shutil
from pathlib import Path

# UTF-8 output (Windows cp1252 safety)
if sys.stdout.encoding and sys.stdout.encoding.lower().startswith('cp'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')

from playwright.sync_api import sync_playwright, TimeoutError as PWTimeout

BASE = 'http://192.168.1.42:55501'
TEST_VIDEO = r'C:\Users\sj88888888\Documents\Workshop\AutoCute_workshop\Lv3\a\VID_20260519_175048_lens22mm_right.mp4'
SCREENSHOT_DIR = Path(r'C:\Users\sj88888888\Documents\codex\autosu-studio\ui_test_screenshots')
SCREENSHOT_DIR.mkdir(exist_ok=True)


def screenshot(page, name):
    p = SCREENSHOT_DIR / f'{name}.png'
    page.screenshot(path=str(p), full_page=False)
    print(f'  📸 {p.name}')


def main():
    if not Path(TEST_VIDEO).exists():
        print(f'❌ test video not found: {TEST_VIDEO}')
        sys.exit(1)

    file_size = os.path.getsize(TEST_VIDEO)
    print(f'  test video: {TEST_VIDEO} ({file_size:,} bytes)')

    with sync_playwright() as p:
        # Chromium headless=False would be nicer but headless is fine for screenshots
        browser = p.chromium.launch(headless=True, args=['--no-sandbox'])
        context = browser.new_context(
            viewport={'width': 1400, 'height': 900},
            locale='th-TH',
            accept_downloads=True,
        )
        page = context.new_page()

        page.on('console', lambda msg: print(f'  [console.{msg.type}] {msg.text[:120]}') if msg.type in ('error', 'warning') else None)
        page.on('pageerror', lambda err: print(f'  [pageerror] {err}'))

        print('\n=== STEP 1: load page ===')
        page.goto(BASE, wait_until='domcontentloaded', timeout=30000)
        # wait for either auth screen OR main app to appear
        page.wait_for_function('document.getElementById("app-loading")?.classList.contains("hidden") || true', timeout=15000)
        time.sleep(2)
        screenshot(page, '01-loaded')

        # The app usually auto-creates guest via the boot flow — let's check
        is_logged_in = page.evaluate('!!document.querySelector("#auth-screen")?.classList.contains("hidden")')
        print(f'  logged in: {is_logged_in}')

        if not is_logged_in:
            print('\n=== STEP 1b: click #auth-guest ===')
            guest_btn = page.query_selector('#auth-guest')
            if guest_btn:
                guest_btn.click()
                page.wait_for_function('document.getElementById("auth-screen")?.classList.contains("hidden")', timeout=10000)
                print('  guest logged in')
            else:
                print('  ⚠️ #auth-guest not found — try alternate auth path')
            time.sleep(2)
            screenshot(page, '02-after-auth')

        print('\n=== STEP 2: navigate to #/new ===')
        page.evaluate('location.hash = "#/new"')
        page.wait_for_function('!!document.getElementById("file-input") || !!document.getElementById("dropzone")', timeout=10000)
        time.sleep(2)
        screenshot(page, '03-new-view')

        print('\n=== STEP 3: select file ===')
        # Set the file on the hidden file input
        file_input = page.query_selector('#file-input')
        if not file_input:
            print('  ❌ #file-input not found')
            screenshot(page, 'error-no-file-input')
            sys.exit(1)
        file_input.set_input_files(TEST_VIDEO)
        print(f'  set file: {Path(TEST_VIDEO).name}')
        time.sleep(2)
        screenshot(page, '04-file-selected')

        # Wait for upload to start — look for upload-queue progress
        print('\n=== STEP 4: wait for upload ===')
        try:
            page.wait_for_function(
                'document.querySelector(".upload-queue-card, .upload-queue-row") && !document.querySelector(".upload-queue-card.uploading, .upload-queue-row.uploading")',
                timeout=180000,
            )
            print('  upload complete')
        except PWTimeout:
            print('  ⚠️ upload timeout — checking status')
        screenshot(page, '05-after-upload')

        # Try to find + click "start job" / "submit" / similar
        print('\n=== STEP 5: click submit/start ===')
        # look for buttons that say "เริ่ม" / "Start" / "Submit" / "Burn"
        clicked = False
        for sel in [
            'button:has-text("เริ่ม")',
            'button:has-text("Start")',
            'button:has-text("Submit")',
            'button:has-text("Burn")',
            'button:has-text("Run")',
            'button:has-text("สร้าง")',
            'button:has-text("Create")',
            'button:has-text("Process")',
            'button.btn-primary',
            'button.btn-submit',
            '#btn-start',
            '.btn-burn',
            '[data-action="start"]',
            '[data-action="submit"]',
        ]:
            btn = page.query_selector(sel)
            if btn and btn.is_visible() and btn.is_enabled():
                btn.click()
                print(f'  clicked: {sel}')
                clicked = True
                break

        if not clicked:
            print('  ⚠️ no submit button found — taking screenshot for inspection')
        time.sleep(3)
        screenshot(page, '06-after-submit')

        # Wait for job to complete
        print('\n=== STEP 6: wait for job to finish (poll DOM cues) ===')
        try:
            page.wait_for_function(
                'document.body.innerText.includes("done") || document.body.innerText.includes("เสร็จ") || document.querySelector(".job-status-done, .status-done") || (document.querySelectorAll(".cue, .subtitle-cue, [data-cue]").length > 0 && document.querySelector(".running, .status-running") === null)',
                timeout=300000,
            )
            print('  job appears done')
        except PWTimeout:
            print('  ⚠️ timeout waiting for job')
        time.sleep(2)
        screenshot(page, '07-job-done')

        # Inspect what's on the page
        print('\n=== STEP 7: inspect page content ===')
        info = page.evaluate('''
            () => ({
                title: document.title,
                h1: document.querySelector('h1')?.textContent,
                h2s: Array.from(document.querySelectorAll('h2')).map(h => h.textContent.trim()),
                cues_count: document.querySelectorAll('.cue, .subtitle-cue, [data-cue]').length,
                cues_sample: Array.from(document.querySelectorAll('.cue, .subtitle-cue, [data-cue]')).slice(0, 5).map(c => c.textContent.trim()),
                video_src: document.querySelector('video')?.currentSrc || document.querySelector('video')?.src,
                job_status: document.querySelector('.job-status, .status-badge')?.textContent,
                buttons: Array.from(document.querySelectorAll('button')).slice(0, 10).map(b => b.textContent.trim()).filter(t => t),
            })
        ''')
        print(f'  title: {info["title"]}')
        print(f'  h1: {info["h1"]}')
        print(f'  h2s: {info["h2s"][:5]}')
        print(f'  cues count: {info["cues_count"]}')
        for i, c in enumerate(info['cues_sample'][:5]):
            print(f'    cue {i+1}: {c!r}')
        print(f'  video src: {info["video_src"]}')
        print(f'  job status: {info["job_status"]}')
        print(f'  buttons: {info["buttons"][:8]}')

        # Look for download link
        print('\n=== STEP 8: find download link ===')
        download_info = page.evaluate('''
            () => {
                const links = Array.from(document.querySelectorAll('a[download], a[href*="download"]'));
                return links.map(l => ({text: l.textContent.trim(), href: l.href}));
            }
        ''')
        print(f'  download links: {download_info}')

        # Final screenshot
        screenshot(page, '08-final')

        # Extract any preview video frames
        print('\n=== STEP 9: try to grab preview video frame ===')
        try:
            video = page.query_selector('video')
            if video:
                src = video.get_attribute('src')
                print(f'  video src: {src}')
                # try to play
                page.evaluate('document.querySelector("video")?.play()')
                time.sleep(2)
                screenshot(page, '09-video-playing')
        except Exception as e:
            print(f'  no video element: {e}')

        browser.close()

    print(f'\n✅ screenshots saved to {SCREENSHOT_DIR}')
    for f in sorted(SCREENSHOT_DIR.iterdir()):
        print(f'  - {f.name}')


if __name__ == '__main__':
    main()