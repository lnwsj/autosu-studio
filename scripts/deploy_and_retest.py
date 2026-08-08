#!/usr/bin/env python3
"""Deploy + re-test with pythainlp + max_syllables=6."""
import os, sys, time, paramiko, urllib.request, urllib.error, json

if sys.stdout.encoding and sys.stdout.encoding.lower().startswith('cp'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')

KEY = os.path.expanduser('~/.ssh/id_ed25519_autosu')
HOST = '192.168.1.42'
TARBALL_WIN = r'C:\Users\SJ8888~1\AppData\Local\Temp\autosu-studio.tar.gz'
BASE = 'http://192.168.1.42:55501'


def ssh_run(cmd, t=120):
    k = paramiko.Ed25519Key.from_private_key_file(KEY)
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username='sj88', pkey=k, timeout=15, look_for_keys=False, allow_agent=False)
    i, o, e = c.exec_command(cmd, timeout=t)
    rc = o.channel.recv_exit_status()
    return rc, o.read().decode('utf-8', 'replace'), e.read().decode('utf-8', 'replace')


print('[1] stop + upload + safe extract + restart')
ssh_run('sudo systemctl stop autosu-studio.service autosu-studio-dev.service 2>&1; sleep 1; echo STOPPED', t=15)

k = paramiko.Ed25519Key.from_private_key_file(KEY)
c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect(HOST, username='sj88', pkey=k, timeout=15, look_for_keys=False, allow_agent=False)
sftp = c.open_sftp()
with open(TARBALL_WIN, 'rb') as f:
    with sftp.open('/tmp/autosu-studio.tar.gz', 'wb') as o:
        while True:
            chunk = f.read(64 * 1024)
            if not chunk:
                break
            o.write(chunk)
sftp.close()
print(f'  uploaded {os.path.getsize(TARBALL_WIN)} bytes')

rc, out, _ = ssh_run("""
set -e
for path in /opt/autosu-studio /opt/autosu-studio-dev; do
  cd "$path" || continue
  for d in .venv .env data models; do
    if [ -e "$d" ]; then mv "$d" "/tmp/_bak.${path//\\//_}.${d}"; fi
  done
  sudo find "$path" -mindepth 1 -delete 2>&1 || true
  sudo chown sj88:sj88 "$path"
  tar -xzf /tmp/autosu-studio.tar.gz -C "$path"
  for d in .venv .env data models; do
    if [ -d "/tmp/_bak.${path//\\//_}.${d}" ]; then mv "/tmp/_bak.${path//\\//_}.${d}" "$path/$d"; fi
  done
  sudo chown -R sj88:sj88 "$path"
  echo "$path: .venv=$([ -d .venv ] && echo Y || echo N), .env=$([ -f .env ] && echo Y || echo N)"
done
rm -f /tmp/autosu-studio.tar.gz
""", t=120)
print(out)

print('\n[2] restart + wait')
ssh_run('sudo systemctl start autosu-studio.service autosu-studio-dev.service; sleep 8; '
        'sudo systemctl is-active autosu-studio.service autosu-studio-dev.service', t=30)

time.sleep(4)
for url, label in [('http://192.168.1.42:55501', 'PROD'), ('http://192.168.1.42:44441', 'DEV')]:
    try:
        with urllib.request.urlopen(url + '/healthz', timeout=4) as r:
            d = json.loads(r.read())
        print(f'  {label}: v={d.get("version")} db_ok={d.get("db_ok")}')
    except Exception as e:
        print(f'  {label}: {e}')

print('\n[3] E2E with workshop video')
req = urllib.request.Request(BASE + '/api/auth/guest', method='POST')
with urllib.request.urlopen(req, timeout=5) as r:
    auth = json.loads(r.read())
tok = auth['access_token']
uid = auth['user']['id']
print(f'  uid={uid}')

