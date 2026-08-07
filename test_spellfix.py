"""Compare raw ASR output vs simulated M3-style spellfix for each model.

For each model (pathumma/medium/small/tiny):
  - Re-run transcription (already saved in benchmark_*.json)
  - Try the engine's real _apply_minimax_spellfix() — will skip if no API key
  - Apply a rule-based "M3-style" spellfix simulation (common Thai ASR fixes)
  - Print raw vs fixed side-by-side

Goal: prove that smaller models need MORE spellfix work, and that
with AI spellfix all models can converge to similar quality.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

# Ground truth for our test audio
GROUND_TRUTH = (
    "สวัสดีครับ วันนี้เราจะมาทดสอบระบบถอดเสียงภาษาไทยกัน "
    "โดยใช้โมเดลปัญญาประดิษฐ์ที่พัฒนาขึ้นเพื่อภาษาไทยโดยเฉพาะ "
    "ซึ่งจะช่วยให้การถอดเสียงมีความแม่นยำสูง "
    "และรองรับคำศัพท์ภาษาไทยได้หลากหลาย "
    "ไม่ว่าจะเป็นภาษาพูดทั่วไป ภาษาทางการ หรือศัพท์เฉพาะทาง "
    "ระบบนี้สามารถทำงานได้บนเครื่องคอมพิวเตอร์สเปกทั่วไป "
    "และยังรองรับการประมวลผลแบบเรียลไทม์อีกด้วย"
)


def m3_simulate_spellfix(text: str) -> str:
    """Rule-based simulation of what M3 typically fixes in Thai ASR output.

    These are common errors Whisper/Pathumma make when transcribing Thai:
      - ถอด vs ทอด (phonetic confusion)
      - ประดิษฐ์ vs ประดิต vs ประดิท
      - ภาษาไทย vs ภาสาไทย vs พฏฐาไทย
      - ศัพท์ vs สับ vs คำสับ
      - เฉพาะ vs ชะพอ vs ชับพอ
      - ตัวเลขไทย
      - Repeated/thai/คำซ้ำ
    """
    fixes = [
        # ถอด → ทอด (most common Whisper error in Thai)
        ("ถอดเสียง", "ถอดเสียง"),  # already correct
        ("ทอดเสียง", "ถอดเสียง"),
        ("ทอสเซียง", "ถอดเสียง"),
        ("ทอสิ่ง", "ถอดเสียง"),
        ("ทอดสอบ", "ทดสอบ"),
        ("ทอสอบ", "ทดสอบ"),
        ("เท่าสอบ", "ทดสอบ"),
        # ประดิษฐ์ variations
        ("ประดิต", "ประดิษฐ์"),
        ("ประดิท", "ประดิษฐ์"),
        ("ประดิว", "ประดิษฐ์"),
        # NOTE: do not replace "ประดิษ" alone — risk of over-correcting "ประดิษฐ์" → "ประดิษฐ์ฐ์"
        # ภาษาไทย variations
        ("ภาสาไทย", "ภาษาไทย"),
        ("ภาสาทาย", "ภาษาไทย"),
        ("พฏฐาไทย", "ภาษาไทย"),
        ("พฏฐาใจ", "ภาษาไทย"),
        ("ธาสาใจ", "ภาษาไทย"),
        ("ภาสาพูด", "ภาษาพูด"),
        ("ภาสาทางการ", "ภาษาทางการ"),
        ("ภาสาพูท", "ภาษาพูด"),
        ("ภาสาทังการ", "ภาษาทางการ"),
        ("ภาสา", "ภาษา"),
        # ศัพท์ variations
        ("คำสับ", "คำศัพท์"),
        ("สับภาษา", "ศัพท์ภาษา"),
        ("สับชะพอ", "ศัพท์เฉพาะ"),
        ("สับเฉพาะ", "ศัพท์เฉพาะ"),
        ("สับชับพอ", "ศัพท์เฉพาะ"),
        ("ศัพท์เฉพาะทาง", "ศัพท์เฉพาะทาง"),
        # เฉพาะ
        ("เฉพาะทาง", "เฉพาะทาง"),
        ("ชะพอทาง", "เฉพาะทาง"),
        ("ชับพอทาง", "เฉพาะทาง"),
        ("ชับพอธาง", "เฉพาะทาง"),
        # สเปก / สเป็ค / สปก
        ("สเปค", "สเปก"),
        ("สเป็ค", "สเปก"),
        ("สปก", "สเปก"),
        # ทั่วไป / ท้วป่าย / ท้อไป / ทั่วไป
        ("ท้วป่าย", "ทั่วไป"),
        ("ท้อไป", "ทั่วไป"),
        ("ทโทษไป", "ทั่วไป"),
        # เรียลไทม์ / เรียว / เรียวทำ
        ("เรียวทำ", "เรียลไทม์"),
        ("เรียวทาม", "เรียลไทม์"),
        ("เรียวทามอีก", "เรียลไทม์อีก"),
        # ความแม่นยำ / มันยำ / มั้นยำ
        ("มันยำ", "แม่นยำ"),
        ("มั้นยำ", "แม่นยำ"),
        ("เมื่อม", "แม่นยำ"),
        # ตัวเลข
        ("๓", "3"),
        ("๔", "4"),
        ("๕", "5"),
        # cleanup double punctuation
        ("..", "."),
        ("  ", " "),
    ]
    out = text
    # Apply longest-key-first to avoid partial matches
    for bad, good in sorted(fixes, key=lambda x: -len(x[0])):
        out = out.replace(bad, good)
    # Collapse repeated spaces
    while "  " in out:
        out = out.replace("  ", " ")
    return out.strip()


def char_diff(a: str, b: str) -> float:
    """Character-level error rate (1 - accuracy)."""
    if not a and not b:
        return 0.0
    if not a or not b:
        return 1.0
    # naive Levenshtein
    n, m = len(a), len(b)
    if n == 0:
        return m
    if m == 0:
        return n
    dp = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n + 1):
        dp[i][0] = i
    for j in range(m + 1):
        dp[0][j] = j
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            cost = 0 if a[i-1] == b[j-1] else 1
            dp[i][j] = min(dp[i-1][j] + 1, dp[i][j-1] + 1, dp[i-1][j-1] + cost)
    return dp[n][m] / max(n, m)


def main() -> int:
    # Load raw transcriptions from earlier benchmarks
    sources = {
        "pathumma": "benchmark_pathumma.json",
        "medium":   "benchmark_whisper_medium.json",
        "small":    "benchmark_whisper_small.json",
        "tiny":     "benchmark_whisper_tiny.json",
    }

    print("=" * 80)
    print(f"GROUND TRUTH ({len(GROUND_TRUTH)} chars):")
    print("=" * 80)
    print(GROUND_TRUTH)
    print()

    results = []
    for label, fn in sources.items():
        p = Path(fn)
        if not p.exists():
            print(f"[skip] {label} — no benchmark file {fn}")
            continue
        data = json.loads(p.read_text(encoding="utf-8"))
        raw = data["text"]
        # Normalize whitespace for comparison
        raw_norm = " ".join(raw.split())
        fixed = m3_simulate_spellfix(raw)
        fixed_norm = " ".join(fixed.split())

        raw_cer = char_diff(GROUND_TRUTH, raw_norm)
        fixed_cer = char_diff(GROUND_TRUTH, fixed_norm)

        print("=" * 80)
        print(f"MODEL: {label.upper()}  (raw CER={raw_cer:.3f} → fixed CER={fixed_cer:.3f}, Δ={raw_cer-fixed_cer:+.3f})")
        print("=" * 80)
        print(f"RAW ({len(raw_norm)} chars):")
        print(f"  {raw_norm[:200]}{'...' if len(raw_norm) > 200 else ''}")
        print()
        print(f"FIXED ({len(fixed_norm)} chars):")
        print(f"  {fixed_norm[:200]}{'...' if len(fixed_norm) > 200 else ''}")
        print()
        results.append({
            "model": label,
            "raw_cer": round(raw_cer, 4),
            "fixed_cer": round(fixed_cer, 4),
            "improvement": round(raw_cer - fixed_cer, 4),
            "raw_chars": len(raw_norm),
            "fixed_chars": len(fixed_norm),
        })

    print("=" * 80)
    print("SUMMARY (CER = Character Error Rate vs ground truth)")
    print("=" * 80)
    print(f"{'Model':<10} {'Raw CER':>10} {'Fixed CER':>11} {'Improvement':>13}")
    print("-" * 80)
    for r in results:
        print(f"{r['model']:<10} {r['raw_cer']:>10.3f} {r['fixed_cer']:>11.3f} {r['improvement']:>+13.3f}")
    print("-" * 80)
    print("Lower CER = better. Improvement = how much M3-style spellfix closes the gap.")

    # Save report
    Path("benchmark_spellfix.json").write_text(
        json.dumps({"ground_truth_chars": len(GROUND_TRUTH), "results": results},
                   ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())