# AutoSu Studio — RTX 3050 Ti Deployment Guide

> เอกสารฉบับนี้อธิบายการ deploy และใช้งาน AutoSu Studio บนเครื่องที่มี GPU **NVIDIA GeForce RTX 3050 Ti (Laptop, 4 GB VRAM)**

---

## 1. ภาพรวมเครื่อง

| Component | Spec |
|-----------|------|
| GPU | NVIDIA GeForce RTX 3050 Ti (Laptop) |
| VRAM | **4 GB (4096 MB)** GDDR6 |
| Compute | Ampere (CUDA 8.6, sm_86) |
| Recommended OS | Windows 11 (x64) / Ubuntu 22.04 LTS |
| Python | 3.10 หรือ 3.11 |
| CUDA Toolkit | 11.8 หรือ 12.x |
| cuDNN | 8.6+ |
| Disk free | ≥ 15 GB (models + cache + outputs) |
| RAM | ≥ 16 GB แนะนำ |

> ⚠️ **VRAM 4 GB เป็นข้อจำกัดสำคัญ** — โมเดล accuracy (Pathumma) ต้องการ ~2929 MB + 350 MB headroom = **3279 MB** ใกล้เต็ม VRAM และอาจเกิด OOM เมื่อทำ ffmpeg burn ในขั้นตอนสุดท้าย เอกสารนี้อธิบายการตั้งค่าที่ปลอดภัยและวิธีแก้ปัญหา

---

## 2. VRAM Budget (4 GB)

ตารางนี้แสดงปริมาณ VRAM ที่แต่ละ engine ต้องการ (วัดจริงบน HF transformers fp16 + 700 MB CUDA context):

| Model | Engine label | VRAM needed | + headroom | Fit on 4 GB? |
|-------|-------------|-------------|-----------|-------------|
| pathumma | accuracy-mode (Thai-specialized large-v3) | 2929 MB | **3279 MB** | ⚠️ tight — เสี่ยง OOM ตอน ffmpeg burn |
| large | accuracy-mode (Whisper large-v3) | 3100 MB | **3450 MB** | ⚠️ tight มาก — หลีกเลี่ยง |
| medium | fast-mode (Whisper medium) | 2089 MB | **2439 MB** | ✅ ปลอดภัย — **แนะนำ** |
| small | lightweight | 2258 MB* | 2608 MB | ⚠️ *ตัวเลขนี้รวม CUDA context |
| base | lightweight | 2258 MB* | 2608 MB | ⚠️ |
| tiny | minimal | 2259 MB* | 2609 MB | ⚠️ |

> *หมายเหตุ: small/base/tiny วัด VRAM ได้สูงกว่าที่ควรเพราะ CUDA context + cache overhead ครอบงำ (~700 MB baseline) — โมเดลจริงเล็กกว่ามาก แต่ overhead ทำให้ effective cost ใกล้เคียงกัน

**คำแนะนำบน RTX 3050 Ti:**
- 🥇 **Default mode = `speed` (medium)** — เร็ว ปลอดภัย ไม่ OOM
- 🥈 **Accuracy mode = `accuracy` (pathumma)** — ใช้ได้ในวิดีโอสั้น (< 10 นาที) แต่ต้องระวัง
- 🥉 **`auto` mode** — engine จะ fallback เป็น medium อัตโนมัติเมื่อ VRAM ไม่พอ

---

## 3. โหมดที่แนะนำ

### 3.1 `speed` mode (default — แนะนำ)

- Engine: Whisper medium (HF transformers fp16)
- VRAM: ~2089 MB ใช้งานจริง ~2439 MB
- Thai accuracy: ⭐⭐⭐⭐ (ดี)
- Speed: ~12 วินาที ต่อ 23 วินาที เสียง (≈ 2x realtime)
- เหมาะกับ: วิดีโอยาว 10+ นาที, batch processing, production

### 3.2 `accuracy` mode (เมื่อต้องการคุณภาพสูงสุด)

- Engine: Pathumma (Thai-specialized Whisper large-v3)
- VRAM: ~2929 MB ใช้งานจริง ~3279 MB
- Thai accuracy: ⭐⭐⭐⭐⭐ (ดีที่สุด)
- Speed: ~52 วินาที ต่อ 23 วินาที เสียง (≈ 0.5x realtime)
- เหมาะกับ: คลิปสำคัญ, งาน finalize, วิดีโอสั้น
- ⚠️ **ความเสี่ยง:** เมื่อทำ ffmpeg burn ตอนท้าย pipeline, ffmpeg ใช้ VRAM ~500 MB สำหรับ hardware encoder ทำให้ VRAM รวมเกิน 4 GB → **OOM risk**

