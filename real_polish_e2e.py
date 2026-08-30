"""End-to-end test with REAL MiniMax M3 API for polish.

Workflow:
  1. Transcribe Thai audio with Pathumma (or medium)
  2. Apply M3 polish via real API call
  3. Compare raw vs polished
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

# Load .env manually (since we're not in FastAPI's loader)
_env_file = Path(".env").read_text(encoding="utf-8")
for line in _env_file.splitlines():
    line = line.strip()
    if not line or line.startswith("#") or "=" not in line:
        continue
    k, v = line.split("=", 1)
    if k.startswith("MINIMAX_") or k.startswith("AUTOSU_MINIMAX_"):
        import os
        os.environ.setdefault(k, v)


def transcribe(model_dir: str, label: str) -> tuple[str, dict]:
    import soundfile as sf
    import torch
    from transformers import AutoProcessor, AutoModelForSpeechSeq2Seq

    t0 = time.time()
    processor = AutoProcessor.from_pretrained(model_dir)
    model = AutoModelForSpeechSeq2Seq.from_pretrained(
        model_dir, torch_dtype=torch.float16, low_cpu_mem_usage=True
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
            input_features, forced_decoder_ids=forced_ids,
            max_new_tokens=440, return_dict_in_generate=True,
        )
    torch.cuda.synchronize()
    t_asr = time.time() - t1

    text = processor.batch_decode(generated.sequences, skip_special_tokens=True)[0].strip()
    return text, {"load_sec": t_load, "asr_sec": t_asr}


def apply_m3_polish(text: str) -> tuple[str, dict]:
    """Apply the engine's real M3 polish (urllib path, no httpx)."""
    import os
    import urllib.request
    import urllib.error
    import re

    api_key = os.environ["MINIMAX_API_KEY"]
    base_url = os.environ.get("MINIMAX_BASE_URL", "https://api.minimax.io")
    model_name = os.environ.get("MINIMAX_MODEL", "MiniMax-M3")

    system_prompt = (
        "You are a subtitle spell-correction engine. "
        "Correct typos and obvious ASR (speech-to-text) errors only. "
        "Do not translate. Do not rewrite style. Do not change meaning. "
        "Do not add or remove lines. "
        "Do NOT think, do NOT reason, do NOT explain. "
        "Return strict JSON only (no markdown, no commentary, no <think> blocks): "
        '{"lines":[{"id":1,"text":"..."}]}. '
        "Preserve the exact id and order of every input line."
    )
    body = json.dumps({
        "model": model_name,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": json.dumps({
                "lines": [{"id": 1, "text": text}],
                "language_hint": "th",
            }, ensure_ascii=False)},
        ],
        "temperature": 0.15,
        "max_completion_tokens": 4096,
        "reasoning_effort": "low",
    }, ensure_ascii=False).encode("utf-8")

    req = urllib.request.Request(
        f"{base_url.rstrip('/')}/v1/chat/completions",
        data=body, method="POST",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
    )
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            raw = r.read().decode("utf-8", errors="ignore")
            http_status = r.status
    except urllib.error.HTTPError as e:
        return text, {"http_status": e.code, "error": str(e), "elapsed_sec": time.time() - t0}
    elapsed = time.time() - t0
    payload = json.loads(raw)
    content = payload.get("choices", [{}])[0].get("message", {}).get("content", "")
    usage = payload.get("usage", {})

    # Strip think blocks (engine does this)
    cleaned = re.sub(r"<think>.*?</think>", "", content, flags=re.IGNORECASE | re.DOTALL)
    cleaned = re.sub(r"<think>.*$", "", cleaned, flags=re.IGNORECASE | re.DOTALL)
    cleaned = cleaned.strip()
    if cleaned.startswith("```"):
        m = re.search(r"```(?:json)?\s*(.*?)\s*```", cleaned, flags=re.IGNORECASE | re.DOTALL)
        if m:
            cleaned = m.group(1).strip()

    # Extract lines
    try:
        obj = json.loads(cleaned)
        fixed = obj["lines"][0]["text"]
    except Exception:
        fixed = text  # fallback to original
    return fixed, {
        "http_status": http_status,
        "elapsed_sec": round(elapsed, 2),
        "model": model_name,
        "prompt_tokens": usage.get("prompt_tokens", 0),
        "completion_tokens": usage.get("completion_tokens", 0),
        "reasoning_tokens": usage.get("completion_tokens_details", {}).get("reasoning_tokens", 0),
        "cached_tokens": usage.get("prompt_tokens_details", {}).get("cached_tokens", 0),
        "raw_response_chars": len(content),
        "cleaned_response_chars": len(cleaned),
    }


