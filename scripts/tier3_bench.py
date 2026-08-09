#!/usr/bin/env python3
"""Deploy Tier 3 (pathumma adaptive) + E2E benchmark."""
import sys, time, base64, paramiko, requests, os
sys.stdout.reconfigure(encoding='utf-8', errors='replace')
KEY = os.path.expanduser('~/.ssh/id_ed25519_autosu')
HOST = '192.168.1.42'
BASE = 'http://192.168.1.42:55501'

def ssh(cmd, t=600, label=''):
    for attempt in range(3):
        try:
            k = paramiko.Ed25519Key.from_private_key_file(KEY)
            c = paramiko.SSHClient()
            c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
            c.connect(HOST, username='sj88', pkey=k, timeout=15, look_for_keys=False, allow_agent=False)
            i, o, e = c.exec_command(cmd, timeout=t)
            out = o.read().decode('utf-8', 'replace')
            c.close()
            return out
        except Exception as ex:
            print(f'  [{label}] attempt {attempt+1}: {ex}')
            time.sleep(3)
    return None

# upload engine
with open(r'C:\Users\sj88888888\Documents\codex\autosu-studio\app\core\autosu_engine.py', 'rb') as f:
    b64 = base64.b64encode(f.read()).decode()
out = ssh(
    f'echo "{b64}" | base64 -d > /opt/autosu-studio/app/core/autosu_engine.py.tmp && '
    f'mv /opt/autosu-studio/app/core/autosu_engine.py.tmp /opt/autosu-studio/app/core/autosu_engine.py && '
    f'cp /opt/autosu-studio/app/core/autosu_engine.py /opt/autosu-studio-dev/app/core/autosu_engine.py && '
    f'chmod 644 /opt/autosu-studio/app/core/autosu_engine.py /opt/autosu-studio-dev/app/core/autosu_engine.py && '
    f'grep -c "tier3 adaptive" /opt/autosu-studio/app/core/autosu_engine.py',
    t=30, label='upload engine')
print('uploaded engine:', out)

# Clear pyc + restart
out = ssh(
    'find /opt/autosu-studio /opt/autosu-studio-dev -name "__pycache__" -type d -exec rm -rf {} + 2>/dev/null; '
    'sudo systemctl restart autosu-studio.service autosu-studio-dev.service; sleep 10; '
    'sudo systemctl is-active autosu-studio.service autosu-studio-dev.service', t=30, label='restart')
print('restart:', out.strip())

# wait for healthy
for attempt in range(15):
    try:
        r = requests.get(BASE + '/healthz', timeout=4)
        d = r.json()
        print(f'  try{attempt+1}: v={d.get("version")} db_ok={d.get("db_ok")}')
        if d.get('db_ok'): break
    except Exception as e:
        print(f'  try{attempt+1}: {type(e).__name__}')
    time.sleep(3)

# upload video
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
            chunk = f.read(1024*1024)
            if not chunk: break
            o.write(chunk)
sftp.close()
print(f'\n  uploaded video: {size:,} bytes')

# E2E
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
        if not chunk: break
        requests.post(f'{BASE}/api/uploads/{upload_id}/chunk?index={idx}',
            data=chunk,
            headers={'Authorization': f'Bearer {tok}', 'Content-Type': 'application/octet-stream'},
            timeout=120)
        idx += 1
sftp.close()
print(f'  upload chunks: {time.time()-t0:.1f}s')

r = requests.post(f'{BASE}/api/uploads/{upload_id}/complete',
    json={'filename': 'workshop_lv3a.mp4',
          'settings': {
              'language': 'th',  # <-- triggers Pathumma selection
              'subtitle_template_id': 'yellow_pop',
              'max_words_per_line': 4,
              'max_syllables_per_line': 6,
              'font_path': '/usr/share/fonts/truetype/tlwg/Garuda.ttf',
              'ai_spellfix_before_burn': False,
          }},
    headers={'Authorization': f'Bearer {tok}'}, timeout=15)
job_id = r.json()['job_id']
print(f'  job_id={job_id}')

start = time.time()
d = None
while time.time() - start < 180:
    r = requests.get(f'{BASE}/api/jobs/{job_id}',
        headers={'Authorization': f'Bearer {tok}'}, timeout=10)
    d = r.json()
    s = d.get('status')
    if s in ('done', 'error', 'cancelled'):
        print(f'    t={time.time()-start:5.2f}s status={s}')
        break
    time.sleep(0.3)
c2.close()

total = time.time() - start
print()
print('  ' + '=' * 52)
print(f'  TIER 3 TOTAL:  {total:.2f}s')
print(f'  Tier 1:        25.4s')
print(f'  Tier 2:        24.92s')
print(f'  Baseline:      48.0s')
print(f'  vs Tier 2:     {24.92/total:.2f}x')
print(f'  vs Baseline:   {48.0/total:.2f}x')
print('  ' + '=' * 52)

print()
print('  events:')
r = requests.get(f'{BASE}/api/jobs/{job_id}/events',
    headers={'Authorization': f'Bearer {tok}'}, timeout=10)
evs = r.json().get('events') or r.json().get('items') or []
for e in evs:
    if isinstance(e, dict):
        msg = e.get('message', '')[:140]
        print(f'    {msg}')

# cues
print()
print('  cues:')
r = requests.get(f'{BASE}/api/jobs/{job_id}/cues',
    headers={'Authorization': f'Bearer {tok}'}, timeout=10)
cues = r.json().get('cues', [])
print(f'  total: {len(cues)}')
for c in cues[:8]:
    if isinstance(c, dict):
        print(f'    [{c.get("start",0):6.2f}s -> {c.get("end",0):6.2f}s] {c.get("text", "")!r}')