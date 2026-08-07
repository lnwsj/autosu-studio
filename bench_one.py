"""Run a single ASR model with ffmpeg pipe → numpy (no temp file) + VRAM sampler.

Usage:
    python bench_one.py pathumma
    python bench_one.py large_v3
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import threading
import time
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
sys.stderr.reconfigure(encoding="utf-8")


def load_audio_via_ffmpeg_pipe(path: str) -> tuple["np.ndarray", int]:
    """Stream audio from ffmpeg directly into a numpy array (16kHz mono float32).

    Avoids writing a temp WAV file. ~0.25s for 27s of audio.
    """
    import io
    import numpy as np
    cmd = [
        "C:\\ffmpeg\\bin\\ffmpeg.exe",
        "-nostdin",
        "-threads", "0",
        "-i", path,
        "-f", "s16le",
        "-acodec", "pcm_s16le",
        "-ac", "1",
        "-ar", "16000",
        "-loglevel", "error",
        "-",
    ]
    proc = subprocess.run(cmd, capture_output=True, check=True)
    audio = np.frombuffer(proc.stdout, dtype=np.int16).astype(np.float32) / 32768.0
    return audio, 16000


# Background sampler: polls GPU stats every 250ms while model is running.
class GpuSampler:
    def __init__(self):
        self.peak_vram = 0.0
        self.util_samples: list[int] = []
        self._stop = threading.Event()
        self._t = threading.Thread(target=self._loop, daemon=True)

    def start(self):
        self._t.start()

    def stop(self) -> tuple[float, float]:
        self._stop.set()
        self._t.join(timeout=2)
        avg_util = sum(self.util_samples) / max(1, len(self.util_samples))
        return self.peak_vram, avg_util

    def _loop(self):
        while not self._stop.is_set():
            try:
                out = subprocess.check_output(
                    ["nvidia-smi", "--query-gpu=memory.used,utilization.gpu",
                     "--format=csv,noheader,nounits"],
                    timeout=2,
                ).decode().strip()
                parts = [p.strip() for p in out.split(",")]
                mem_mb = float(parts[0])
                util = int(parts[1])
                if mem_mb > self.peak_vram:
                    self.peak_vram = mem_mb
                self.util_samples.append(util)
            except Exception:
                pass
            time.sleep(0.25)


def bench_pathumma(sampler: GpuSampler) -> dict:
    import torch
    from transformers import AutoProcessor, AutoModelForSpeechSeq2Seq

    t_audio = time.time()
    audio, sr = load_audio_via_ffmpeg_pipe("samples/thai_sample.wav")
    t_audio_load = time.time() - t_audio
    audio_dur = len(audio) / sr

    t0 = time.time()
    processor = AutoProcessor.from_pretrained("models/pathumma-src")
    model = AutoModelForSpeechSeq2Seq.from_pretrained(
        "models/pathumma-src",
        torch_dtype=torch.float16,
        low_cpu_mem_usage=True,
    ).to("cuda").eval()
    t_load = time.time() - t0

    sampler.start()
    inputs = processor(audio, sampling_rate=sr, return_tensors="pt", return_attention_mask=True)
    input_features = inputs.input_features.to("cuda").half()
    forced_ids = processor.get_decoder_prompt_ids(language="th", task="transcribe")

    torch.cuda.synchronize()
    t1 = time.time()
    with torch.no_grad():
        generated = model.generate(
            input_features,
            forced_decoder_ids=forced_ids,
            max_new_tokens=440,
            return_dict_in_generate=True,
        )
    torch.cuda.synchronize()
    t_proc = time.time() - t1
    peak_vram, avg_util = sampler.stop()

    text = processor.batch_decode(generated.sequences, skip_special_tokens=True)[0].strip()
    return {
        "model": "Pathumma (HF transformers fp16, GPU)",
        "audio_load_sec": round(t_audio_load, 3),
        "load_sec": round(t_load, 2),
        "proc_sec": round(t_proc, 2),
        "vram_peak_mb": round(peak_vram, 1),
        "gpu_util_avg_pct": round(avg_util, 1),
        "audio_sec": round(audio_dur, 3),
        "rtf": round(audio_dur / t_proc, 4),
        "text": text,
    }


def bench_large_v3(sampler: GpuSampler) -> dict:
    from faster_whisper import WhisperModel

    t_audio = time.time()
    # faster-whisper accepts file path directly, so no need to pipe.
    audio_dur = 23.496  # known
    t_audio_load = time.time() - t_audio

    t0 = time.time()
    m = WhisperModel(
        str(Path("models/whisper-large-v3-ct2").resolve()),
        device="cuda",
        device_index=0,
        compute_type="int8",
    )
    t_load = time.time() - t0

    sampler.start()
    t1 = time.time()
    # no VAD — single-pass decode like Pathumma's pipeline
    segments, info = m.transcribe(
        "samples/thai_sample.wav",
        language="th",
        beam_size=3,
        vad_filter=False,
        without_timestamps=True,
    )
    text_parts = [seg.text for seg in segments]
    text = "".join(text_parts).strip()
    t_proc = time.time() - t1
    peak_vram, avg_util = sampler.stop()

    return {
        "model": "faster-whisper large-v3 (CT2 int8, GPU, beam=3, no-VAD)",
        "audio_load_sec": round(t_audio_load, 3),
        "load_sec": round(t_load, 2),
        "proc_sec": round(t_proc, 2),
        "vram_peak_mb": round(peak_vram, 1),
        "gpu_util_avg_pct": round(avg_util, 1),
        "audio_sec": round(audio_dur, 3),
        "rtf": round(audio_dur / t_proc, 4),
        "lang_detected": info.language,
        "lang_prob": round(info.language_probability, 3),
        "text": text,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("which", choices=["pathumma", "large_v3"])
    args = parser.parse_args()

    sampler = GpuSampler()
    fn = bench_pathumma if args.which == "pathumma" else bench_large_v3
    r = fn(sampler)
    print("\n" + json.dumps(r, ensure_ascii=False, indent=2))
    Path(f"benchmark_{args.which}.json").write_text(
        json.dumps(r, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())