def cer(a: str, b: str) -> float:
    if not a and not b: return 0.0
    n, m = len(a), len(b)
    dp = [[0]*(m+1) for _ in range(n+1)]
    for i in range(n+1): dp[i][0] = i
    for j in range(m+1): dp[0][j] = j
    for i in range(1, n+1):
        for j in range(1, m+1):
            c = 0 if a[i-1]==b[j-1] else 1
            dp[i][j] = min(dp[i-1][j]+1, dp[i][j-1]+1, dp[i-1][j-1]+c)
    return dp[n][m] / max(n, m, 1)


GT = (
    "สวัสดีครับ วันนี้เราจะมาทดสอบระบบถอดเสียงภาษาไทยกัน "
    "โดยใช้โมเดลปัญญาประดิษฐ์ที่พัฒนาขึ้นเพื่อภาษาไทยโดยเฉพาะ "
    "ซึ่งจะช่วยให้การถอดเสียงมีความแม่นยำสูง "
    "และรองรับคำศัพท์ภาษาไทยได้หลากหลาย "
    "ไม่ว่าจะเป็นภาษาพูดทั่วไป ภาษาทางการ หรือศัพท์เฉพาะทาง "
    "ระบบนี้สามารถทำงานได้บนเครื่องคอมพิวเตอร์สเปกทั่วไป "
    "และยังรองรับการประมวลผลแบบเรียลไทม์อีกด้วย"
)


# ─── Test 1: Pathumma raw + M3 polish ───
print("=" * 80)
print("TEST 1: Pathumma raw → M3 polish")
print("=" * 80)
import torch
torch.cuda.empty_cache()
raw_p, stats_p = transcribe("models/pathumma-src", "pathumma")
print(f"  load={stats_p['load_sec']:.2f}s  asr={stats_p['asr_sec']:.2f}s")
print(f"  raw ({len(raw_p)} chars):")
print(f"    {raw_p[:200]}{'...' if len(raw_p) > 200 else ''}")
print(f"  raw CER vs ground-truth: {cer(GT, raw_p):.4f}")

print()
print("  → Calling real MiniMax M3 for polish...")
fixed_p, polish_stats = apply_m3_polish(raw_p)
print(f"  polish response: HTTP {polish_stats.get('http_status')}")
print(f"  polish elapsed: {polish_stats.get('elapsed_sec')}s")
print(f"  polish tokens: prompt={polish_stats.get('prompt_tokens')} completion={polish_stats.get('completion_tokens')} reasoning={polish_stats.get('reasoning_tokens')} cached={polish_stats.get('cached_tokens')}")
print(f"  polish fixed ({len(fixed_p)} chars):")
print(f"    {fixed_p[:200]}{'...' if len(fixed_p) > 200 else ''}")
print(f"  fixed CER vs ground-truth: {cer(GT, fixed_p):.4f}")
print(f"  Δ CER: {cer(GT, raw_p) - cer(GT, fixed_p):+.4f}")

# ─── Test 2: Whisper medium raw + M3 polish (where polish makes a real difference) ───
print()
print("=" * 80)
print("TEST 2: Whisper medium raw → M3 polish (raw has ASR errors)")
print("=" * 80)
torch.cuda.empty_cache()
raw_m, stats_m = transcribe("models/whisper-medium-src", "medium")
print(f"  load={stats_m['load_sec']:.2f}s  asr={stats_m['asr_sec']:.2f}s")
print(f"  raw ({len(raw_m)} chars):")
print(f"    {raw_m[:200]}{'...' if len(raw_m) > 200 else ''}")
print(f"  raw CER vs ground-truth: {cer(GT, raw_m):.4f}")

