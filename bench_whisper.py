"""Benchmark openai/whisper-{medium,small,base,tiny} via HF transformers fp16 on GPU.

Saves benchmark_whisper_<size>.json for each.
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


def load_audio(path: str) -> "tuple[np.ndarray, int]":
    import numpy as np
    cmd = [
        "C:\\ffmpeg\\bin\\ffmpeg.exe",
        "-nostdin", "-threads", "0",
        "-i", path,
        "-f", "s16le", "-acodec", "pcm_s16le",
        "-ac", "1", "-ar", "16000",
        "-loglevel", "error", "-",
    ]
    proc = subprocess.run(cmd, capture_output=True, check=True)
    audio = np.frombuffer(proc.stdout, dtype=np.int16).astype(np.float32) / 32768.0
    return audio, 16000


class GpuSampler:
    def __init__(self):
        self.peak = 0.0
        self.util: list[int] = []
        self._stop = threading.Event()
        self._t = threading.Thread(target=self._loop, daemon=True)

    def start(self):
        self._t.start()

    def stop(self):
        self._stop.set()
        self._t.join(timeout=2)
        avg = sum(self.util) / max(1, len(self.util))
        return self.peak, avg

    def _loop(self):
        while not self._stop.is_set():
            try:
                out = subprocess.check_output(
                    ["nvidia-smi", "--query-gpu=memory.used,utilization.gpu",
                     "--format=csv,noheader,nounits"],
                    timeout=2,
                ).decode().strip()
                parts = [p.strip() for p in out.split(",")]
                mem = float(parts[0])
                util = int(parts[1])
                if mem > self.peak:
                    self.peak = mem
                self.util.append(util)
            except Exception:
                pass
            time.sleep(0.25)


def run(model_dir: str, label: str) -> dict:
    import torch
    from transformers import AutoProcessor, AutoModelForSpeechSeq2Seq

    t_audio = time.time()
    audio, sr = load_audio("samples/thai_sample.wav")
    t_audio_load = time.time() - t_audio
    audio_dur = len(audio) / sr

    t0 = time.time()
    processor = AutoProcessor.from_pretrained(model_dir)
    model = AutoModelForSpeechSeq2Seq.from_pretrained(
        model_dir,
        torch_dtype=torch.float16,
        low_cpu_mem_usage=True,
    ).to("cuda").eval()
    t_load = time.time() - t0

    sampler = GpuSampler()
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
    peak, avg_util = sampler.stop()

    text = processor.batch_decode(generated.sequences, skip_special_tokens=True)[0].strip()
    return {
        "model": f"openai/whisper-{label} (HF fp16, GPU)",
        "audio_load_sec": round(t_audio_load, 3),
        "load_sec": round(t_load, 2),
        "proc_sec": round(t_proc, 2),
        "vram_peak_mb": round(peak, 1),
        "gpu_util_avg_pct": round(avg_util, 1),
        "audio_sec": round(audio_dur, 3),
        "rtf": round(audio_dur / t_proc, 4),
        "text": text,
    }


def main():
    sizes = {
        "medium": "models/whisper-medium-src",
        "small":  "models/whisper-small-src",
        "base":   "models/whisper-base-src",
        "tiny":   "models/whisper-tiny-src",
    }
    results = {}
    for label, d in sizes.items():
        print(f"\n=== {label.upper()} ===", flush=True)
        r = run(d, label)
        print(json.dumps(r, ensure_ascii=False, indent=2))
        results[label] = r
        Path(f"benchmark_whisper_{label}.json").write_text(
            json.dumps(r, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    Path("benchmark_whisper_all.json").write_text(
        json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8"
    )


if __name__ == "__main__":
    main()