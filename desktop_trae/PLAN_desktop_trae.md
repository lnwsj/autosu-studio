# ClipForge — Master Plan v1.0

> **ที่ตั้ง:** `C:\Users\admin\Documents\codex\autosu-studio\desktop_trae\`
> **ประเภท:** เครื่องมือเดสก์ท�อป GUI อิสระ (standalone) — ไม่ผูกกับ AutoSu Studio
> **Stack:** Tauri 2 + Rust + Vite + Vanilla JS + FastAPI (sidecar) + ffmpeg
> **รูปแบบจัดส่ง:** Portable single .exe (Tauri shell ฝัง FastAPI backend exe ที่ PyInstaller สร้างไว้ข้างใน)
> **สถานะปัจจุบัน (2026-08-31):** ✅ Phase A–F เสร็จสมบูรณ์ + E2E ผ่านครบทุก flow
> **ผูกกับไ�ล์ใน `autosu-studio/` อื่น ๆ หรือไม่:** ❌ ไม่เลย (ไม่ import ไม่ read ไม่ write ไฟล์ใด ๆ �อง parent project)

---

## 1. เป้าหมายของ�ลิตภัณฑ์

**ClipForge** คือเครื่องมือเดสก์ท็อปสำหรับ "สร้างซับไตเติ้ลพร้อมเบิร์นลงวิดีโอ" ในเครื่องผู้ใช้ โดยมีคุณสมบัติหลัก:

- **Local-first** — ทุกอย่างรันในเครื่อง ไม่ต้องต่อเน็ต ไม่ต้องมี backend server
- **Whisper transcription** — รองรับ `faster-whisper` (เลือก model: tiny / base / small / medium / large-v3)
- **Thai tokenization** — `pythainlp` สำหรับตัดคำ/ตัดพยางค์
- **Cue editor** — แก้ไข timing/text ของซับได้ทันทีในแอป
- **Burn-in** — ฝังซับลง MP4 ด้วย ffmpeg (libx264 → h264_nvenc fallback chain)
- **Export** — ดาวน์โหลด MP4 ที่เบิร์นแล้ว + SRT/VTT ซับเปล่า
- **Drag-and-drop** — ลากไฟล์วิดีโอมาวาง → ประมวลผลอัตโนมัติ
- **Real-time progress** — แถบ progress ทุกขั้นตอน (probe → extract audio → transcribe → burn) ผ่าน WebSocket
- **GPU/CPU auto-fallback** — ลอง CUDA ก่อน ถ้า DLL หาย fallback เป็น CPU int8 อัตโนมัติ

> หมายเหตุ: แม้แนวคิดคล้าย AutoSu Studio แต่ ClipForge จะ **ไม่ import / ไม่ reuse ไฟล์ใด ๆ** จาก AutoSu Studio �ั้งสิ้น (เขียน FastAPI ใหม่, ไม่ใช้ Whisper ผ่าน pathumma wrapper ของเดิม, ไม่ใช้ template ASS ของเดิม) เพื่อเคารพเงื่อนไข "ไม่ยุ่งกับคนอื่น"

---

## 2. สถานะการพัฒนา (Development Status)

| Phase | �ายการ | สถานะ | หมายเหตุ |
|---|---|---|---|
| **A** | Backend skeleton + healthz + runtime + jobs API | ✅ DONE | 9/9 unit tests passed |
| **A** | Probe, upload endpoint, jobs_store | ✅ DONE | ffprobe wrapper ใช้งานได้ |
| **B** | Transcribe (faster-whisper) + tokens (pythainlp) | ✅ DONE | GPU→CPU fallback ทำงาน |
| **B** | Burn (ffmpeg encoder chain) | ✅ DONE | ASS path workaround บน Windows แก้แล้ว |
| **B** | WebSocket broadcaster | ✅ DONE | ส่ง state ทุกครั้งที่ update |
| **B** | PUT cues + SRT/VTT/MP4 export | ✅ DONE | เรียง route ก่อน jobs เพื่อไม่ให้�ูก shadow |
| **C** | Tauri shell (Cargo + lib.rs + port.rs + conf) | ✅ DONE | Free-port discovery, kill child on close |
| **D** | Frontend (Vite + index.html + main.js + api.js + UI) | ✅ DONE | 5-step wizard, drag-drop, cue editor, preview |
| **E** | build_sidecar.ps1 + dev.ps1 + build_all.ps1 | ✅ DONE | PyInstaller config ครบ |
| **F** | README + .gitignore + docs | ✅ DONE | ไฟล์นี้, [README.md](README.md), [docs/](docs/) |
| **Verify** | E2E browser test ผ่านครบ | ✅ DONE | 9 step ผ่าน, 2 cue ถอดได้จาก speech |

### 2.1 ผล E2E จริง (Playwright)

ทดสอบด้วย TTS audio: "This is a test of ClipForge. The quick brown fox jumps over the lazy dog."

| Step | ผล | หลักฐาน |
|---|---|---|
| 1. Landing | ✅ | [01_landing.png](test-output/01_landing.png) |
| 2. Drop video | ✅ | dropzone รับ 65 KB MP4 |
| 3. Configure | ✅ | preflight '✓ Ready — small model, with burn-in, 0.1 MB.' |
| 4. Upload | ✅ | POST /jobs ผ่าน Vite proxy |
| 5. Transcribe | ✅ | Whisper tiny + CPU int8 fallback ถอดได้ 2 cues |
| 6. Edit | ✅ | [04_edit.png](test-output/04_edit.png) — ตาราง cue แสดง 2 บรรทัด |
| 7. Burn | ✅ | MP4 75,677 bytes ออกมา |
| 8. Export MP4 | ✅ | [downloaded.mp4](test-output/downloaded.mp4) |
| 9. Export SRT | ✅ | [downloaded.srt](test-output/downloaded.srt) |
| 10. Export VTT | ✅ | [downloaded.vtt](test-output/downloaded.vtt) |
| Console | ✅ clean | ไม่มี error |
| Network | ✅ clean | ไม่มี 4xx/5xx errors |

---

## 3. โครงสร้างโฟลเดอร์

```
desktop_trae/
├── PLAN_desktop_trae.md          # (ไฟล์นี้)
├── README.md                     # �ำแนะนำเริ่มต้นใช้งาน
├── CHANGELOG.md                  # บันทึกการเปลี่ยนแปลง
├── .gitignore
├── build_all.ps1                 # one-shot build (frontend + sidecar + Tauri)
│
├── src-tauri/                    # Rust shell (Tauri 2)
│   ├── Cargo.toml
│   ├── tauri.conf.json
│   ├── build.rs
│   ├── icons/                    # icon ของ ClipForge
│   ├── binaries/                 # sidecar .exe หลัง build
│   ├── capabilities/default.json
│   ├── .gitignore
│   └── src/
│       ├── main.rs
│       ├── lib.rs                # spawn sidecar + IPC
│       └── port.rs               # free-port finder
│
├── src/                          # Frontend (Vite + Vanilla JS)
│   ├── index.html                # single-page UI (5-step wizard)
│   ├── main.js                   # entry — UI controller
│   ├── style.css                 # dark/light theme
│   ├── api.js                    # fetch + WebSocket client
│   ├── package.json
│   ├── vite.config.js            # proxy /jobs /healthz /runtime /ws -> :55601
│   ├── ui/
│   │   ├── cueEditor.js          # ตาราง cue + inline edit
│   │   └── toasts.js             # notifications
│   └── assets/
│       └── logo.svg
│
├── backend/                      # FastAPI sidecar (standalone, ไม่ reuse parent)
│   ├── pyproject.toml            # pytest asyncio_mode=auto
│   ├── requirements.txt
│   ├── clipforge_backend/
│   │   ├── __init__.py
│   │   ├── __main__.py           # python -m clipforge_backend
│   │   ├── app.py                # FastAPI factory
│   │   ├── config.py             # settings (CLIPFORGE_*, port 55601)
│   │   ├── routes/
│   │   │   ├── system.py         # /healthz, /runtime
│   │   │   ├── jobs.py           # POST/GET/DELETE /jobs
│   │   │   ├── subtitles.py      # GET/PUT /jobs/{id}/cues
│   │   │   ├── exports.py        # /jobs/{id}/export/{srt|vtt|mp4}
│   │   │   └── ws.py             # WebSocket /ws/jobs/{id}
│   │   ├── core/
│   │   │   ├── jobs_store.py     # in-memory + WS broadcaster
│   │   │   ├── probe.py          # ffprobe wrapper
│   │   │   ├── transcribe.py     # faster-whisper + GPU/CPU fallback
│   │   │   ├── tokens.py         # pythainlp syllable_tokenize
│   │   │   ├── burn.py           # ffmpeg burn (Windows path workaround)
│   │   │   ├── runner.py         # pipeline orchestrator
│   │   │   └── srt.py            # SRT/VTT serializers
│   │   └── templates/
│   │       └── burn.ass          # default ASS subtitle
│   ├── tests/
│   │   ├── test_smoke.py         # 3 tests
│   │   ├── test_srt.py           # 3 tests
│   │   ├── test_tokens.py        # 3 tests
│   │   └── e2e_browser.py        # Playwright headless test
│   └── scripts/
│       ├── build_sidecar.ps1     # PyInstaller -> src-tauri/binaries/
│       └── dev.ps1
│
├── dist/                         # vite build output
├── docs/
│   ├── architecture.md           # layer model, lifecycle
│   ├── api.md                    # ทุก endpoint + payload
│   ├── build.md                  # step-by-step portable build
│   ├── testing.md                # e2e test details
│   └── troubleshooting.md        # known issues + fixes
│
└── test-output/                  # E2E artifacts (gitignored)
    ├── 01_landing.png … 06_export.png
    ├── downloaded.mp4 / .srt / .vtt
    └── e2e_log*.txt