print()
print("  → Calling real MiniMax M3 for polish...")
fixed_m, polish_stats_m = apply_m3_polish(raw_m)
print(f"  polish response: HTTP {polish_stats_m.get('http_status')}")
print(f"  polish elapsed: {polish_stats_m.get('elapsed_sec')}s")
print(f"  polish tokens: prompt={polish_stats_m.get('prompt_tokens')} completion={polish_stats_m.get('completion_tokens')} reasoning={polish_stats_m.get('reasoning_tokens')} cached={polish_stats_m.get('cached_tokens')}")
print(f"  polished ({len(fixed_m)} chars):")
print(f"    {fixed_m[:200]}{'...' if len(fixed_m) > 200 else ''}")
print(f"  fixed CER vs ground-truth: {cer(GT, fixed_m):.4f}")
print(f"  Δ CER: {cer(GT, raw_m) - cer(GT, fixed_m):+.4f}")

# ─── Test 3: Whisper small + M3 polish ───
print()
print("=" * 80)
print("TEST 3: Whisper small raw → M3 polish (more errors)")
print("=" * 80)
torch.cuda.empty_cache()
raw_s, stats_s = transcribe("models/whisper-small-src", "small")
print(f"  load={stats_s['load_sec']:.2f}s  asr={stats_s['asr_sec']:.2f}s")
print(f"  raw ({len(raw_s)} chars):")
print(f"    {raw_s[:200]}{'...' if len(raw_s) > 200 else ''}")
print(f"  raw CER vs ground-truth: {cer(GT, raw_s):.4f}")
print()
print("  → Calling real MiniMax M3 for polish...")
fixed_s, polish_stats_s = apply_m3_polish(raw_s)
print(f"  polish elapsed: {polish_stats_s.get('elapsed_sec')}s")
print(f"  polished:")
print(f"    {fixed_s[:200]}{'...' if len(fixed_s) > 200 else ''}")
print(f"  fixed CER vs ground-truth: {cer(GT, fixed_s):.4f}")
print(f"  Δ CER: {cer(GT, raw_s) - cer(GT, fixed_s):+.4f}")

# Save all results
out = {
    "ground_truth_chars": len(GT),
    "results": {
        "pathumma": {
            "raw_cer": cer(GT, raw_p), "polished_cer": cer(GT, fixed_p),
            "cer_improvement": cer(GT, raw_p) - cer(GT, fixed_p),
            "asr_sec": stats_p["asr_sec"], "polish_sec": polish_stats.get("elapsed_sec"),
        },
        "medium": {
            "raw": raw_m, "polished": fixed_m,
            "raw_cer": cer(GT, raw_m), "polished_cer": cer(GT, fixed_m),
            "cer_improvement": cer(GT, raw_m) - cer(GT, fixed_m),
            "asr_sec": stats_m["asr_sec"], "polish_sec": polish_stats_m.get("elapsed_sec"),
        },
        "small": {
            "raw": raw_s, "polished": fixed_s,
            "raw_cer": cer(GT, raw_s), "polished_cer": cer(GT, fixed_s),
            "cer_improvement": cer(GT, raw_s) - cer(GT, fixed_s),
            "asr_sec": stats_s["asr_sec"], "polish_sec": polish_stats_s.get("elapsed_sec"),
        },
    },
}
Path("benchmark_real_m3.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
print(f"\n[ok] saved → benchmark_real_m3.json")
print()
print("=" * 80)
print("FINAL SUMMARY (real M3 polish on GTX 1060 3GB)")
print("=" * 80)
print(f"{'Model':<10} {'Raw CER':>10} {'Polished CER':>14} {'Improvement':>13}")
print("-" * 80)
for m, r in out["results"].items():
    print(f"{m:<10} {r['raw_cer']:>10.4f} {r['polished_cer']:>14.4f} {r['cer_improvement']:>+13.4f}")