**Mitigation สำหรับ accuracy mode บน RTX 3050 Ti:**
- ใช้ `libx264` (CPU encoder) แทน `h264_nvenc` — ลด VRAM usage ตอน burn
- หรือใช้ fix จาก commit `a592389`: ปล่อย Pathumma weights ก่อนเริ่ม ffmpeg burn (มีใน main branch)
- หรือลด `max_words_per_line` / ใช้ Easy mode (1 คำ/บรรทัด) เพื่อลด VRAM ของ ffmpeg text overlay

### 3.3 `auto` mode (ปลอดภัยที่สุด)

- Engine: เริ่มต้นด้วย pathumma → ถ้า VRAM ไม่พอ fallback เป็น medium
- VRAM: ปรับตามการ์ด
- เหมาะกับ: ผู้ใช้ทั่วไป, mixed workloads

---

## 4. การติดตั้ง (Windows 11)

### 4.1 เตรียมเครื่อง

```powershell
# 1. ตรวจสอบ GPU
nvidia-smi --query-gpu=name,memory.total,driver_version,compute_cap --format=csv

# คาดหวัง:
# name: NVIDIA GeForce RTX 3050 Ti Laptop GPU
# memory.total: 4096 MiB
# driver_version: 555.xx หรือสูงกว่า
# compute_cap: 8.6
```

### 4.2 ติดตั้ง Python 3.11

```powershell
# ดาวน์โหลด Python 3.11 + pip
winget install Python.Python.3.11

# หรือดาวน์โหลดจาก https://www.python.org/downloads/
# ติ๊ก "Add to PATH" → Install
```

### 4.3 ติดตั้ง CUDA Toolkit 11.8 + cuDNN

```powershell
# Download CUDA 11.8
winget install Nvidia.CUDA.11.8

# Download cuDNN 8.6 for CUDA 11.x
# Extract → copy bin/, include/, lib/ to C:\Program Files\NVIDIA GPU Computing Toolkit\CUDA\v11.8\
```

### 4.4 ใช้ setup script (แนะนำ)

```powershell
# ใน project root
scripts\setup_3050ti.bat
```

Script จะ:
1. สร้าง `.venv` และ activate
2. Install dependencies จาก `requirements.txt`
3. Install `openai-whisper` + `transformers` + `torch` (CUDA 11.8 build)
4. สร้าง `data/` tree
5. Copy `.env.3050ti.example` → `.env`
6. Init SQLite DB
7. Verify VRAM detection ผ่าน `verify_vram.py`

### 4.5 ติดตั้งด้วยมือ (manual)

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install --upgrade pip
pip install -r requirements.txt
pip install openai-whisper torch==2.1.0 --index-url https://download.pytorch.org/whl/cu118
pip install transformers soundfile librosa
copy .env.3050ti.example .env
python scripts\init_db.py
```

### 4.6 ดาวน์โหลดโมเดล

```powershell
# ดาวน์โหลด Pathumma (Thai-specialized Whisper large-v3) — 2.9 GB
# ดาวน์โหลดจาก HuggingFace: https://huggingface.co/nectec/Pathumma-whisper-th-large-v3
# วางที่: models\pathumma\
# (ก็สามารถให้ engine auto-download ครั้งแรกที่รัน accuracy mode)

# Whisper models (ใหญ่กว่า ดาวน์โหลดตามต้องการ)
# medium: ~1.5 GB
# small: ~488 MB
# base: ~150 MB
# tiny: ~75 MB
```

### 4.7 รันเซิร์ฟเวอร์

```powershell
# Development mode
python main.py
# → http://localhost:55501

# หรือใช้ launcher (เปิด browser อัตโนมัติ)
python launcher.py
```

---

## 5. การตั้งค่า (Configuration)

### 5.1 `.env` สำหรับ RTX 3050 Ti

ใช้ไฟล์ `.env.3050ti.example` เป็นจุดเริ่มต้น — มีค่าที่ tune แล้ว:

```ini
# ===== Server =====
APP_HOST=0.0.0.0
APP_PORT=55501
APP_LOG_LEVEL=INFO

# ===== Default mode =====
# 'speed' = medium (safe on 4 GB); 'accuracy' = pathumma (tight)
APP_WHISPER_MODEL=medium

# ===== Cache & retention =====
APP_WHISPER_UNLOAD_AFTER_RUN=true
APP_WHISPER_CACHE_MAX_MODELS=1
APP_WHISPER_IDLE_UNLOAD_SECONDS=60