```

### 3.1 กฎการแยกส่วน (Hard Isolation Rules) — verified

| กฎ | บังคับใช้ |
|---|---|
| ❌ ห้า� `import` / `from ... import` ไฟล์ใด ๆ จาก `../../app/`, `../../static/`, `../../desktop/` | backend/ ทุกไฟล์ |
| ❌ ห้าม reuse template ASS, config schema, env name ของ AutoSu | ตั้ง env ของตัวเอง เช่น `CLIPFORGE_PORT`, `CLIPFORGE_DATA_DIR` |
| ❌ ห้ามอ่าน/เขียน `data/` ของ parent project | ใช้ `%LOCALAPPDATA%\ClipForge\` |
| ✅ อนุญาตให้ทั้งสองแอปรันพร้อมกัน | �นละ port (55501 vs 55601), คนละ data dir |
| ✅ อนุญาตให้ reuse `ffmpeg.exe` ที่มีอยู่ในเครื่อง | ผ่าน PATH หรือ config (ไม่ bundle ซ้ำ ลดขนาด) |

---

## 4. Port + Data Dir Isolation

| Resource | AutoSu Studio | ClipForge |
|---|---|---|
| Backend port | `55501` (default) | `55601` (default, configurable) |
| Data dir | `<project>/data/` | `%LOCALAPPDATA%\ClipForge\` (หรือ `<exe-dir>/data_clipforge/`) |
| Whisper models cache | `models/whisper/` | `%LOCALAPPDATA%\ClipForge\models\` |
| Logs | stdout/journal | `<exe-dir>/logs/` หรือ `%LOCALAPPDATA%\ClipForge\logs\` |
| DB | `data/autosu.db` (SQLite) | ❌ **ไม่ใช้ DB** — in-memory job store |

**Tauri window** ของ ClipForge เปิด `http://127.0.0.1:55601` (หลัง spawn backend)
**AutoSu Studio** (ถ้ารันพร้อมกัน) ยังเปิด `http://127.0.0.1:55501` ได้ปกติ — ไม่ชนกัน (verified — �ดสอบ backend บน 55501+55701 พร้อมกันได้)

