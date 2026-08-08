#!/usr/bin/env python3
"""Playwright UI playback test — verify Compare Before/After shows Thai subtitles."""
import os
import sys
import time
from pathlib import Path

if sys.stdout.encoding and sys.stdout.encoding.lower().startswith('cp'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')

from playwright.sync_api import sync_playwright, TimeoutError as PWTimeout

BASE = 'http://192.168.1.42:55501'
TEST_VIDEO = r'C:\Users\sj88888888\Documents\Workshop\AutoCute_workshop\Lv3\a\VID_20260519_175048_lens22mm_right.mp4'
SHOT_DIR = Path(r'C:\Users\sj88888888\Documents\codex\autosu-studio\ui_test_screenshots')
SHOT_DIR.mkdir(exist_ok=True)


def shot(page, name):
    p = SHOT_DIR / f'{name}.png'
    page.screenshot(path=str(p), full_page=False)
    print(f'  📸 {p.name}')


def main():
    if not Path(TEST_VIDEO).exists():
        print(f'❌ no test video')
        sys.exit(1)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, args=['--no-sandbox'])
        context = browser.new_context(
            viewport={'width': 1500, 'height': 1000},
            locale='th-TH',
        )
        page = context.new_page()
        page.on('console', lambda m: print(f'  [console.{m.type}] {m.text[:120]}') if m.type in ('error',) else None)
        page.on('pageerror', lambda e: print(f'  [pageerror] {e}'))

        print('STEP 1: load + login (auto-guest)')
        page.goto(BASE, wait_until='domcontentloaded', timeout=30000)
        page.wait_for_function('document.getElementById("app-loading")?.classList.contains("hidden")', timeout=15000)
        time.sleep(2)

        print('STEP 2: navigate to #/new')
        page.evaluate('location.hash = "#/new"')
        page.wait_for_function('!!document.getElementById("file-input")', timeout=10000)
        time.sleep(1)
        shot(page, 'p01-new-view')

        print('STEP 3: upload file')
        page.query_selector('#file-input').set_input_files(TEST_VIDEO)
        # wait for upload complete
        try:
            page.wait_for_function(
                'document.querySelector(".upload-queue-card, .upload-queue-row") && !document.querySelector(".upload-queue-card.uploading, .upload-queue-row.uploading")',
                timeout=180000,
            )
            print('  uploaded')
        except PWTimeout:
            print('  ⚠️ upload timeout')
        time.sleep(2)
        shot(page, 'p02-uploaded')

        print('STEP 4: click "Next: AI Analysis →"')
        next_btn = page.query_selector('button:has-text("AI Analysis")')
        if next_btn:
            next_btn.click()
            time.sleep(2)
        else:
            # try any "Next" button
            for sel in ['button:has-text("Next")', '.btn-next', '[data-step="next"]']:
                b = page.query_selector(sel)
                if b and b.is_visible():
                    b.click()
                    time.sleep(2)
                    break
        shot(page, 'p03-after-next')

        # walk through the wizard — click Next at each step
        print('STEP 5: walk through wizard steps')
        for step in range(1, 8):
            time.sleep(2)
            shot(page, f'p04-step{step}')
            # try to click next button
            clicked = False
            for sel in ['button:has-text("Next")', 'button:has-text("ถัดไป")', '.btn-next']:
                b = page.query_selector(sel)
                if b and b.is_visible() and b.is_enabled():
                    print(f'  step {step} -> next')
                    b.click()
                    clicked = True
                    break
            if not clicked:
                print(f'  step {step}: no next button')
                break

        print('STEP 6: wait for job done')
        try:
            page.wait_for_function(
                'document.querySelector(".status-done, .job-status-done") || document.body.innerText.includes("Job complete") || document.body.innerText.includes("เสร็จ") || document.querySelector("video")?.src?.includes("/api/jobs/")',
                timeout=300000,
            )
            print('  job appears done')
        except PWTimeout:
            print('  ⚠️ job timeout')
        time.sleep(3)
        shot(page, 'p05-job-done')

        # inspect page state
        info = page.evaluate('''
            () => {
                const videos = Array.from(document.querySelectorAll('video'));
                return {
                    video_count: videos.length,
                    video_srcs: videos.map(v => v.src.replace(BASE, '')),
                    video_durations: videos.map(v => v.duration),
                    video_currents: videos.map(v => v.currentTime),
                    video_paused: videos.map(v => v.paused),
                    headings: Array.from(document.querySelectorAll('h1,h2,h3')).map(h => h.textContent.trim()).slice(0, 10),
                };
            }
        ''')
        print(f'  video count: {info["video_count"]}')
        for i, src in enumerate(info['video_srcs']):
            print(f'    video[{i}] src={src[:80]} dur={info["video_durations"][i]:.1f}s t={info["video_currents"][i]:.1f}s paused={info["video_paused"][i]}')
        print(f'  headings: {info["headings"][:5]}')

        print('STEP 7: click Play Both')
        play_both = page.query_selector('button:has-text("Play Both"), button:has-text("เล่นทั้งคู่")')
        if play_both:
            play_both.click()
            print('  Play Both clicked')
            time.sleep(2)
        else:
            print('  Play Both button not found, trying per-video play')
            # play each video
            page.evaluate('document.querySelectorAll("video").forEach(v => v.play())')
            time.sleep(2)
        shot(page, 'p06-playing-start')

        # wait for video to play ~7 seconds in (when Thai subtitles should appear)
        print('STEP 8: let video play 8s')
        time.sleep(8)
        shot(page, 'p07-playing-8s')

        # get current time
        ct = page.evaluate('document.querySelectorAll("video")[1]?.currentTime || 0')  # index 1 = "After" video
        print(f'  After video currentTime: {ct:.1f}s')
        shot(page, 'p08-after-frame')

        # try to seek to specific time
        print('STEP 9: seek both to 12s (Thai subtitle frame)')
        page.evaluate('''
            document.querySelectorAll("video").forEach((v, i) => {
                v.currentTime = 12;
                if (v.paused) v.play();
            });
        ''')
        time.sleep(4)
        shot(page, 'p09-seek-12s')

        # try 20s
        print('STEP 10: seek to 20s')
        page.evaluate('''
            document.querySelectorAll("video").forEach((v, i) => {
                v.currentTime = 20;
                if (v.paused) v.play();
            });
        ''')
        time.sleep(4)
        shot(page, 'p10-seek-20s')

        browser.close()

    print(f'\n✅ screenshots:')
    for f in sorted(SHOT_DIR.glob('p*.png')):
        print(f'  {f.name}')


if __name__ == '__main__':
    main()