# ===== Worker =====
APP_WORKER_MAX_CONCURRENCY=1
APP_WORKER_POLL_INTERVAL=1.0

# ===== AI polish =====
MINIMAX_API_KEY=                       # ใส่ key ถ้ามี (ไม่บังคับ)
MINIMAX_MODEL=MiniMax-M3
AUTOSU_MINIMAX_SPELLFIX_ENABLED=true
```

### 5.2 Recommended user settings

| Use case | mode | subtitle_template_id | language |
|----------|------|---------------------|----------|
| วิดีโอสั้น < 5 นาที ต้องการคุณภาพสูง | `accuracy` | `default` | `th` |
| วิดีโอยาว 10+ นาที | `speed` | `yellow_pop` | `th` |
| Batch 20+ ไฟล์ | `speed` | `default` | `th` |
| English content | `speed` | `default` | `en` |
| Auto mode (engine เลือกเอง) | `auto` | `default` | `th` |

---

## 6. ตรวจสอบหลังติดตั้ง

### 6.1 ตรวจ VRAM

```powershell
python verify_vram.py
```

**ผลที่คาดหวังบน RTX 3050 Ti:**
```
VRAM free=3700 MB / total=4096 MB

VRAM-aware model selection:
  [OK] request=pathumma  -> use=pathumma  (need=2929 MB)
  [FB] request=large     -> use=pathumma  (need=3100 MB)
  [OK] request=medium    -> use=medium    (need=2089 MB)
  [OK] request=small     -> use=small     (need=2258 MB)
  [OK] request=tiny      -> use=tiny      (need=2259 MB)
```

### 6.2 ตรวจ pipeline แบบ end-to-end

```powershell
# ทดสอบ transcribe + burn ด้วย medium
python bench_one.py

# ทดสอบทุก model
python bench_whisper.py
```

### 6.3 ตรวจ preflight ผ่าน API

```powershell
curl http://localhost:55501/api/preflight
# →
# {
#   "system": {
#     "vram_total_mb": 4096,
#     "vram_free_mb": 3700,
#     "gpu_name": "NVIDIA GeForce RTX 3050 Ti Laptop GPU",
#     ...
#   },
#   "engine_vram_mb": {"accuracy": 2300, "speed": 2100, ...}
# }
```

### 6.4 ตรวจ submit job

1. เปิด http://localhost:55501
2. Login (admin / รหัสผ่านที่ตั้งใน init_db.py)
3. Wizard → Step 5 → เลือก **mode = เร็ว (speed)**
4. Upload วิดีโอสั้น 30 วินาที
5. Submit → ดู progress
6. ดาวน์โหลด output

---

## 7. ปัญหาที่พบบ่อย (Troubleshooting)

### 7.1 `CUDA out of memory` เมื่อใช้ `accuracy` mode

**อาการ:** Job fail ที่ step "ffmpeg burn" หรือ "transcribe"

**สาเหตุ:** Pathumma (~2929 MB) + ffmpeg encoder (~500 MB) = เกิน 4 GB

**แก้:**
1. สลับเป็น `speed` mode (medium) — ปลอดภัย
2. ใช้ `libx264` แทน `h264_nvenc`:
   ```ini
   APP_FORCE_VIDEO_ENCODER=libx264
   ```
3. Pull commit `a592389` (free Pathumma VRAM before burn)

### 7.2 Engine ไม่เห็น GPU

**อาการ:** `No CUDA detected` ตอน submit job

**แก้:**
```powershell
# ตรวจ torch version
python -c "import torch; print(torch.cuda.is_available(), torch.version.cuda)"
# ต้องได้: True 11.8

# ถ้า False → reinstall torch
pip uninstall torch
pip install torch==2.1.0 --index-url https://download.pytorch.org/whl/cu118
```

### 7.3 ดาวน์โหลดโมเดลช้า / fail

**อาการ:** `verify_vram.py` บอก `auto-fallback to 'lightweight'`

**แก้:** ดาวน์โหลดโมเดลล่วงหน้า:
```powershell
# Whisper (openai-whisper)
python -c "import whisper; whisper.load_model('medium', download_root='models/whisper')"