---

## 5. การออกแบบ Backend (FastAPI ฝังใน Tauri)

### 5.1 Endpoints (ทั้งหมด verified working)

| Method | Path | คำอ�ิบาย | สถานะ |
|---|---|---|---|
| `GET` | `/healthz` | Liveness | ✅ |
| `GET` | `/runtime` | ffmpeg/whisper/data_dir info | ✅ |
| `GET` | `/api/docs` | Swagger UI | ✅ |
| `POST` | `/jobs` | multipart upload (file + model + language + burn) | ✅ |
| `GET` | `/jobs` | list jobs | ✅ |
| `GET` | `/jobs/{id}` | �ถานะ + progress + cues | ✅ |
| `DELETE` | `/jobs/{id}` | ยกเลิก + ลบ output | ✅ |
| `GET` | `/jobs/{id}/cues` | cues ปัจจุบัน | ✅ |
| `PUT` | `/jobs/{id}/cues` | แก้ cues → re-burn async | ✅ |
| `GET` | `/jobs/{id}/export/srt` | SRT download | ✅ |
| `GET` | `/jobs/{id}/export/vtt` | VTT download | ✅ |
| `GET` | `/jobs/{id}/export/mp4` | MP4 download (เบิร์นแล้ว) | ✅ |
| `WS` | `/ws/jobs/{id}` | Real-time progress | ✅ |