rc, out, _ = ssh_run('stat -c "%s" /tmp/workshop_lv3a.mp4')
video_size = int(out.strip())
req = urllib.request.Request(BASE + '/api/uploads/init',
    method='POST',
    data=json.dumps({'filename': 'workshop_lv3a.mp4', 'size': video_size}).encode(),
    headers={'Authorization': f'Bearer {tok}', 'Content-Type': 'application/json'})
with urllib.request.urlopen(req, timeout=10) as r:
    init = json.loads(r.read())
upload_id = init['upload_id']
chunk_size = init.get('chunk_size', 5 * 1024 * 1024)

t0 = time.time()
k = paramiko.Ed25519Key.from_private_key_file(KEY)
c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect(HOST, username='sj88', pkey=k, timeout=15, look_for_keys=False, allow_agent=False)
sftp = c.open_sftp()
with sftp.open('/tmp/workshop_lv3a.mp4', 'rb') as f:
    idx = 0
    while True:
        chunk = f.read(chunk_size)
        if not chunk:
            break
        req = urllib.request.Request(f'{BASE}/api/uploads/{upload_id}/chunk?index={idx}',
            method='POST', data=chunk,
            headers={'Authorization': f'Bearer {tok}', 'Content-Type': 'application/octet-stream'})
        with urllib.request.urlopen(req, timeout=120) as r:
            pass
        idx += 1
sftp.close()
print(f'  upload {time.time()-t0:.1f}s')

req = urllib.request.Request(BASE + f'/api/uploads/{upload_id}/complete',
    method='POST',
    data=json.dumps({
        'filename': 'workshop_lv3a.mp4',
        'settings': {
            'language': 'th',
            'model_name': 'large',
            'subtitle_template_id': 'yellow_pop',
            'max_words_per_line': 4,
            'max_syllables_per_line': 6,
            'ai_spellfix_before_burn': False,
        }
    }).encode(),
    headers={'Authorization': f'Bearer {tok}', 'Content-Type': 'application/json'})
with urllib.request.urlopen(req, timeout=15) as r:
    job = json.loads(r.read())
job_id = job['job_id']
print(f'  job_id={job_id}')

start = time.time()
last = None
d = None
while time.time() - start < 300:
    req = urllib.request.Request(BASE + f'/api/jobs/{job_id}',
        headers={'Authorization': f'Bearer {tok}'})
    with urllib.request.urlopen(req, timeout=10) as r:
        d = json.loads(r.read())
    s = d.get('status')
    if s != last:
        print(f'    t={time.time()-start:5.1f}s status={s:12s} progress={d.get("progress_pct",0)}%')
        last = s
    if s in ('done', 'error', 'cancelled'):
        break
    time.sleep(4)

print(f'\n  FINAL: {d.get("status")} ({time.time()-start:.1f}s)')

print('\n=== cues ===')
req = urllib.request.Request(BASE + f'/api/jobs/{job_id}/cues',
    headers={'Authorization': f'Bearer {tok}'})
try:
    with urllib.request.urlopen(req, timeout=10) as r:
        cues_resp = json.loads(r.read())
    cues = cues_resp.get('cues', []) if isinstance(cues_resp, dict) else cues_resp
    print(f'  total: {len(cues)}')
    for c2 in cues[:25]:
        if isinstance(c2, dict):
            print(f'    [{c2.get("start", 0):6.2f}s -> {c2.get("end", 0):6.2f}s] {c2.get("text", "")!r}')
        else:
            print(f'    {c2}')
except urllib.error.HTTPError as e:
    print(f'  HTTP {e.code}: {e.read().decode()[:200]}')

print('\n=== download ===')
req = urllib.request.Request(BASE + f'/api/jobs/{job_id}/download',
    headers={'Authorization': f'Bearer {tok}'})
try:
    with urllib.request.urlopen(req, timeout=300) as r:
        data = r.read()
    out_path = r'C:\Users\sj88888888\Documents\codex\autosu-studio\workshop_lv3a_output2.zip'
    with open(out_path, 'wb') as f:
        f.write(data)
    print(f'  saved {len(data):,} bytes')
except urllib.error.HTTPError as e:
    print(f'  HTTP {e.code}: {e.read().decode()[:200]}')