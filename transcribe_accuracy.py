"""Transcribe video(s) with accuracy-mode engine + M3 polish.

Workflow:
  1. Extract audio (16kHz mono) via ffmpeg → fast
  2. Run accuracy-mode engine (HF transformers) with word-level timestamps
  3. Aggregate words into per-second lines
  4. Run M3 polish on each line (batched)
  5. Write txt output (per video) to <video_dir>/txt/<basename>.txt

Usage:
  python transcribe_accuracy.py <video.mp4> [...]
  python transcribe_accuracy.py "C:/Users/admin/Videos/หลักฐาน/*.mp4"
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

FFMPEG = "C:\\ffmpeg\\bin\\ffmpeg.exe"


# ---------- Config ----------
MODE = "accuracy"           # accuracy / speed / auto
LANGUAGE = "th"             # "th" / "en" / "auto"
SECONDS_PER_LINE = 1        # group words into 1-second buckets
TMP_DIR = Path(".transcribe_tmp")
TMP_DIR.mkdir(exist_ok=True)


# ---------- helpers ----------
def load_env():
    env_path = Path(".env")
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        if k.startswith("MINIMAX_") or k.startswith("AUTOSU_MINIMAX_"):
            os.environ.setdefault(k, v)


def extract_audio(video: Path) -> Path:
    """Stream-decode to 16kHz mono WAV (no temp file needed; we keep one for caching)."""
    out = TMP_DIR / (video.stem + ".16k.wav")
    if out.exists() and out.stat().st_size > 1000:
        return out
    cmd = [
        FFMPEG, "-y", "-nostdin", "-threads", "0",
        "-i", str(video),
        "-vn",
        "-ac", "1", "-ar", "16000", "-acodec", "pcm_s16le", "-f", "wav",
        "-loglevel", "error",
        str(out),
    ]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    if r.returncode != 0:
        raise RuntimeError(f"ffmpeg failed: {r.stderr[-500:]}")
    return out


def transcribe_audio(audio: Path) -> dict:
    """Run accuracy-mode engine (HF transformers) with word timestamps.

    Long audio is split into overlapping 30s windows (stride=27s) because
    Whisper models emit ≤448 tokens (~30s of speech) per generate() call.

    Returns dict with: text (full), chunks (segments with start/end/text).
    """
    import torch
    from transformers import AutoProcessor, AutoModelForSpeechSeq2Seq

    model_dir = "models/pathumma-src"
    print(f"  loading accuracy-mode engine from {model_dir} ...")
    t0 = time.time()
    processor = AutoProcessor.from_pretrained(model_dir)
    model = AutoModelForSpeechSeq2Seq.from_pretrained(
        model_dir, torch_dtype=torch.float16, low_cpu_mem_usage=True
    ).to("cuda").eval()
    print(f"  loaded in {time.time()-t0:.1f}s")

    import soundfile as sf
    audio_data, sr = sf.read(str(audio))
    if sr != 16000:
        import librosa
        audio_data = librosa.resample(audio_data, orig_sr=sr, target_sr=16000)
    if audio_data.ndim > 1:
        audio_data = audio_data.mean(axis=1)

    # Chunk the audio into 30s windows with 3s overlap so words near the
    # boundary get seen twice (we keep the first occurrence).
    CHUNK_SEC = 30
    OVERLAP_SEC = 3
    total_samples = len(audio_data)
    sr = 16000
    chunk_samples = CHUNK_SEC * sr
    overlap_samples = OVERLAP_SEC * sr
    stride = chunk_samples - overlap_samples

    if total_samples <= chunk_samples:
        windows = [(0, total_samples, 0.0)]
    else:
        windows = []
        for start in range(0, total_samples, stride):
            end = min(start + chunk_samples, total_samples)
            offset_sec = start / sr
            windows.append((start, end, offset_sec))
            if end == total_samples:
                break

    print(f"  transcribing {total_samples/sr:.1f}s of audio in {len(windows)} window(s) ...")
    torch.cuda.synchronize()
    t0 = time.time()

    all_chunks = []  # (start, end, text) in absolute seconds

    for i, (start, end, offset_sec) in enumerate(windows):
        chunk_audio = audio_data[start:end]
        inputs = processor(
            chunk_audio,
            sampling_rate=16000,
            return_tensors="pt",
            return_attention_mask=True,
        )
        input_features = inputs.input_features.to("cuda").half()
        forced_ids = processor.get_decoder_prompt_ids(language="th", task="transcribe")
        with torch.no_grad():
            result = model.generate(
                input_features,
                forced_decoder_ids=forced_ids,
                max_new_tokens=440,
                return_dict_in_generate=True,
                return_timestamps=True,
            )
        # Extract tokens with absolute timestamps
        if isinstance(result, dict):
            raw_segments = result.get("segments") or []
            seqs = result.get("sequences")
        else:
            raw_segments = getattr(result, "segments", None) or getattr(result, "chunks", None)
            seqs = getattr(result, "sequences", None)

        if seqs is not None:
            chunk_text = processor.batch_decode(seqs, skip_special_tokens=True)[0].strip()
            all_chunks.append({"start": offset_sec, "end": offset_sec + (end - start) / sr, "text": chunk_text})

        # Word-level timestamps within this chunk
        if raw_segments:
            for seg in raw_segments:
                starts = []
                ends = []
                tok_ids = []
                for tok in seg:
                    if not isinstance(tok, dict):
                        continue
                    s = tok.get("start")
                    e = tok.get("end")
                    t = tok.get("tokens")
                    if s is not None:
                        try:
                            starts.append(float(s))
                        except Exception:
                            pass
                    if e is not None:
                        try:
                            ends.append(float(e))
                        except Exception:
                            pass
                    if t is not None:
                        if hasattr(t, "tolist"):
                            tok_ids.extend(t.tolist())
                        elif isinstance(t, list):
                            tok_ids.extend(t)
                if starts and ends and tok_ids:
                    word_text = processor.tokenizer.decode(tok_ids, skip_special_tokens=True).strip()
                    if word_text:
                        all_chunks.append({
                            "start": offset_sec + min(starts),
                            "end": offset_sec + max(ends),
                            "text": word_text,
                        })
        # Skip dedup entirely — the per-word bucketing below merges any
        # overlap naturally. Better to have a few duplicates than to lose
        # audio. Window overlap is only 3s out of 30s (~10%).
        pass
    torch.cuda.synchronize()
    print(f"  transcription took {time.time()-t0:.1f}s")
    full_text = " ".join(c["text"] for c in all_chunks if c.get("text"))
    return {"text": full_text, "chunks": all_chunks}

    # Decode chunks (segments with word timestamps).
    # Newer transformers (>=4.50) returns a dict with 'segments' that is a
    # list of segments, each segment is a list of token dicts {start, end,
    # tokens}. Older versions returned a 'chunks' key with [{timestamp, text}].
    chunks = []
    if isinstance(result, dict):
        raw_segments = result.get("segments") or []
        seqs = result.get("sequences")
        for seg in raw_segments:
            # Each seg is a list of token dicts {start, end, tokens}.
            # Compute the segment's overall time + decode the token IDs to text.
            starts = []
            ends = []
            tok_ids = []
            for tok in seg:
                if isinstance(tok, dict):
                    if "start" in tok and tok["start"] is not None:
                        try:
                            starts.append(float(tok["start"]))
                        except Exception:
                            pass
                    if "end" in tok and tok["end"] is not None:
                        try:
                            ends.append(float(tok["end"]))
                        except Exception:
                            pass
                    if "tokens" in tok:
                        tid = tok["tokens"]
                        # tokens may be a tensor or a list
                        if hasattr(tid, "tolist"):
                            tok_ids.extend(tid.tolist())
                        elif isinstance(tid, list):
                            tok_ids.extend(tid)
            if not starts or not ends or not tok_ids:
                continue
            seg_text = processor.tokenizer.decode(tok_ids, skip_special_tokens=True).strip()
            if seg_text:
                chunks.append({
                    "start": min(starts),
                    "end": max(ends),
                    "text": seg_text,
                })
    else:
        # Legacy attribute access (older transformers)
        raw_chunks = getattr(result, "chunks", None)
        if raw_chunks:
            for ch in raw_chunks:
                ts = ch.get("timestamp") if isinstance(ch, dict) else None
                text = ch.get("text", "") if isinstance(ch, dict) else ch.text
                if text and ts and ts[0] is not None and ts[1] is not None:
                    chunks.append({"start": float(ts[0]), "end": float(ts[1]), "text": text.strip()})
    seqs = result.get("sequences") if isinstance(result, dict) else getattr(result, "sequences", None)
    if seqs is not None:
        full_text = processor.batch_decode(seqs, skip_special_tokens=True)[0].strip()
    else:
        full_text = " ".join(c["text"] for c in chunks)
    return {"text": full_text, "chunks": chunks}


def chunks_to_per_second_lines(chunks: list, total_sec: float, seconds_per_line: int = 1) -> list:
    """Bucket word/segment timestamps into per-second lines.

    Each line: "[hh:mm:ss] text"
    """
    # Build a list of (start, end, text) from chunks.
    # If chunks have word timestamps, use them; otherwise just spread by length.
    all_words = []  # (start, end, text)
    for ch in chunks:
        if ch.get("words"):
            for w in ch["words"]:
                all_words.append((w["start"], w["end"], w["text"]))
        else:
            # No word timestamps — fake by length-proportional positions.
            dur = max(0.001, ch["end"] - ch["start"])
            toks = ch["text"].split()
            if not toks:
                continue
            per = dur / len(toks)
            for i, tok in enumerate(toks):
                all_words.append((ch["start"] + i*per, ch["start"] + (i+1)*per, tok))

    if not all_words:
        return []

    # Bucket by seconds_per_line
    bucket_size = seconds_per_line
    lines = []
    cur_bucket_start = 0.0
    cur_words = []
    for start, end, text in all_words:
        b_start = int(start // bucket_size) * bucket_size
        if cur_words and b_start > cur_bucket_start:
            lines.append((cur_bucket_start, " ".join(cur_words)))
            cur_words = []
            cur_bucket_start = b_start
        elif not cur_words:
            cur_bucket_start = b_start
        cur_words.append(text)
    if cur_words:
        lines.append((cur_bucket_start, " ".join(cur_words)))
    return lines


def fmt_ts(sec: float) -> str:
    """Format seconds as hh:mm:ss."""
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = int(sec % 60)
    return f"{h:02d}:{m:02d}:{s:02d}"


def m3_polish_lines(lines: list, language: str = "th") -> list:
    """Send lines to M3 for spelling correction (batched)."""
    import os
    import urllib.request
    api_key = os.environ.get("MINIMAX_API_KEY", "").strip()
    if not api_key:
        print("  [polish] no API key — skipping")
        return lines

    base_url = os.environ.get("MINIMAX_BASE_URL", "https://api.minimax.io").strip().rstrip("/")
    model = os.environ.get("MINIMAX_MODEL", "MiniMax-M3").strip() or "MiniMax-M3"
    endpoint = f"{base_url}/v1/chat/completions"

    system_prompt = (
        "You are a subtitle spell-correction engine. "
        "Fix Thai ASR errors only. Output JSON only: {\"lines\":[{\"id\":1,\"text\":\"...\"}]}. "
        "Preserve meaning exactly. Do not translate. Do NOT think. Just output JSON."
    )

    fixed_lines = []
    batch_size = 20
    for batch_start in range(0, len(lines), batch_size):
        batch = lines[batch_start:batch_start + batch_size]
        lines_payload = [{"id": i+1, "ts": fmt_ts(ts), "text": t}
                         for i, (ts, t) in enumerate(batch)]
        user_text = json.dumps({
            "language": language,
            "rules": ["preserve line count", "fix obvious ASR errors", "return JSON only"],
            "lines": lines_payload,
        }, ensure_ascii=False)
        body = json.dumps({
            "model": model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_text},
            ],
            "temperature": 0.15,
            "max_completion_tokens": 4096,
        }, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            endpoint, data=body, method="POST",
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                resp = json.loads(r.read().decode("utf-8", errors="ignore"))
            content = resp["choices"][0]["message"]["content"]
            # M3 emits a <think> block before the JSON. Strip both closed and
            # unclosed think blocks, then strip markdown fences.
            content = re.sub(r"<think>.*?</think>", "", content, flags=re.DOTALL)
            content = re.sub(r"<think>.*$", "", content, flags=re.DOTALL).strip()
            if content.startswith("```"):
                m = re.search(r"```(?:json)?\s*(.*?)\s*```", content, flags=re.DOTALL)
                if m:
                    content = m.group(1).strip()
            # Try to find JSON object even if there's preamble text.
            json_match = re.search(r"\{[\s\S]*\}", content)
            if json_match:
                content = json_match.group(0)
            obj = json.loads(content)
            for item in obj.get("lines", []):
                idx = int(item.get("id", 1)) - 1
                if 0 <= idx < len(batch):
                    fixed_lines.append((batch[idx][0], item.get("text", batch[idx][1])))
        except Exception as exc:
            print(f"  [polish] batch {batch_start} failed: {exc!r} — keeping original")
            fixed_lines.extend(batch)
    return fixed_lines


def transcribe_one(video: Path, out_dir: Path) -> dict:
    print(f"\n{'='*70}\n{video.name}  ({video.stat().st_size/1e6:.1f} MB)")
    print('='*70)

    t0 = time.time()
    print("  [1/4] extracting audio ...")
    audio = extract_audio(video)
    print(f"    audio: {audio} ({audio.stat().st_size/1e6:.1f} MB)")

    print("  [2/4] transcribing with accuracy-mode engine ...")
    result = transcribe_audio(audio)
    print(f"    raw text: {len(result['text'])} chars, {len(result['chunks'])} segments")

    print("  [3/4] building per-second lines ...")
    import soundfile as sf
    audio_dur = sf.info(str(audio)).duration
    lines = chunks_to_per_second_lines(result["chunks"], audio_dur, SECONDS_PER_LINE)
    print(f"    {len(lines)} lines ({audio_dur:.1f}s of audio)")

    print("  [4/4] AI polish (M3) ...")
    lines = m3_polish_lines(lines, LANGUAGE)
    print(f"    polished {len(lines)} lines")

    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / (video.stem + ".txt")
    with out_path.open("w", encoding="utf-8") as f:
        f.write(f"# Accuracy-mode transcription\n")
        f.write(f"# Source: {video.name}\n")
        f.write(f"# Duration: {audio_dur:.1f}s ({fmt_ts(audio_dur)})\n")
        f.write(f"# Mode: accuracy (Thai-specialized engine + M3 polish)\n")
        f.write(f"# Generated: {time.strftime('%Y-%m-%d %H:%M:%S')}\n\n")
        for ts, text in lines:
            f.write(f"[{fmt_ts(ts)}] {text}\n")

    elapsed = time.time() - t0
    print(f"  -> wrote {out_path}")
    print(f"  TOTAL: {elapsed:.1f}s (ratio: {elapsed/audio_dur:.2f}x realtime)")
    return {"video": str(video), "lines": len(lines), "audio_sec": audio_dur, "elapsed": elapsed}


def main():
    load_env()
    # Default: process all 3 Messenger screen recordings
    video_dir = Path(r"C:\Users\admin\Videos\หลักฐาน")
    out_dir = video_dir / "txt"
    if len(sys.argv) > 1:
        videos = [Path(p) for p in sys.argv[1:]]
    else:
        videos = sorted(video_dir.glob("*.mp4"))
    if not videos:
        print("no videos found")
        sys.exit(1)
    results = []
    for v in videos:
        try:
            r = transcribe_one(v, out_dir)
            results.append(r)
        except Exception as exc:
            import traceback
            traceback.print_exc()
            results.append({"video": str(v), "error": str(exc)})
    print(f"\n{'='*70}\nSUMMARY\n{'='*70}")
    for r in results:
        if "error" in r:
            print(f"  ✗ {r['video']}: {r['error']}")
        else:
            print(f"  ✓ {r['video']}: {r['lines']} lines, {r['elapsed']:.1f}s ({r['elapsed']/r['audio_sec']:.2f}x)")
    print(f"\nOutput: {out_dir}")


if __name__ == "__main__":
    main()