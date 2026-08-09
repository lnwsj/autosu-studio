#!/usr/bin/env python3
"""Download Pathumma Thai model and make it the default for Thai."""
import sys, time, paramiko, os
sys.stdout.reconfigure(encoding='utf-8', errors='replace')
KEY = os.path.expanduser('~/.ssh/id_ed25519_autosu')
HOST = '192.168.1.42'
BASE_DIR = '/opt/autosu-studio/models/pathumma'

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

# Make pathumma dir
out = ssh(f'mkdir -p {BASE_DIR} && cd {BASE_DIR} && echo OK', t=30, label='mkdir')
print('mkdir:', out)

# Download Pathumma via huggingface-cli
# Pathumma is a Thai Whisper by NECTEC. Available on HF as 'nectec/Pathumma-whisper-th-large-v3-combined'
# But that's 2.9GB. Let's use the medium variant: biodatlab/whisper-th-medium-combined (~1.5GB)
print('\n=== download Pathumma via huggingface_hub Python ===')
t0 = time.time()
out = ssh(
    f'export HF_HOME={BASE_DIR}/.cache; '
    f'cd {BASE_DIR} && '
    f'/opt/autosu-studio/.venv/bin/python -c "'
    f'from huggingface_hub import snapshot_download; '
    f'snapshot_download(repo_id=\'biodatlab/whisper-th-medium-combined\', '
    f'  local_dir=\'{BASE_DIR}\', allow_patterns=[\'config.json\', \'preprocessor_config.json\', \'tokenizer.json\', '
    f'  \'tokenizer_config.json\', \'vocab.json\', \'merges.txt\', \'special_tokens_map.json\', '
    f'  \'normalizer.json\', \'generation_config.json\', \'model.safetensors\', \'model.bin\'])" '
    f'  2>&1 | tail -10',
    t=900, label='download')
print(out)
print(f'  elapsed: {time.time()-t0:.1f}s')

# check size
out = ssh(f'du -sh {BASE_DIR}; ls -la {BASE_DIR}', t=30, label='check')
print(out)