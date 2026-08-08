#!/usr/bin/env python3
"""Test faster-whisper large-v3 on sj88ai dev box."""
import os
import sys
import time

print('=== faster-whisper ASR test ===', flush=True)

from faster_whisper import WhisperModel

AUDIO = sys.argv[1] if len(sys.argv) > 1 else '/tmp/test_audio.wav'
MODEL_SIZE = os.environ.get('WHISPER_MODEL', 'large-v3')
DEVICE = os.environ.get('WHISPER_DEVICE', 'cuda')
COMPUTE = os.environ.get('WHISPER_COMPUTE', 'int8')
LANGUAGE = os.environ.get('WHISPER_LANG', 'en')

print(f'  audio     : {AUDIO}', flush=True)
print(f'  model     : {MODEL_SIZE}', flush=True)
print(f'  device    : {DEVICE}', flush=True)
print(f'  compute   : {COMPUTE}', flush=True)
print(f'  language  : {LANGUAGE}', flush=True)

t0 = time.time()
print('  loading model...', flush=True)
model = WhisperModel(MODEL_SIZE, device=DEVICE, compute_type=COMPUTE)
print(f'  model loaded in {time.time()-t0:.1f}s', flush=True)

t0 = time.time()
print('  transcribing (this is streaming; segments yield as decoded)...', flush=True)
segs, info = model.transcribe(AUDIO, beam_size=5, language=LANGUAGE, vad_filter=True)
print(f'  transcribe() returned generator in {time.time()-t0:.3f}s', flush=True)
print(f'  info: language={info.language} prob={info.language_probability:.3f}', flush=True)
print(f'  info: duration={info.duration:.1f}s', flush=True)

t1 = time.time()
segments = list(segs)
elapsed_collect = time.time() - t1
print(f'  collected {len(segments)} segments in {elapsed_collect:.2f}s', flush=True)

if segments:
    print('  first 3 segments:', flush=True)
    for s in segments[:3]:
        print(f'    [{s.start:.2f}s -> {s.end:.2f}s]  {s.text!r}', flush=True)
    print('  last 2 segments:', flush=True)
    for s in segments[-2:]:
        print(f'    [{s.start:.2f}s -> {s.end:.2f}s]  {s.text!r}', flush=True)

# RTF = elapsed / audio_duration
total = time.time() - t0
audio_dur = info.duration if info else 0
rtf = total / audio_dur if audio_dur > 0 else 0
print(f'\n=== RESULT ===', flush=True)
print(f'  audio duration  : {audio_dur:.1f}s', flush=True)
print(f'  total wall time : {total:.2f}s', flush=True)
print(f'  real-time factor: {rtf:.3f}x  (< 1.0 = faster than realtime)', flush=True)
print(f'  segments        : {len(segments)}', flush=True)