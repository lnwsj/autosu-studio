#!/usr/bin/env python3
"""End-to-end test of 192.168.1.42 — all layers."""
import os
import sys
import time
import json
import shutil
import tempfile
import subprocess
import paramiko
import requests

# UTF-8 stdout (Windows cp1252 safety)
if sys.stdout.encoding and sys.stdout.encoding.lower().startswith('cp'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')

KEY = os.path.expanduser('~/.ssh/id_ed25519_autosu')
HOST = '192.168.1.42'
PROD = 'http://192.168.1.42:55501'
DEV  = 'http://192.168.1.42:44441'

results = []


def test(name, fn):
    t0 = time.time()
    try:
        result = fn()
        dt = time.time() - t0
        ok = '✅' if result.get('ok') else '⚠️ '
        msg = result.get('msg', '')
        results.append((ok, name, dt, msg))
        print(f'{ok} {name:50s}  {dt:5.2f}s  {msg}')
        return result
    except Exception as e:
        dt = time.time() - t0
        results.append(('❌', name, dt, str(e)[:120]))
        print(f'❌ {name:50s}  {dt:5.2f}s  {e}')
        return {'ok': False, 'msg': str(e)}


def ssh_cmd(cmd, timeout=30):
    k = paramiko.Ed25519Key.from_private_key_file(KEY)
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username='sj88', pkey=k, timeout=15, look_for_keys=False, allow_agent=False)
    i, o, e = c.exec_command(cmd, timeout=timeout)
    rc = o.channel.recv_exit_status()
    out = o.read().decode('utf-8', 'replace')
    err = e.read().decode('utf-8', 'replace')
    c.close()
    return rc, out, err


print('\n=== Layer 1: SSH ===')


def t_ssh():
    rc, out, err = ssh_cmd('hostname; uptime; whoami', timeout=10)
    return {'ok': 'sj88ai' in out, 'msg': out.strip().replace('\n', ' | ')}


test('SSH key auth + uptime', t_ssh)


def t_sudo_gpu():
    rc, out, err = ssh_cmd(
        'sudo -n whoami && sudo -n nvidia-smi --query-gpu=name --format=csv,noheader',
        timeout=10,
    )
    return {'ok': 'root' in out and 'GeForce' in out, 'msg': out.strip().replace('\n', ' | ')}


test('sudo NOPASSWD + NVIDIA present', t_sudo_gpu)


print('\n=== Layer 2: systemd services ===')


def t_services():
    rc, out, err = ssh_cmd(
        'systemctl is-active autosu-studio.service autosu-studio-dev.service; '
        'echo ---; ss -tlnp 2>/dev/null | grep -cE ":55501|:44441"',
        timeout=10,
    )
    lines = out.strip().split('---')
    status = lines[0].strip()
    ports = lines[1].strip() if len(lines) > 1 else '0'
    active = 'active' in status and status.count('active') == 2
    return {'ok': active and ports == '2', 'msg': f'status={status.replace(chr(10),"|")} ports={ports}'}


test('autosu-studio.service + dev active', t_services)


print('\n=== Layer 3: HTTP ===')


def http_health(url, label):
    r = requests.get(url + '/healthz', timeout=5)
    d = r.json() if r.status_code == 200 else {}
    ok = r.status_code == 200 and d.get('ok') and d.get('db_ok')
    return {'ok': ok, 'msg': f'{r.status_code} v={d.get("version","")} db_ok={d.get("db_ok")}'}


test('GET /healthz (prod :55501)', lambda: http_health(PROD, 'p'))
test('GET /healthz (dev  :44441)', lambda: http_health(DEV, 'd'))


def http_version(url):
    r = requests.get(url + '/version', timeout=5)
    d = r.json() if r.status_code == 200 else {}
    return {'ok': r.status_code == 200, 'msg': f'{r.status_code} {d}'}


test('GET /version (prod)', lambda: http_version(PROD))
test('GET /version (dev)',  lambda: http_version(DEV))


print('\n=== Layer 4: Auth ===')


def guest_login(url):
    r = requests.post(url + '/api/auth/guest', timeout=5)
    d = r.json()
    return d['access_token'], d['user']['id'], d['user']['email']


