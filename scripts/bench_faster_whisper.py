#!/usr/bin/env python3
"""Microbenchmark faster-whisper to find why Thai is slow."""
import os
import sys
import time

if sys.stdout.encoding and sys.stdout.encoding.lower().startswith('cp'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')

from faster_whisper import WhisperModel

VIDEO = sys.argv[1] if len(sys.argv) > 1 else '/tmp/workshop_lv3a.mp4'

print(f'=== faster-whisper microbenchmark on {VIDEO} ===\n')

print('[1] warm load (cold -> cached)')
t0 = time.time()
model = WhisperModel('large-v3', device='cuda', compute_type='int8')
print(f'  cold load: {time.time()-t0:.2f}s\n')

# warm cache: do a tiny transcribe first
import tempfile, subprocess
subprocess.run(['ffmpeg', '-y', '-f', 'lavfi', '-i', 'sine=frequency=440:duration=1',
                '-ar', '16000', '-ac', '1', '/tmp/warm.wav'],
               capture_output=True)
t0 = time.time()
list(model.transcribe('/tmp/warm.wav', beam_size=5, language='en')[0])
print(f'  warm dummy: {time.time()-t0:.2f}s\n')

print('[2] Thai workshop video (23.6s)')
t0 = time.time()
segs, info = model.transcribe(VIDEO, beam_size=5, language='th', word_timestamps=True)
setup = time.time() - t0
print(f'  setup: {setup:.3f}s')

t0 = time.time()
results = list(segs)
collect = time.time() - t0
print(f'  collect: {collect:.2f}s, segments={len(results)}, audio_dur={info.duration:.1f}s, lang={info.language}')
print(f'  RTF: {collect/info.duration:.3f}x\n')

print('[3] same video WITHOUT word_timestamps (might be faster)')
t0 = time.time()
segs, info = model.transcribe(VIDEO, beam_size=5, language='th', word_timestamps=False)
setup = time.time() - t0
print(f'  setup: {setup:.3f}s')
t0 = time.time()
results = list(segs)
collect = time.time() - t0
print(f'  collect: {collect:.2f}s, segments={len(results)}, RTF={collect/info.duration:.3f}x\n')

print('[4] beam_size=1 (fastest)')
t0 = time.time()
segs, info = model.transcribe(VIDEO, beam_size=1, language='th', word_timestamps=True)
setup = time.time() - t0
print(f'  setup: {setup:.3f}s')
t0 = time.time()
results = list(segs)
collect = time.time() - t0
print(f'  collect: {collect:.2f}s, segments={len(results)}, RTF={collect/info.duration:.3f}x\n')

print('[5] no VAD filter')
t0 = time.time()
segs, info = model.transcribe(VIDEO, beam_size=5, language='th', word_timestamps=True, vad_filter=False)
setup = time.time() - t0
print(f'  setup: {setup:.3f}s')
t0 = time.time()
results = list(segs)
collect = time.time() - t0
print(f'  collect: {collect:.2f}s, segments={len(results)}, RTF={collect/info.duration:.3f}x\n')

print('[6] smaller model (small.en) for speed baseline')
import os
# small.en should be much faster
t0 = time.time()
try:
    model_small = WhisperModel('small', device='cuda', compute_type='int8')
    print(f'  small load: {time.time()-t0:.2f}s')
    t0 = time.time()
    segs, info = model_small.transcribe(VIDEO, beam_size=5, language='th', word_timestamps=True)
    results = list(segs)
    print(f'  small transcribe: {time.time()-t0:.2f}s, segments={len(results)}, RTF={(time.time()-t0)/info.duration:.3f}x')
except Exception as e:
    print(f'  err: {e}')
print()