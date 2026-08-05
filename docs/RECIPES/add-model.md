# 🍳 Recipe: Add a New ASR Model

> **Goal:** Add a new speech recognition model to the whitelist so users can select it.
> **Time:** 30-60 minutes (depending on model)
> **Audience:** Developers

---

## 📋 Prerequisites

- [ ] Access to VPS (for testing with real VRAM)
- [ ] HuggingFace account (for most models)
- [ ] Model is compatible with HF transformers OR faster-whisper
- [ ] VRAM budget: 6 GB total (check current usage with `nvidia-smi`)

---

## 🎯 When to use this recipe

Use this recipe when:
- ✅ A new open-source ASR model is released
- ✅ User requests support for a specific language
- ✅ A faster/smaller variant of an existing model becomes available

Don't use this recipe for:
- ❌ Closed-source APIs (Whisper API, Google Speech) — different flow
- ❌ Modifying an existing model — just edit the config
- ❌ Adding a new TTS model — separate recipe (not in scope yet)

---

## 📊 Step 1: Research the model

### Questions to answer

1. **Where is it hosted?** (HuggingFace, GitHub releases, custom URL)
2. **What's the format?** (safetensors, PyTorch, CTranslate2, GGML)
3. **What inference library?** (transformers, faster-whisper, custom)
4. **What VRAM does it need?** (run on a test machine)
5. **What languages does it support?**
6. **What CER/WER on a benchmark?**

### How to research

```bash
# HuggingFace
# Visit https://huggingface.co/models?pipeline_feature=automatic-speech-recognition
# Or search: "thai asr", "japanese asr", etc.

# Check the model card (README on HF)
# - Architecture
# - Training data
# - Benchmarks
# - Sample code
```

### Document the findings

Before proceeding, note down:

```
Model name:  _______________
HF repo:     _______________
Format:      ☐ safetensors  ☐ PyTorch  ☐ CTranslate2  ☐ Other
Library:     ☐ transformers  ☐ faster-whisper  ☐ Other
VRAM:        _______ MB
Languages:   _______________
License:     _______________
```

---

## 💻 Step 2: Add to whitelist

### Open the model whitelist

File: `app/core/autosu_settings.py`

```python
# Find this block (search for "ASR_STANDARD_MODELS")
ASR_STANDARD_MODELS = (
    "tiny", "base", "small", "medium", "large", "large-v2", "large-v3",
)
ASR_THAI_MODELS = (
    "Thaweewat/whisper-th-medium-ct2",
    "Thaweewat/whisper-th-small-ct2",
    "Thaweewat/whisper-th-tiny-ct2",
    "biodatlab/whisper-th-medium-ct2",
    "biodatlab/whisper-th-small-ct2",
    "biodatlab/whisper-th-tiny-ct2",
    "nectec/Pathumma-asr-large-v3",
    "nectec/Pathumma-asr-medium-v3",
    # ADD YOUR MODEL HERE
)
```

### Add the model

```python
ASR_THAI_MODELS = (
    # ... existing models
    "your-org/your-model-name",  # <-- Add this line
)

# Don't forget:
ASR_MODELS_SET = frozenset(ASR_STANDARD_MODELS + ASR_THAI_MODELS)

# For CTranslate2 (faster-whisper compatible) models:
AUTOSU_ASR_CT2_COMPATIBLE = frozenset([
    "Thaweewat/whisper-th-medium-ct2",
    "biodatlab/whisper-th-medium-ct2",
    "your-org/your-ct2-model",  # <-- if applicable
])
```

### Update the `from_dict` pattern (CRITICAL)

```python
# In from_dict() method:
_raw_model = str(data.get("model_name") or "large-v3").strip() or "large-v3"
if _raw_model in ASR_MODELS_SET:  # exact match (HF case-sensitive)
    model = _raw_model
else:
    model_lower = _raw_model.lower()
    if model_lower in ASR_MODELS_SET:  # case-insensitive for standard
        model = model_lower
    else:
        model = "large-v3"  # fallback
```

> **Why this matters:** HuggingFace model names are case-sensitive (`Thaweewat/...` not `thaweewat/...`). The above pattern preserves HF case for Thai models but normalizes for standard Whisper.

---

## 🔧 Step 3: Implement loader (if needed)

### Case A: HF transformers-compatible

If your model uses standard HF transformers (`AutoModelForSpeechSeq2Seq` or `AutoModelForCausalLM`), no new loader needed. Just whitelist and test.