prod_token, prod_uid, prod_email = guest_login(PROD)
dev_token, dev_uid, dev_email = guest_login(DEV)
print(f'  prod guest uid={prod_uid} email={prod_email}')
print(f'  dev  guest uid={dev_uid} email={dev_email}')


def me_test(url, token):
    r = requests.get(url + '/api/auth/me', headers={'Authorization': f'Bearer {token}'}, timeout=5)
    d = r.json()
    return {'ok': r.status_code == 200 and d.get('id') == 1, 'msg': f'uid={d.get("id")} role={d.get("role")}'}


test('GET /api/auth/me (prod)', lambda: me_test(PROD, prod_token))
test('GET /api/auth/me (dev)',  lambda: me_test(DEV, dev_token))


print('\n=== Layer 5: Authenticated APIs ===')


def stats_test(url, token):
    r = requests.get(url + '/api/stats', headers={'Authorization': f'Bearer {token}'}, timeout=5)
    d = r.json()
    return {'ok': r.status_code == 200, 'msg': f'users={d.get("users_count")} jobs={d.get("jobs_count")} v={d.get("version")}'}


test('GET /api/stats (prod)', lambda: stats_test(PROD, prod_token))
test('GET /api/stats (dev)',  lambda: stats_test(DEV, dev_token))


def templates_test(url, token):
    r = requests.get(url + '/api/autosu/templates', headers={'Authorization': f'Bearer {token}'}, timeout=10)
    if r.status_code != 200:
        return {'ok': False, 'msg': f'{r.status_code} {r.text[:120]}'}
    d = r.json()
    n = len(d) if isinstance(d, list) else 0
    return {'ok': n > 0, 'msg': f'{r.status_code} templates={n}'}


test('GET /api/autosu/templates (prod)', lambda: templates_test(PROD, prod_token))
test('GET /api/autosu/templates (dev)',  lambda: templates_test(DEV, dev_token))


def jobs_test(url, token):
    r = requests.get(url + '/api/jobs', headers={'Authorization': f'Bearer {token}'}, timeout=5)
    d = r.json()
    items = d.get('items') or d.get('jobs') or []
    return {'ok': r.status_code == 200, 'msg': f'{r.status_code} jobs={len(items)}'}


test('GET /api/jobs (prod)', lambda: jobs_test(PROD, prod_token))
test('GET /api/jobs (dev)',  lambda: jobs_test(DEV, dev_token))


print('\n=== Layer 6: Upload + Job lifecycle (prod) ===')


def make_test_video():
    ffmpeg = shutil.which('ffmpeg')
    if not ffmpeg:
        return None
    p = tempfile.mktemp(suffix='.mp4')
    # 3-second silent video, tiny file
    r = subprocess.run([
        ffmpeg, '-y', '-f', 'lavfi', '-i', 'color=c=black:s=160x120:d=3',
        '-f', 'lavfi', '-i', 'anullsrc=channel_layout=mono:sample_rate=8000',
        '-t', '3', '-c:v', 'libx264', '-preset', 'ultrafast', '-crf', '51',
        '-c:a', 'aac', '-b:a', '16k', '-shortest', p,
    ], capture_output=True, timeout=30)
    return p if os.path.exists(p) and os.path.getsize(p) > 0 else None


video_path = make_test_video()
if not video_path:
    print('  ⚠️  no ffmpeg available locally — skipping upload + job test')
