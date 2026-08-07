"""Benchmark Pathumma (HF transformers, production path from Sprint 4)
vs faster-whisper large-v3 (CT2 int8) on the same Thai audio.

Measures:
  - VRAM peak (MB)
  - Load time (s)
  - Transcription wall time (s)
  - Real-Time Factor (RTF = audio_dur / proc_time) — lower = faster
  - Output text
"""
from __future__ import annotations

import gc
import json
import sys
import time
from pathlib import Path

import torch

# Force UTF-8 stdout so Thai text doesn't crash cp1252 console.
sys.stdout.reconfigure(encoding="utf-8")
sys.stderr.reconfigure(encoding="utf-8")


AUDIO = Path("samples/thai_sample.wav")


def get_vram_mb() -> float:
    if torch.cuda.is_available():
        return torch.cuda.max_memory_allocated() / (1024 * 1024)
    return 0.0


def reset_vram() -> None:
    gc.collect()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()
        torch.cuda.reset_peak_memory_stats()


def begin_vram_track() -> None:
    """Start tracking peak memory. Call right before model load."""
    if torch.cuda.is_available():
        torch.cuda.reset_peak_memory_stats()


def audio_duration_sec(path: Path) -> float:
    import wave
    with wave.open(str(path), "rb") as w:
        return w.getnframes() / w.getframerate()


# ---------------------------------------------------------------------------
# Benchmark 1: Pathumma via HF transformers (PyTorch fp16)
# This is the production code path in app/core/autosu_engine.py (_pathumma_transcribe)
# ---------------------------------------------------------------------------
def bench_pathumma_hf() -> dict:
    from transformers import AutoProcessor, AutoModelForSpeechSeq2Seq
    reset_vram()
    begin_vram_track()
    t0 = time.time()
    processor = AutoProcessor.from_pretrained("models/pathumma-src")
    model = AutoModelForSpeechSeq2Seq.from_pretrained(
        "models/pathumma-src",
        torch_dtype=torch.float16,
        low_cpu_mem_usage=True,
    ).to("cuda").eval()
    t_load = time.time() - t0

    # Load + resample audio to 16kHz mono
    import soundfile as sf
    audio, sr = sf.read(str(AUDIO))
    if sr != 16000:
        import librosa
        audio = librosa.resample(audio, orig_sr=sr, target_sr=16000)
    if audio.ndim > 1:
        audio = audio.mean(axis=1)

    torch.cuda.synchronize()
    t1 = time.time()
    inputs = processor(
        audio,
        sampling_rate=16000,
        return_tensors="pt",
        return_attention_mask=True,
    )
    input_features = inputs.input_features.to("cuda").half()
    # Pathumma uses Thai as language tag
    forced_ids = processor.get_decoder_prompt_ids(language="th", task="transcribe")
    # Whisper decoder max length is 448; forced_ids already add ~3 tokens,
    # so cap new tokens to keep total <= 448.
    with torch.no_grad():
        generated = model.generate(
            input_features,
            forced_decoder_ids=forced_ids,
            max_new_tokens=440,
            return_dict_in_generate=True,
        )
    sequences = generated.sequences
    text = processor.batch_decode(sequences, skip_special_tokens=True)[0].strip()
    torch.cuda.synchronize()
    t_proc = time.time() - t1
    vram = get_vram_mb()

    # Count segments roughly (Pathumma has no word_timestamps, return single segment)
    return {
        "model": "Pathumma (HF transformers, fp16, GPU) — production path",
        "load_sec": round(t_load, 2),
        "proc_sec": round(t_proc, 2),
        "vram_mb": round(vram, 1),
        "text": text,
    }


# ---------------------------------------------------------------------------
# Benchmark 2: faster-whisper large-v3 (CT2 int8) — alt path
# ---------------------------------------------------------------------------
def bench_large_v3_ct2() -> dict:
    from faster_whisper import WhisperModel
    reset_vram()
    begin_vram_track()
    t0 = time.time()
    m = WhisperModel(
        str(Path("models/whisper-large-v3-ct2").resolve()),
        device="cuda",
        compute_type="int8",
    )
    t_load = time.time() - t0
    t1 = time.time()
    segments, info = m.transcribe(
        str(AUDIO),
        language="th",
        beam_size=5,
        vad_filter=True,
    )
    text_parts = []
    for seg in segments:
        text_parts.append(seg.text)
    text = "".join(text_parts).strip()
    t_proc = time.time() - t1
    vram = get_vram_mb()
    return {
        "model": "faster-whisper large-v3 (CT2 int8, GPU) — alternative path",
        "load_sec": round(t_load, 2),
        "proc_sec": round(t_proc, 2),
        "vram_mb": round(vram, 1),
        "lang_detected": info.language,
        "lang_prob": round(info.language_probability, 3),
        "text": text,
    }


def main() -> int:
    audio_dur = audio_duration_sec(AUDIO)
    print(f"audio duration: {audio_dur:.2f}s\n")
    results = []

    for name, fn in [("pathumma_hf", bench_pathumma_hf), ("large_v3_ct2", bench_large_v3_ct2)]:
        print("=" * 64)
        print(f"BENCHMARK: {name}")
        print("=" * 64)
        try:
            r = fn()
        except Exception as exc:
            print(f"  ERROR: {type(exc).__name__}: {exc}")
            r = {"model": name, "error": f"{type(exc).__name__}: {exc}"}
        for k, v in r.items():
            if k == "text":
                print(f"  text:")
                for line in str(v).splitlines() or [str(v)]:
                    print(f"    {line[:200]}")
            else:
                print(f"  {k}: {v}")
        if "proc_sec" in r and r["proc_sec"] > 0:
            rtf = audio_dur / r["proc_sec"]
            print(f"  rtf: {rtf:.3f}  (proc={r['proc_sec']:.2f}s / audio={audio_dur:.2f}s)")
            r["rtf"] = round(rtf, 3)
        results.append(r)
        # Force release VRAM between runs
        reset_vram()
        gc.collect()
        import torch as _t
        _t.cuda.empty_cache()
        print()

    out = {"audio_sec": audio_dur, "results": results}
    Path("benchmark_results.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"\nresults saved to benchmark_results.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())