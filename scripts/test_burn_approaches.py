#!/usr/bin/env python3
"""Compare burn approaches: ASS filter vs pre-rendered image overlay."""
import sys, time, paramiko, os
sys.stdout.reconfigure(encoding='utf-8', errors='replace')
KEY = os.path.expanduser('~/.ssh/id_ed25519_autosu')
HOST = '192.168.1.42'

def ssh(cmd, t=120, label=''):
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

# create test ASS
ass = '''[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 2

[V4+ Styles]
Format: Name,Fontname,Fontsize,PrimaryColour,OutlineColour,BackColour,Bold,Alignment,MarginV
Style: Default,Garuda,64,&H004DE8FF&,&H000000&,&H33000000&,1,5,80

[Events]
Format: Layer,Start,End,Style,Text
Dialogue: 0,0:00:00.50,0:00:02.50,Default,Hello test 1
Dialogue: 0,0:00:03.00,0:00:05.00,Default,Line two here
Dialogue: 0,0:00:05.50,0:00:08.00,Default,Third line
'''
import base64
b64 = base64.b64encode(ass.encode()).decode()
out = ssh(f'echo "{b64}" | base64 -d > /tmp/test_burn.ass && head -3 /tmp/test_burn.ass', t=15, label='create ass')
print('ass:', out)

# Test 1: Current approach (ASS filter live, h264_nvenc p1)
print('\n=== A. Current: ASS filter + nvenc p1 ===')
out = ssh('time ffmpeg -y -i /tmp/workshop_lv3a.mp4 -vf "subtitles=/tmp/test_burn.ass:fontsdir=/usr/share/fonts/truetype/tlwg" -c:v h264_nvenc -preset p1 -cq 19 -b:v 0 -c:a copy /tmp/burn_a.mp4 2>&1 | tail -3; ls -la /tmp/burn_a.mp4 2>&1 | head -1', t=120, label='A')
print(out)
ssh('rm -f /tmp/burn_a.mp4')

# Test 2: Pre-render ASS to PNG sequence, then use image overlay
print('\n=== B. Pre-render ASS to PNG + image overlay ===')
# Step 1: pre-render ASS to PNG (1fps sampling at 24fps to test)
out = ssh(
    'time ffmpeg -y -i /tmp/workshop_lv3a.mp4 '
    '-vf "subtitles=/tmp/test_burn.ass:fontsdir=/usr/share/fonts/truetype/tlwg,format=rgba" '
    '-frames:v 24 -r 24 /tmp/frame_%04d.png 2>&1 | tail -3; '
    'ls /tmp/frame_*.png 2>&1 | wc -l; du -sh /tmp/frame_*.png 2>&1 | head -3', t=120, label='B1')
print(out)

# Step 2: encode using image overlay (much simpler)
# first we need to test the encoding speed
out = ssh(
    'time ffmpeg -y -framerate 24 -i /tmp/frame_%04d.png -i /tmp/workshop_lv3a.mp4 '
    '-map 0:v -map 1:a -c:v h264_nvenc -preset p1 -cq 19 -b:v 0 -c:a copy '
    '-shortest /tmp/burn_b.mp4 2>&1 | tail -3; '
    'ls -la /tmp/burn_b.mp4 2>&1 | head -1', t=120, label='B2')
print(out)
ssh('rm -f /tmp/frame_*.png /tmp/burn_b.mp4')

# Test 3: ASS filter with p2 (slightly slower but more reliable)
print('\n=== C. ASS filter + nvenc p2 ===')
out = ssh('time ffmpeg -y -i /tmp/workshop_lv3a.mp4 -vf "subtitles=/tmp/test_burn.ass:fontsdir=/usr/share/fonts/truetype/tlwg" -c:v h264_nvenc -preset p2 -cq 19 -b:v 0 -c:a copy /tmp/burn_c.mp4 2>&1 | tail -3; ls -la /tmp/burn_c.mp4 2>&1 | head -1', t=120, label='C')
print(out)
ssh('rm -f /tmp/burn_c.mp4')