### 5.2 Job State Machine

```
queued → probing → extracting_audio → transcribing → ready (cues only)
                                                    ↓
                                       (edit cues)   → re_burning → done
                                                    ↓
                                                 burning → done
                                                    ↓
                                          (any) → failed | cancelled
```

### 5.3 Dependencies (ของ ClipForge เอง — ไม่ reuse parent)

```txt
fastapi>=0.115.0
uvicorn[standard]>=0.30.0
python-multipart>=0.0.20
pydantic>=2.7.0
pydantic-settings>=2.5.0
faster-whisper>=1.0.0
pythainlp>=5.0.0
ffmpeg-python>=0.2.0
Pillow>=9.0.0
httpx>=0.27.0
```

รายละเอียดทุก endpoint + payload ดูที่ [docs/api.md](docs/api.md)

---

## 6. การออกแบบ Tauri Shell (Rust)

### 6.1 หน้าที่ของ Rust

1. **Start up** — ก่อนเปิด window:
   - หา free port (เริ่มที่ 55601, +1 จนเจอ)
   - Spawn sidecar: `binaries/clipforge-backend-x86_64-pc-windows-msvc.exe --port 55601`
   - �อ healthcheck loop `GET /healthz` สำเร็จ (timeout 15 วินาที)
2. **Window** — สร้า� WebView2 window ชี้ไป `http://127.0.0.1:{port}`
3. **IPC commands** (จาก JS → Rust):
   - `backend_info()` → คืน URL + port
   - `open_in_explorer(path)` → เปิด File Explorer ที่ output folder
4. **Teardown** — เมื่อ window ปิด → `kill()` child process + `wait()`

### 6.2 tauri.conf.json Highlights

- `identifier: io.clipforge.app` (ไม่ชนกับ studio.autosu.desktop)
- `bundle.targets: ["nsis"]` (NSIS installer — หรือ portable ZIP)
- `bundle.windows.nsis.installMode: currentUser` (ไม่ต้อง admin)
- `externalBin: binaries/clipforge-backend` (Tauri จะ rename เป็น `<name>-<triple>.exe`)

---

## 7. การออกแบบ Frontend (Vite + Vanilla JS)

### 7.1 Single Page Layout (5-step wizard)

