"""Single-model benchmark. Run separately for each model to get clean VRAM."""
from __future__ import annotations

import argparse
import gc
import json
import sys
import time
import wave
from pathlib import Path

import torch

sys.stdout.reconfigure(encoding="utf-8")
sys.stderr.reconfigure(encoding="utf-8")


def audio_duration_sec(path: Path) -> float:
    with wave.open(str(path), "rb") as w:
        return w.getnframes() / w.getframerate()


def bench_pathumma() -> dict:
    from transformers import AutoProcessor, AutoModelForSpeechSeq2Seq
    import soundfile as sf

    if torch.cuda.is_available():
        torch.cuda.empty_cache()
        torch.cuda.reset_peak_memory_stats()

    t0 = time.time()
    processor = AutoProcessor.from_pretrained("models/pathumma-src")
    model = AutoModelForSpeechSeq2Seq.from_pretrained(
        "models/pathumma-src",
        torch_dtype=torch.float16,
        low_cpu_mem_usage=True,
    ).to("cuda").eval()
    t_load = time.time() - t0

    audio, sr = sf.read("samples/thai_sample.wav")
    if sr != 16000:
        import librosa
        audio = librosa.resample(audio, orig_sr=sr, target_sr=16000)
    if audio.ndim > 1:
        audio = audio.mean(axis=1)

    inputs = processor(audio, sampling_rate=16000, return_tensors="pt", return_attention_mask=True)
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

    text = processor.batch_decode(generated.sequences, skip_special_tokens=True)[0].strip()
    vram_mb = torch.cuda.max_memory_allocated() / (1024 * 1024) if torch.cuda.is_available() else 0
    return {
        "model": "Pathumma (HF transformers fp16, GPU)",
        "load_sec": round(t_load, 2),
        "proc_sec": round(t_proc, 2),
        "vram_mb": round(vram_mb, 1),
        "text": text,
    }


def bench_large_v3_ct2() -> dict:
    from faster_whisper import WhisperModel

    if torch.cuda.is_available():
        torch.cuda.empty_cache()
        torch.cuda.reset_peak_memory_stats()

    t0 = time.time()
    m = WhisperModel(
        str(Path("models/whisper-large-v3-ct2").resolve()),
        device="cuda",
        device_index=0,
        compute_type="int8",
    )
    t_load = time.time() - t0

    torch.cuda.synchronize() if torch.cuda.is_available() else None
    t1 = time.time()
    segments, info = m.transcribe(
        "samples/thai_sample.wav",
        language="th",
        beam_size=5,
        vad_filter=True,
    )
    text_parts = [seg.text for seg in segments]
    text = "".join(text_parts).strip()
    t_proc = time.time() - t1

    vram_mb = torch.cuda.max_memory_allocated() / (1024 * 1024) if torch.cuda.is_available() else 0
    return {
        "model": "faster-whisper large-v3 (CT2 int8, GPU)",
        "load_sec": round(t_load, 2),
        "proc_sec": round(t_proc, 2),
        "vram_mb": round(vram_mb, 1),
        "lang_detected": info.language,
        "lang_prob": round(info.language_probability, 3),
        "text": text,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("which", choices=["pathumma", "large_v3"])
    args = parser.parse_args()

    audio_dur = audio_duration_sec(Path("samples/thai_sample.wav"))
    fn = bench_pathumma if args.which == "pathumma" else bench_large_v3_ct2
    r = fn()
    r["audio_sec"] = audio_dur
    if r["proc_sec"] > 0:
        r["rtf"] = round(audio_dur / r["proc_sec"], 4)

    print(json.dumps(r, ensure_ascii=False, indent=2))
    out_file = Path(f"benchmark_{args.which}.json")
    out_file.write_text(json.dumps(r, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())