else:
    print(f'  test video: {video_path} ({os.path.getsize(video_path)} bytes)')

    # init upload
    r = requests.post(PROD + '/api/uploads/init',
        json={'filename': os.path.basename(video_path), 'size': os.path.getsize(video_path)},
        headers={'Authorization': f'Bearer {prod_token}'}, timeout=10)
    print(f'  upload init: {r.status_code} {r.json()}')
    upload_id = r.json().get('upload_id')

    if upload_id:
        # upload chunks (file is small, fits in 1 chunk)
        idx = 0
        with open(video_path, 'rb') as f:
            while True:
                chunk = f.read(5 * 1024 * 1024)
                if not chunk:
                    break
                rc = requests.post(f'{PROD}/api/uploads/{upload_id}/chunk',
                    params={'index': idx}, data=chunk,
                    headers={'Authorization': f'Bearer {prod_token}', 'Content-Type': 'application/octet-stream'},
                    timeout=30)
                print(f'  upload chunk {idx}: {rc.status_code} {rc.json() if rc.headers.get("content-type","").startswith("application/json") else "ok"}')
                idx += 1
                if rc.status_code != 200:
                    break

        # complete + create job
        rc = requests.post(f'{PROD}/api/uploads/{upload_id}/complete',
            json={
                'filename': os.path.basename(video_path),
                'settings': {
                    'language': 'th',
                    'model_name': 'small',
                    'subtitle_template_id': 'yellow_pop',
                    'max_words_per_line': 4,
                    'ai_spellfix_before_burn': False,
                }
            },
            headers={'Authorization': f'Bearer {prod_token}'}, timeout=15)
        job_data = rc.json()
        print(f'  upload complete: {rc.status_code} job={job_data}')

        job_id = job_data.get('job_id')
        if job_id:
            # poll
            for i in range(12):  # up to 60s
                time.sleep(5)
                rd = requests.get(f'{PROD}/api/jobs/{job_id}',
                    headers={'Authorization': f'Bearer {prod_token}'}, timeout=10)
                d = rd.json()
                print(f'    t={5*(i+1):>3}s status={d.get("status"):>10s} progress={d.get("progress_pct",0):>3}% stage={d.get("stage","")}')
                if d.get('status') in ('done', 'error', 'cancelled'):
                    print(f'  FINAL: {d.get("status")} — {d.get("error_message","")[:200]}')
                    break
            else:
                print('  (timed out after 60s — leaving job running)')

    try:
        os.unlink(video_path)
    except Exception:
        pass


print('\n=== Layer 7: System snapshot ===')


def t_sys():
    cmd = (
        'echo "--- uptime ---"; uptime -p; '
        'echo "--- cpu cores ---"; nproc; '
        'echo "--- mem ---"; free -h | head -2; '
        'echo "--- disk ---"; df -h /opt /var | tail -3; '
        'echo "--- gpu ---"; nvidia-smi --query-gpu=driver_version,name,memory.used,memory.free --format=csv,noheader; '
        'echo "--- venv sizes ---"; du -sh /opt/autosu-studio/.venv /opt/autosu-studio-dev/.venv 2>/dev/null; '
        'echo "--- data sizes ---"; du -sh /opt/autosu-studio/data /opt/autosu-studio-dev/data 2>/dev/null; '
        'echo "--- ports ---"; ss -tlnp 2>/dev/null | grep -E ":55501|:44441|:22 " | head -3'
    )
    rc, out, err = ssh_cmd(cmd, timeout=30)
    lines = [l.strip() for l in out.strip().split('\n') if l.strip() and not l.startswith('---')]
    summary = ' | '.join(lines[:8])
    return {'ok': True, 'msg': summary}


test('system resources', t_sys)


print('\n' + '=' * 84)
print('SUMMARY')
print('=' * 84)
ok_count = sum(1 for r in results if r[0] == '✅')
warn_count = sum(1 for r in results if r[0] == '⚠️ ')
fail_count = sum(1 for r in results if r[0] == '❌')
total = len(results)
print(f'  ✅ passed    : {ok_count}/{total}')
print(f'  ⚠️  warnings : {warn_count}/{total}')
print(f'  ❌ failed    : {fail_count}/{total}')
print()
if fail_count or warn_count:
    print('Non-perfect:')
    for r in results:
        if r[0] != '✅':
            print(f'  {r[0]} {r[1]:50s}  {r[3]}')

print()
print('VERDICT: ', end='')
if fail_count == 0 and warn_count == 0:
    print('✅ ALL GREEN — server usable for dev + prod-multi-instance')
elif fail_count == 0:
    print(f'⚠️  USABLE with {warn_count} non-critical warning(s)')
else:
    print(f'❌ BROKEN — {fail_count} critical failure(s)')

sys.exit(0 if fail_count == 0 else 1)