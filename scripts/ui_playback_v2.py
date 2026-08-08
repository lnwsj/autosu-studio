#!/usr/bin/env python3
"""Playwright UI playback test v2 - navigate to existing job and play Compare Before/After."""
import os
import sys
import time
from pathlib import Path

if sys.stdout.encoding and sys.stdout.encoding.lower().startswith('cp'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')

import requests
from playwright.sync_api import sync_playwright

BASE = 'http://192.168.1.42:55501'
TEST_VIDEO = r'C:\Users\sj88888888\Documents\Workshop\AutoCute_workshop\Lv3\a\VID_20260519_175048_lens22mm_right.mp4'
SHOT_DIR = Path(r'C:\Users\sj88888888\Documents\codex\autosu-studio\ui_test_screenshots')
SHOT_DIR.mkdir(exist_ok=True)


def shot(page, name):
    p = SHOT_DIR / f'{name}.png'
    page.screenshot(path=str(p), full_page=False)
    print(f'  📸 {p.name}')


def upload_and_burn():
    """Create a job via API (faster than UI), then open in UI."""
    print('STEP A: upload + burn via API (faster)')
    # guest
    r = requests.post(f'{BASE}/api/auth/guest', timeout=10)
    r.raise_for_status()
    auth = r.json()
    tok = auth['access_token']
    uid = auth['user']['id']
    print(f'  guest uid={uid}')

    # init
    filesize = os.path.getsize(TEST_VIDEO)
    r = requests.post(f'{BASE}/api/uploads/init',
        json={'filename': Path(TEST_VIDEO).name, 'size': filesize},
        headers={'Authorization': f'Bearer {tok}'}, timeout=10)
    r.raise_for_status()
    init = r.json()
    upload_id = init['upload_id']
    chunk_size = init.get('chunk_size', 5*1024*1024)

    # upload chunks
    with open(TEST_VIDEO, 'rb') as f:
        idx = 0
        while True:
            chunk = f.read(chunk_size)
            if not chunk:
                break
            r = requests.post(f'{BASE}/api/uploads/{upload_id}/chunk?index={idx}',
                data=chunk,
                headers={'Authorization': f'Bearer {tok}', 'Content-Type': 'application/octet-stream'},
                timeout=120)
            r.raise_for_status()
            idx += 1
    print(f'  uploaded {idx} chunks')

    # complete + create job
    r = requests.post(f'{BASE}/api/uploads/{upload_id}/complete',
        json={
            'filename': Path(TEST_VIDEO).name,
            'settings': {
                'language': 'th',
                'model_name': 'large',
                'subtitle_template_id': 'yellow_pop',
                'max_words_per_line': 4,
                'max_syllables_per_line': 6,
                'font_path': '/usr/share/fonts/truetype/tlwg/Garuda.ttf',
                'ai_spellfix_before_burn': False,
            }
        },
        headers={'Authorization': f'Bearer {tok}'}, timeout=15)
    r.raise_for_status()
    job = r.json()
    job_id = job['job_id']
    print(f'  job_id={job_id}')

    # poll
    start = time.time()
    while time.time() - start < 300:
        r = requests.get(f'{BASE}/api/jobs/{job_id}',
            headers={'Authorization': f'Bearer {tok}'}, timeout=10)
        r.raise_for_status()
        d = r.json()
        if d.get('status') in ('done', 'error', 'cancelled'):
            break
        time.sleep(3)
    print(f'  FINAL: {d.get("status")} ({time.time()-start:.1f}s)')
    return tok, job_id, d


def main():
    tok, job_id, job_data = upload_and_burn()
    if job_data.get('status') != 'done':
        print('❌ job failed')
        sys.exit(1)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, args=['--no-sandbox'])
        context = browser.new_context(
            viewport={'width': 1500, 'height': 1000},
            locale='th-TH',
        )
        # Inject the auth token into localStorage before loading
        context.add_init_script(f'''
            window.localStorage.setItem('autosu_auth_v1', JSON.stringify({{
                access_token: '{tok}',
                user: {{
                    id: 1, email: 'guest_test@anonymous.local', role: 'guest',
                    display_name: 'Test User'
                }}
            }}));
        ''')

        page = context.new_page()
        page.on('console', lambda m: print(f'  [console.{m.type}] {m.text[:120]}') if m.type == 'error' else None)
        page.on('pageerror', lambda e: print(f'  [pageerror] {e}'))

        print('\nSTEP 1: load app (with pre-injected guest token)')
        page.goto(BASE, wait_until='domcontentloaded', timeout=30000)
        page.wait_for_function('document.getElementById("app-loading")?.classList.contains("hidden")', timeout=15000)
        time.sleep(2)
        shot(page, 'v01-loaded')

        print('STEP 2: navigate to job detail')
        page.evaluate(f"location.hash = '#/jobs/{job_id}'")
        time.sleep(3)
        shot(page, 'v02-job-detail')

        # Inspect what's on the page
        info = page.evaluate('''
            () => {
                const videos = Array.from(document.querySelectorAll('video'));
                return {
                    videos: videos.map(v => ({
                        src: v.src.replace(location.origin, ''),
                        duration: v.duration,
                        paused: v.paused,
                        readyState: v.readyState,
                    })),
                    h1: document.querySelector('h1')?.textContent,
                    headings: Array.from(document.querySelectorAll('h2,h3')).map(h => h.textContent.trim()),
                    buttons: Array.from(document.querySelectorAll('button')).slice(0, 15).map(b => b.textContent.trim()).filter(t => t),
                };
            }
        ''')
        print(f'  h1: {info["h1"]}')
        print(f'  headings: {info["headings"][:5]}')
        print(f'  videos: {len(info["videos"])}')
        for i, v in enumerate(info['videos']):
            print(f'    v[{i}]: src={v["src"][:90]} dur={v["duration"]:.1f}s paused={v["paused"]}')
        print(f'  buttons: {info["buttons"][:8]}')

        print('STEP 3: wait for video to be ready then play')
        # wait for the After video to load
        try:
            page.wait_for_function('document.querySelectorAll("video")[1]?.readyState >= 2', timeout=30000)
            print('  videos ready')
        except Exception as e:
            print(f'  ⚠️ video ready timeout: {e}')

        # Play Both
        play_both = page.query_selector('button:has-text("Play Both"), button:has-text("เล่นทั้งคู่")')
        if play_both:
            play_both.click()
            print('  clicked Play Both')
        else:
            print('  Play Both not found, falling back to JS play')
            page.evaluate('document.querySelectorAll("video").forEach(v => v.play())')
        time.sleep(3)
        shot(page, 'v03-play-start')

        # Get current time + check playback is happening
        ct = page.evaluate('document.querySelectorAll("video")[1]?.currentTime || 0')
        paused = page.evaluate('document.querySelectorAll("video")[1]?.paused')
        print(f'  After video: t={ct:.2f}s paused={paused}')

        print('STEP 4: let video play, capture at known subtitle frames')
        # Wait until t=5s (frame "ตัวนี้เป็นไฟโซล่าเซลล์")
        page.evaluate('document.querySelectorAll("video").forEach(v => v.currentTime = 5)')
        time.sleep(2)
        shot(page, 'v04-t5s')

        # Seek to 12s ("ไฟสถานะมันเป็นไฟแยกกลางวัน")
        page.evaluate('document.querySelectorAll("video").forEach(v => v.currentTime = 12)')
        time.sleep(2)
        shot(page, 'v05-t12s')

        # Seek to 20s ("ใครสนใจครับตัวนี้")
        page.evaluate('document.querySelectorAll("video").forEach(v => v.currentTime = 20)')
        time.sleep(2)
        shot(page, 'v06-t20s')

        # Final state
        info2 = page.evaluate('''
            () => ({
                v0: document.querySelectorAll("video")[0] ? {
                    src: document.querySelectorAll("video")[0].src.replace(location.origin, ''),
                    t: document.querySelectorAll("video")[0].currentTime,
                    d: document.querySelectorAll("video")[0].duration,
                    paused: document.querySelectorAll("video")[0].paused,
                } : null,
                v1: document.querySelectorAll("video")[1] ? {
                    src: document.querySelectorAll("video")[1].src.replace(location.origin, ''),
                    t: document.querySelectorAll("video")[1].currentTime,
                    d: document.querySelectorAll("video")[1].duration,
                    paused: document.querySelectorAll("video")[1].paused,
                } : null,
            })
        ''')
        print(f'\n  final state:')
        print(f'    Before: {info2["v0"]}')
        print(f'    After:  {info2["v1"]}')

        browser.close()

    print(f'\n✅ screenshots:')
    for f in sorted(SHOT_DIR.glob('v*.png')):
        print(f'  {f.name}')


if __name__ == '__main__':
    main()