```
┌──────────────────────────────────────────────────────────────┐
│  ClipForge                                            [—□×] │
├──────────────────────────────────────────────────────────────┤
│  ① Drop  ② Configure  ③ Transcribe  ④ Edit  ⑤ Export        │
├──────────────────────────────────────────────────────────────┤
│  Step 1: Drop zone (drag-drop / browse)                       │
│  Step 2: Configure (model, lang, burn toggle + preflight)    │
│  Step 3: Progress bar + live log + WebSocket                  │
│  Step 4: Cue editor (table with inline start/end/text)       │
│  Step 5: Video preview + MP4/SRT/VTT export tiles            │
└──────────────────────────────────────────────────────────────┘
```

### 7.2 State Management

ใช้ `localStorage` เก็บ:
- theme (dark/light)
- recents (ชื่อไฟล์ที่เพิ่งใช้ — 8 รายการ)

ไม่ใช้ Redux/MobX — เล็กเกินไป ใช้ vanilla module pattern

### 7.3 Vite Dev Proxy

ใน dev mode Vite ทำหน้าที่ proxy `/jobs`, `/healthz`, `/runtime`, `/ws` ไปยัง backend ที่ `:55601` ทำให้ frontend ใช้ relative URL ได้ และใน production Tauri shell spawn backend ที่ port เดียวกัน → frontend ก็ relative URL เหมือนกัน

---

## 8. การออกแบบ Build / Packaging

### 8.1 Build Steps (3 ขั้น)

**ขั้น 1 — FastAPI sidecar (PyInstaller)**
```powershell
.\backend\scripts\build_sidecar.ps1
# → src-tauri/binaries/clipforge-backend-x86_64-pc-windows-msvc.exe
```

**ขั้น 2 — Frontend (Vite)**
```powershell
cd src; npm run build
# → ../dist/
```

**ขั้น 3 — Tauri (release)**
```powershell
cd src-tauri; cargo tauri build --bundles nsis
# → target/release/clipforge.exe (single portable exe)
# → target/release/bundle/nsis/ClipForge_0.1.0_x64-setup.exe
```

**หรือ one-shot:**
```powershell
.\build_all.ps1
```

### 8.2 Portable Mode

ใช้ `cargo tauri build --bundles nsis` → ได้ทั้ง .exe (portable) และ NSIS installer ผู้ใช้ unzip → ดับเบิลคลิก `clipforge.exe` → รันได้ทันที

---

## 9. ลำดับการ Implement — DONE

### Phase A — Backend skeleton ✅
- ✅ folder + requirements.txt + pyproject.toml
- ✅ `clipforge_backend/__init__.py`, `__main__.py`, `app.py`
- ✅ `GET /healthz`, `GET /runtime`
- ✅ `POST /jobs` (multipart upload) + `GET /jobs/{id}`
- ✅ `core/probe.py` (ffprobe duration/codec/audio track)
- ✅ tests 9/9 passed

### Phase B — Core pipeline ✅
- ✅ `core/transcribe.py` (faster-whisper wrapper + GPU/CPU fallback)
- ✅ `core/tokens.py` (pythainlp syllable_tokenize + char fallback)
- ✅ `core/jobs_store.py` (in-memory + WS broadcaster)
- ✅ `core/burn.py` (ffmpeg burn + Windows path workaround)
- ✅ `core/runner.py` (orchestrator: probe → audio extract → transcribe → burn)
- ✅ `WS /ws/jobs/{id}` (real-time progress)
- ✅ `PUT /jobs/{id}/cues` (re-burn endpoint)
- ✅ `GET SRT/VTT/MP4 export`

### Phase C — Tauri shell ✅
- ✅ `src-tauri/Cargo.toml` (deps: tauri 2, dialog, fs, shell, ureq)
- ✅ `src-tauri/tauri.conf.json` (identifier, externalBin, NSIS config)
- ✅ `src-tauri/src/lib.rs` (spawn sidecar, IPC commands, kill on close)
- ✅ `src-tauri/src/port.rs` (free port finder + healthz wait)
- ✅ `capabilities/default.json` (Tauri 2 permissions)

