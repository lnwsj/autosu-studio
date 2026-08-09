#!/usr/bin/env python3
"""Verify torch on both venvs."""
import sys, time, paramiko, os
sys.stdout.reconfigure(encoding='utf-8', errors='replace')
KEY = os.path.expanduser('~/.ssh/id_ed25519_autosu')
HOST = '192.168.1.42'

def ssh(cmd, t=60, label=''):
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

for path, label in [('/opt/autosu-studio', 'prod'), ('/opt/autosu-studio-dev', 'dev')]:
    out = ssh(f'{path}/.venv/bin/python -c "import torch, transformers, faster_whisper, pythainlp; '
             f'print(\'{label} ok torch=\' + torch.__version__ + '
             f'\' cuda=\' + str(torch.cuda.is_available()))" 2>&1', t=60, label=label)
    print(f'  {label}: {out}')
PYEOF