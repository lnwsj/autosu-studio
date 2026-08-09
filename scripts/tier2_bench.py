#!/usr/bin/env python3
"""Tier 2 benchmark - deploy + measure speedup vs Tier 1 (25.4s) and baseline (48s)."""
import os
import sys
import time
import base64
import paramiko
import requests

if sys.stdout.encoding and sys.stdout.encoding.lower().startswith('cp'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')

KEY = os.path.expanduser('~/.ssh/id_ed25519_autosu')
HOST = '192.168.1.42'
BASE = 'http://192.168.1.42:55501'


def ssh(cmd, t=60, label=''):
    for attempt in range(3):
        try:
            k = paramiko.Ed25519Key.from_private_key_file(KEY)
            c = paramiko.SSHClient()
            c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
            c.connect(HOST, username='sj88', pkey=k, timeout=15, look_for_keys=False, allow_agent=False)
            i, o, e = c.exec_command(cmd, timeout=t)
            return o.read().decode('utf-8', 'replace'), c
        except Exception as ex:
            print(f'  [{label}] attempt {attempt+1}: {ex}')
            time.sleep(3)
    return None, None


def upload_engine():
    with open(r'C:\Users\sj88888888\Documents\codex\autosu-studio\app\core\autosu_engine.py', 'rb') as f:
        b64 = base64.b64encode(f.read()).decode()
    out, _ = ssh(
        f'echo "{b64}" | base64 -d > /opt/autosu-studio/app/core/autosu_engine.py.tmp && '
        f'mv /opt/autosu-studio/app/core/autosu_engine.py.tmp /opt/autosu-studio/app/core/autosu_engine.py && '
        f'cp /opt/autosu-studio/app/core/autosu_engine.py /opt/autosu-studio-dev/app/core/autosu_engine.py && '
        f'chmod 644 /opt/autosu-studio/app/core/autosu_engine.py /opt/autosu-studio-dev/app/core/autosu_engine.py && '
        f'echo OK', t=30, label='upload engine')
    print('  uploaded engine')

    out, c = ssh(
        'find /opt/autosu-studio /opt/autosu-studio-dev -name "__pycache__" -type d -exec rm -rf {} + 2>/dev/null; '
        'sudo systemctl restart autosu-studio.service autosu-studio-dev.service; sleep 10; '
        'sudo systemctl is-active autosu-studio.service autosu-studio-dev.service', t=30, label='restart')
    print('  ' + out.strip())
    c.close()


def upload_video_and_run():
    src = r'C:\Users\sj88888888\Documents\Workshop\AutoCute_workshop\Lv3\a\VID_20260519_175048_lens22mm_right.mp4'
    size = os.path.getsize(src)

    k = paramiko.Ed25519Key.from_private_key_file(KEY)
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username='sj88', pkey=k, timeout=15, look_for_keys=False, allow_agent=False)
    sftp = c.open_sftp()
    with open(src, 'rb') as f:
        with sftp.open('/tmp/workshop_lv3a.mp4', 'wb') as o:
            while True:
                chunk = f.read(1024 * 1024)
                if not chunk:
                    break
                o.write(chunk)
    sftp.close()
    print(f'  uploaded video: {size:,} bytes')

    # wait for healthy
    time.sleep(3)
    for attempt in range(10):
        try:
            r = requests.get(BASE + '/healthz', timeout=4)
            d = r.json()
            if d.get('db_ok'):
                print(f'  healthy after {attempt+1} tries')
                break
        except Exception:
            time.sleep(3)

    r = requests.post(BASE + '/api/auth/guest', timeout=10)
    tok = r.json()['access_token']
    uid = r.json()['user']['id']
    print(f'  uid={uid}')

    r = requests.post(BASE + '/api/uploads/init',
        json={'filename': 'workshop_lv3a.mp4', 'size': size},
        headers={'Authorization': f'Bearer {tok}'}, timeout=10)
    init = r.json()
    upload_id = init['upload_id']
    chunk_size = init.get('chunk_size', 5 * 1024 * 1024)

    t0 = time.time()
    c2 = paramiko.SSHClient()
    c2.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c2.connect(HOST, username='sj88', pkey=k, timeout=15, look_for_keys=False, allow_agent=False)
    sftp = c2.open_sftp()
    with sftp.open('/tmp/workshop_lv3a.mp4', 'rb') as f:
        idx = 0
        while True:
            chunk = f.read(chunk_size)
            if not chunk:
                break
            requests.post(f'{BASE}/api/uploads/{upload_id}/chunk?index={idx}',
                data=chunk,
                headers={'Authorization': f'Bearer {tok}', 'Content-Type': 'application/octet-stream'},
                timeout=120)
            idx += 1
    sftp.close()
    print(f'  upload chunks: {time.time() - t0:.1f}s')

    r = requests.post(f'{BASE}/api/uploads/{upload_id}/complete',
        json={
            'filename': 'workshop_lv3a.mp4',
            'settings': {
                'language': 'th',
                'subtitle_template_id': 'yellow_pop',
                'max_words_per_line': 4,
                'max_syllables_per_line': 6,
                'font_path': '/usr/share/fonts/truetype/tlwg/Garuda.ttf',
                'ai_spellfix_before_burn': False,
            }
        },
        headers={'Authorization': f'Bearer {tok}'}, timeout=15)
    job_id = r.json()['job_id']
    print(f'  job_id={job_id}')

    start = time.time()
    d = None
    while time.time() - start < 90:
        r = requests.get(f'{BASE}/api/jobs/{job_id}',
            headers={'Authorization': f'Bearer {tok}'}, timeout=10)
        d = r.json()
        s = d.get('status')
        if s in ('done', 'error', 'cancelled'):
            print(f'    t={time.time() - start:5.2f}s status={s}')
            break
        time.sleep(0.3)
    c2.close()

    total = time.time() - start
    print()
    print('  ' + '=' * 50)
    print(f'  TIER 2 TOTAL: {total:.2f}s')
    print(f'  Tier 1 was:  25.4s')
    print(f'  Baseline:    48.0s')
    print(f'  vs Tier 1:   {25.4 / total:.2f}x')
    print(f'  vs Baseline: {48.0 / total:.2f}x')
    print('  ' + '=' * 50)

    r = requests.get(f'{BASE}/api/jobs/{job_id}/events',
        headers={'Authorization': f'Bearer {tok}'}, timeout=10)
    evs = r.json().get('events') or r.json().get('items') or []
    print()
    print('  events:')
    for e in evs:
        if isinstance(e, dict):
            msg = e.get('message', '')[:140]
            print(f'    {msg}')


if __name__ == '__main__':
    print('[1] deploy engine')
    upload_engine()
    print()
    print('[2] run E2E')
    upload_video_and_run()