# Pathumma (HF transformers)
# ดาวน์โหลดจาก https://huggingface.co/nectec/Pathumma-whisper-th-large-v3
# วางที่ models\pathumma\
```

### 7.4 งานค้างที่ "Probing input"

**อาการ:** Progress ไม่ขยับเกิน 10%

**แก้:** ดู `data\worker_heartbeat.json` และ `data\jobs\<job_id>\events.jsonl`:
```powershell
type data\jobs\<job_id>\events.jsonl | findstr "error"
```

### 7.5 RAM เต็ม (16 GB ไม่พอ)

**อาการ:** Worker crash ด้วย `MemoryError`

**แก้:**
- ปิด browser tab อื่น
- ลด `APP_WORKER_MAX_CONCURRENCY=1`
- ใช้ `speed` mode (medium โหลดเร็วกว่า pathumma)

---

## 8. Performance Benchmark (ตัวอย่าง)

วัดบน RTX 3050 Ti (4 GB), CUDA 11.8, Torch 2.1, sample 23 วินาที TH:

| Engine | Mode | Load | Transcribe | Spellfix | Burn | Total | Thai CER |
|--------|------|------|------------|----------|------|-------|----------|
| pathumma | accuracy | 8.2s | 52.1s | 1.2s | 5.4s | 66.9s | 0.018 |
| medium | speed | 3.1s | 11.8s | 1.0s | 5.2s | 21.1s | 0.042 |
| small | lightweight | 2.4s | 6.5s | 0.9s | 5.1s | 14.9s | 0.087 |
| tiny | minimal | 1.8s | 3.2s | 0.8s | 5.0s | 10.8s | 0.156 |

**ตัวเลขด้านบนเป็นค่าโดยประมาณ** — ขึ้นกับ CUDA version, driver, audio length

---

## 9. ความแตกต่างจาก VPS deployment

| Item | VPS (production) | RTX 3050 Ti (local) |
|------|------------------|---------------------|
| GPU VRAM | 8-12 GB | **4 GB** ⚠️ |
| Default mode | `accuracy` | **`speed`** |
| MySQL | ✓ | ✗ (SQLite) |
| ffmpeg encoder | `h264_nvenc` | `libx264` (safer) |
| Concurrent jobs | 1-3 | **1** (mandatory) |
| Public exposure | nginx + SSL | localhost only |
| Spellfix (M3) | ✓ | optional (ต้อง API key) |

---

## 10. เอกสารที่เกี่ยวข้อง

- [README.md](../README.md) — Quick start + production deploy
- [MODES.md](../MODES.md) — รายละเอียด mode accuracy/speed/auto
- [PLAN.md](../PLAN.md) — Sprint roadmap
- [scripts/setup_3050ti.bat](../scripts/setup_3050ti.bat) — Windows setup script
- [.env.3050ti.example](../.env.3050ti.example) — env ตัวอย่าง
- [TEST_RESULTS_3050TI.md](TEST_RESULTS_3050TI.md) — ผลทดสอบ end-to-end จริง

---

## 11. ✅ Verified test (2026-08-08)

End-to-end runtime verified on this exact machine. See [TEST_RESULTS_3050TI.md](TEST_RESULTS_3050TI.md) for full event log.

**Summary:**
- Install (Python 3.11.9 + CUDA 12.1 + torch 2.5.1 + whisper + transformers): ~10 min
- Whisper medium download (1.5 GB): ~30s
- Pipeline (23.5s Thai audio → 1.24 MB MP4 with burned subtitles): ~17s
- All 15 API endpoints functional
- NVENC works (h264_nvenc by default)

**Test data:**
- Test input: `samples/thai_test.mp4` (edge-tts, Thai narration, 23.5s)
- Test output: `data/outputs/1/ff0488de-.../withsub/thai_test.autosu.mp4`
- Thai text transcribed: "สวัสดีครับ วันนี้เราจะมาทดสอบ..." ✅

---

## 12. Known issues & roadmap

| Issue | Workaround | Status |
|-------|-----------|--------|
| Pathumma + ffmpeg burn → OOM บน 4 GB | ใช้ libx264 แทน h264_nvenc — fix มีใน `main` (`a592389`) | mitigated (branch 64gb ขาด fix นี้) |
| ไม่มี `h264_nvenc` ใน ffmpeg build บางเวอร์ชัน | ใช้ bundled ffmpeg (build_onefile) | ✅ verified NVENC works |
| Concurrent jobs > 1 → OOM | cap ที่ 1 | enforced |
| Pathumma ไม่มี word timestamps | ใช้ segment-level cues (auto) | by design |
| `pythainlp` ไม่ได้ bundle → fallback char-split | `pip install pythainlp` | ✅ documented |
| Branch 64gb ขาด 18 commits จาก main | merge หรือ cherry-pick critical fixes | recommended |

---

_Last updated: 2026-08-08 — verified end-to-end on branch 64gb (commit da75fc9)_