### Case B: faster-whisper (CTranslate2)

If your model is in CTranslate2 format:

```python
# In app/core/autosu_engine.py, find _extract_cues_whisper()
# It should auto-detect based on AUTOSU_ASR_CT2_COMPATIBLE

# Verify by adding debug log:
log(f"[ASR] model={model} in CT2 set: {model in AUTOSU_ASR_CT2_COMPATIBLE}")
```

### Case C: Custom library (e.g., llama.cpp, NeMo)

You need a new `_extract_cues_<library>()` function:

```python
# app/core/autosu_engine.py
def _extract_cues_custom(
    audio_path: str,
    model_name: str,
    settings: AutoSuSettings,
    log: Callable[[str], None]
) -> tuple[list[Cue], str]:
    """Extract cues using custom library."""
    try:
        from your_custom_lib import load_model, transcribe
    except ImportError:
        return [], "your_custom_lib not installed (pip install your_custom_lib)"
    
    # Load model
    model = load_model(model_name, settings, log)
    
    # Transcribe
    result = transcribe(model, audio_path, settings)
    
    # Convert to Cue list (same as whisper output)
    cues = []
    for seg in result["segments"]:
        cues.append(Cue(
            start=seg["start"],
            end=seg["end"],
            text=seg["text"].strip(),
        ))
    
    return cues, ""  # empty error = success
```

### Update dispatcher

```python
# In autosu_engine.py, find the dispatcher (likely in run_autosu_on_outputs)
def _extract_cues(audio_path, model_name, settings, log):
    if model_name in AUTOSU_ASR_CT2_COMPATIBLE:
        return _extract_cues_whisper(audio_path, model_name, settings, log)
    elif model_name in AUTOSU_THAI_HF:
        return _extract_cues_pathumma(audio_path, model_name, settings, log)
    elif model_name == "your-custom-model":
        return _extract_cues_custom(audio_path, model_name, settings, log)  # <-- add
    else:
        return _extract_cues_whisper(audio_path, model_name, settings, log)
```

---

## 🧪 Step 4: Test

### Local test (no GPU)

```bash
# In your dev environment (CPU only):
cd /workspace/autosu-studio
python -c "
from app.core.autosu_engine import _extract_cues
from app.core.autosu_settings import AutoSuSettings, ASR_THAI_MODELS

# Verify model is in whitelist
assert 'your-org/your-model' in ASR_THAI_MODELS
print('✓ Model in whitelist')

# Test load (CPU mode)
import os
os.environ['CUDA_VISIBLE_DEVICES'] = ''  # force CPU
settings = AutoSuSettings.from_dict({'model_name': 'your-org/your-model'})
cues, err = _extract_cues('/tmp/test_audio.wav', 'your-org/your-model', settings, print)
assert not err, f'Error: {err}'
print(f'✓ Got {len(cues)} cues')
"
```

### Real test (on VPS with GPU)

```bash
# 1. Deploy new code
rsync -avz app/ sj88@157.85.107.40:/opt/autosu-studio/app/

# 2. Restart
ssh sj88@157.85.107.40 "echo 'BsNmc0\$TSt\$e' | sudo -S systemctl restart autosu-studio.service"

# 3. Submit test job via UI
# - Use a 10-30s video with the target language
# - Select the new model
# - Wait for done

# 4. Verify
mysql -h 62.84.178.0 -u autosu -p autosu -e "
  SELECT id, status, error, output_paths
  FROM jobs
  WHERE model_name = 'your-org/your-model'  -- if you store this
  ORDER BY created_at DESC LIMIT 1;
"
```

### Benchmark (optional but recommended)

```python
# scripts/benchmark_model.py
import time
from app.core.autosu_engine import _extract_cues
from app.core.autosu_settings import AutoSuSettings

def benchmark(model_name, audio_paths):
    settings = AutoSuSettings.from_dict({'model_name': model_name})
    total_audio = 0
    total_proc = 0
    
    for audio in audio_paths:
        start = time.time()
        cues, err = _extract_cues(audio, model_name, settings, print)
        proc = time.time() - start
        # Get audio duration
        import soundfile as sf
        data, sr = sf.read(audio)
        audio_dur = len(data) / sr
        
        total_audio += audio_dur
        total_proc += proc
        print(f"{audio}: {audio_dur:.1f}s audio → {proc:.1f}s proc (RTF={proc/audio_dur:.2f})")
    
    print(f"\nTotal: {total_audio:.1f}s audio → {total_proc:.1f}s proc (RTF={total_proc/total_audio:.2f})")

benchmark('your-org/your-model', [
    '/tmp/test1.wav',
    '/tmp/test2.wav',
    '/tmp/test3.wav',
    '/tmp/test4.wav',
])
```

