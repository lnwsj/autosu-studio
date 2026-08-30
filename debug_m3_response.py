"""Debug: see what M3 actually returns."""
import sys, os, json, re
sys.stdout.reconfigure(encoding="utf-8")
os.environ["MINIMAX_API_KEY"] = "sk-cp-QlfMqBcaQOleK-cA3hIt_HXYkpVAcZwalp26kFoMaLP4S3MUQ7r6iT5NjnLX3vNQ4dGKhe38riL3J0Rbg84hDL-4k_OH4-iXbRBytDY7h48JOEv47gHGPrU"
import urllib.request

# Input with clear ASR errors that need fixing
text = "สวัสดีครับ วันนี้เราจะมาทอดสอบระบบทอสเซียงพฏฐาไทยการ โดยใช้โมเดลปัญญาประดิตที่พัฒนาขึ้นเพื่อภาษาไทยเดินชะพอ"
body = json.dumps({
    "model": "MiniMax-M3",
    "messages": [
        {"role": "system", "content": "You are a Thai subtitle spell-fixer. Fix ASR errors only. Return JSON: {\"lines\":[{\"id\":1,\"text\":\"corrected\"}]}. Do not think, do not reason, just output JSON."},
        {"role": "user", "content": json.dumps({"lines": [{"id":1, "text": text}]}, ensure_ascii=False)},
    ],
    "temperature": 0.0,
    "max_completion_tokens": 4096,
    "reasoning_effort": "low",
}, ensure_ascii=False).encode("utf-8")

req = urllib.request.Request(
    "https://api.minimax.io/v1/chat/completions",
    data=body, method="POST",
    headers={"Authorization": f"Bearer {os.environ['MINIMAX_API_KEY']}", "Content-Type": "application/json"},
)
with urllib.request.urlopen(req, timeout=60) as r:
    data = json.loads(r.read().decode("utf-8"))

content = data["choices"][0]["message"]["content"]
usage = data.get("usage", {})

print("=" * 70)
print("Raw content (first 800 chars):")
print("=" * 70)
print(content[:800])
print()
print("=" * 70)
print(f"Usage: {json.dumps(usage, indent=2)}")
print("=" * 70)
print(f"Content length: {len(content)} chars")
print(f"Has <think>: {'<think>' in content}")
print(f"Has </think>: {'</think>' in content}")
print(f"Has ```: {'```' in content}")
print(f"Has corrected text 'ทดสอบ': {'ทดสอบ' in content}")
print(f"Has corrected text 'ถอดเสียง': {'ถอดเสียง' in content}")
print()

# Test the regex from the engine
import re
cleaned = re.sub(r"<think>.*?</think>", "", content, flags=re.IGNORECASE | re.DOTALL)
cleaned = re.sub(r"<think>.*$", "", cleaned, flags=re.IGNORECASE | re.DOTALL)
cleaned = cleaned.strip()
print("=" * 70)
print("After stripping think block:")
print("=" * 70)
print(repr(cleaned[:200]))
print()
print(f"Can parse as JSON: ", end="")
try:
    obj = json.loads(cleaned)
    print("YES")
    print(f"  id: {obj['lines'][0]['id']}")
    print(f"  text: {obj['lines'][0]['text']}")
except Exception as e:
    print(f"NO - {type(e).__name__}: {e}")