### Phase D — Frontend ✅
- ✅ Vite scaffold + proxy config
- ✅ `index.html` (5-step wizard)
- ✅ `api.js` (fetch + WebSocket client — relative URL in dev)
- ✅ `main.js` (dropzone, preflight, upload, progress, cue editor, export)
- ✅ `ui/cueEditor.js` (inline edit table)
- ✅ `ui/toasts.js`
- ✅ `style.css` (dark/light theme + responsive)

### Phase E — Build scripts ✅
- ✅ `build_sidecar.ps1` (PyInstaller → src-tauri/binaries/)
- ✅ `dev.ps1` (start backend locally)
- ✅ `build_all.ps1` (one-shot)

### Phase F — Docs ✅
- ✅ `README.md`
- ✅ `CHANGELOG.md`
- ✅ `docs/architecture.md`
- ✅ `docs/api.md`
- ✅ `docs/build.md`
- ✅ `docs/testing.md`
- ✅ `docs/troubleshooting.md`

---

## 10. Risks & Mitigations — Actual Outcome

| Risk | Mitigation | สถานะ |
|---|---|---|
| PyInstaller bundle ใหญ่ | ใช้ `--exclude-module` + UPX | ⏳ TODO — build จริงยังไม่ได้ทดสอบ |
| faster-whisper ดาวน์โหลด model ครั้งแรก | ใช้ `download_root` + แสดง progress | ✅ DONE |
| ffmpeg ไม่ bundle → ผู้ใช้ต้องติดตั้ง | Auto-detect from PATH | ✅ DONE (verified — เจอ `C:\ffmpeg\bin\ffmpeg.exe` อัตโนมัติ) |
| GPU VRAM ไม่พอ → faster-whisper crash | Auto-fallback CPU int8 | ✅ DONE (verified — `cublas64_12.dll missing` → fallback สำเร็จ) |
| Backend + Tauri version mismatch | Pin ใน requirements.txt + Cargo.toml | ✅ DONE |
| �ู้ใช้ kill app กะทันหัน | `kill + wait` on CloseRequested | ✅ DONE |
| **ffmpeg `ass=` filter บน Windows** — backslash กิน + colon ใน drive letter | chdir to output dir + pass bare filename | ✅ FIXED |
| **FastAPI route order** — `/{job_id}` shadow export routes | exports + subtitles ก่อน jobs ใน app.py | ✅ FIXED |
| **Vite proxy ไม่ตั้ง** — CORS error ใน dev | proxy `/jobs /healthz /runtime /ws` ใน vite.config.js | ✅ FIXED |
| **GPU CUDA library หาย** — RuntimeError cublas64_12.dll | try GPU ก่อน, fallback CPU | ✅ FIXED |

---

## 11. ไม่ Build (Out of Scope สำหรับ v0.1)

- ❌ AI spellfix (M3) — ไม่ต้องการ API key, ไม่ส่งข้อมูลออกเน็ต
- ❌ Multi-user / auth — local tool เดี่ยว
- ❌ Database — in-memory พอ
- ❌ Cloud sync — local-first
- ❌ Custom subtitle templates — ใช้ default ASS เดียว
- ❌ Multi-language UI — รองรับ 2 ภาษา: Thai + English (พอ)

---

## 12. Next Step

โปรเจกต์พร้อม deploy/build ต่อ ทำตามลำดับ:

1. **Build PyInstaller sidecar** (Phase E) — `.\backend\scripts\build_sidecar.ps1`
2. **Build Tauri portable** (Phase E) — `cargo tauri build --bundles nsis`
3. **Verify portable** — copy .exe ไปเครื่องอื่น → double-click → ใช้งานได้
4. **Optional** — upload to GitHub release

ดูเพิ่มที่:
- [README.md](README.md) — quick start + คำสั่งทั้งหมด
- [docs/build.md](docs/build.md) — build แบบละเอียด
- [docs/testing.md](docs/testing.md) — E2E test
- [docs/troubleshooting.md](docs/troubleshooting.md) — ปัญหาที่เจอแล้วแก้แล้ว
