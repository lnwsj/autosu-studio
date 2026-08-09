#!/usr/bin/env python3
"""Install torch + transformers on both venvs (Tier 3 step 1)."""
import sys, time, paramiko, os
sys.stdout.reconfigure(encoding='utf-8', errors='replace')
KEY = os.path.expanduser('~/.ssh/id_ed25519_autosu')
HOST = '192.168.1.42'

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

# clean
out = ssh('rm -rf /tmp/pip-* /tmp/.tmp* 2>/dev/null; df -h /tmp; mkdir -p /opt/cache/pip; echo OK', t=30, label='clean')
print('clean:', out)

# faster-whisper + nvidia + pythainlp
out = ssh('/opt/autosu-studio/.venv/bin/python -m pip install --cache-dir /opt/cache/pip faster-whisper nvidia-cublas-cu12 nvidia-cuda-runtime-cu12 nvidia-cudnn-cu12 pythainlp 2>&1 | tail -3', t=300, label='extras prod')
print('extras prod:', out)

out = ssh('/opt/autosu-studio-dev/.venv/bin/python -m pip install --cache-dir /opt/cache/pip faster-whisper nvidia-cublas-cu12 nvidia-cuda-runtime-cu12 nvidia-cudnn-cu12 pythainlp 2>&1 | tail -3', t=300, label='extras dev')
print('extras dev:', out)

# torch (latest)
t0 = time.time()
out = ssh('/opt/autosu-studio/.venv/bin/python -m pip install --cache-dir /opt/cache/pip torch transformers accelerate safetensors 2>&1 | tail -8', t=900, label='torch prod')
print('torch prod:', out)
print(f'  elapsed: {time.time()-t0:.1f}s')

out = ssh('/opt/autosu-studio-dev/.venv/bin/python -m pip install --cache-dir /opt/cache/pip torch transformers accelerate safetensors 2>&1 | tail -3', t=600, label='torch dev')
print('torch dev:', out)

# verify
out = ssh('/opt/autosu-studio/.venv/bin/python -c "import torch, transformers, faster_whisper, pythainlp; print(\'torch:\', torch.__version__, \'cuda:\', torch.cuda.is_available()); print(\'transformers:\', transformers.__version__); print(\'faster_whisper:\', faster_whisper.__version__)" 2>&1', t=60, label='verify')
print('verify:', out)