### Document VRAM

```bash
# On VPS during a job:
nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits
# Note the peak. Add to docs/PERFORMANCE.md or as comment in code.
```

---

## 🌐 Step 5: Update UI

### i18n strings

The model name is shown in the Wizard. Add translations:

```javascript
// static/i18n.js
th: {
  // ...
  models: {
    'your-org/your-model': '🇹🇭 Your Model (ชื่อภาษาไทย)',
    // ...
  }
},
en: {
  // ...
  models: {
    'your-org/your-model': '🇹🇭 Your Model (English name)',
    // ...
  }
}
```

### Model description (optional)

```javascript
// In the Wizard's model picker:
const modelDescriptions = {
  'your-org/your-model': {
    th: 'โมเดล X สำหรับภาษา Y ขนาด 2.3 GB',
    en: 'Model X for language Y, 2.3 GB',
    vram_mb: 2300,
    rtf: 0.27,
  },
  // ...
};
```

---

## 📚 Step 6: Update documentation

### CHANGELOG.md

```markdown
## [v1.x.y] - YYYY-MM-DD

### Added
- **New model**: `your-org/your-model` — short description, X GB VRAM, RTF Y
```

### GLOSSARY.md

```markdown
### Your Model
Brief description, who made it, when, what makes it special, how to cite.
```

### README.md (if major)

```markdown
### Supported Models

| Model | Size | VRAM | Best for |
|---|---|---|---|
| ... |
| `your-org/your-model` | 2.9 GB | 2.3 GB | Language Y |
```

---

## ✅ Final checklist

Before merging:

- [ ] Model added to `ASR_THAI_MODELS` (or appropriate set)
- [ ] `ASR_MODELS_SET` updated
- [ ] Loader implemented (if custom library)
- [ ] Dispatcher updated (if custom)
- [ ] Local test passed
- [ ] VPS test passed (real video → done status)
- [ ] VRAM documented
- [ ] i18n strings added (TH + EN)
- [ ] CHANGELOG.md updated
- [ ] GLOSSARY.md updated
- [ ] README.md updated (if major)
- [ ] PR opened, reviewed, merged

---

## 🚨 Common gotchas

### "model not in ASR_MODELS_SET"

The whitelist check is failing. Check:
- Exact spelling (HF is case-sensitive)
- Path separator: `nectec/Pathumma-asr-large-v3` (forward slash, not back)
- Trailing whitespace

### "Tokenizer missing"

If using faster-whisper, the model needs a tokenizer. Workaround:

```python
# In _extract_cues_whisper, before loading:
from transformers import AutoTokenizer
try:
    tokenizer = AutoTokenizer.from_pretrained(model_name)
except OSError:
    log(f"[ASR] No tokenizer for {model_name}, using whisper-tiny fallback")
    tokenizer = AutoTokenizer.from_pretrained("openai/whisper-tiny")
```

### "Out of memory"

Model too large for 6 GB VRAM. Solutions:
- Use smaller variant (medium vs large)
- Free VRAM: stop other GPU processes
- Use FP16 (already default)

### "Broken characters (U+FFFD)"

Model vocab doesn't include some characters. E.g., Typhoon has bug for `ฟ`. Workaround:

```python
# After transcription:
for cue in cues:
    cue.text = cue.text.replace('\ufffd', '')  # strip replacement chars
```

### "Model loads but transcribes wrong language"

Forced decoder IDs may be wrong. Check:

```python
# In _extract_cues_*:
forced_decoder_ids = processor.get_decoder_prompt_ids(
    language="th",  # <-- this is the issue
    task="transcribe",
)
```

Use `language="auto"` if multi-lingual, or correct 3-letter code.

---

## 📞 When to ask for help

If you hit a wall:
1. Check the model card on HF (most issues are documented)
2. Check the model's GitHub issues
3. Try loading in a clean Python script (isolates from AutoSu code)
4. Ask in the AutoSu Studio maintainer chat

---

## Related Documents

- **ARCHITECTURE.md** — Where engine fits in
- **GLOSSARY.md** — ASR, CER, RTF terms
- **TROUBLESHOOTING.md** — Model loading issues
- **CONTRIBUTING.md** — How to submit a PR
