# Portable Distribution (`dist_exe/`)

> โฟลเดอร์ portable ที่รันได้บนเครื่องใดก็ได้ โดยไม่ต้องติดตั้ง Python, ไม่ต้องโหลดโมเดล, ไม่ต้องมี internet
>
> **Verified end-to-end บน RTX 3050 Ti (4 GB) — 2026-08-08**:
> `AutoSuStudio.exe` (7.2 MB) double-click → server up → upload → Whisper transcribe → ffmpeg burn → MP4 + ASS + SRT output

---

## ขนาด: ~6.4 GB

| Component | Size | Notes |
|-----------|------|-------|
| `.venv/` | 4.9 GB | Python 3.11 + ทุก package (whisper, transformers, fastapi, pydantic, …) |
| `models/whisper/medium.pt` | 1.5 GB | Whisper medium (769M params) |
| `ffmpeg/ffmpeg.exe + ffprobe.exe` | 190 MB | ffmpeg 8.0.1 essentials (h264_nvenc + libx264) |
| `app/`, `static/` | 1 MB | source code |
| `samples/` | 2.7 MB | 3 วิดีโอทดสอบ |
| `data/` | 3 MB | runtime (DB + outputs from test) |
| overhead | ~50 MB | scripts, .env, START.bat, README |

---

## โครงสร้าง

```
dist_exe/
├── AutoSuStudio.exe       ← ★ MAIN ENTRY — double-click เพื่อ start (7.2 MB launcher)
├── START.bat              ← alt: double-click เพื่อ start
├── STOP.bat               ← double-click เพื่อ stop
├── README_DIST.txt        ← คำแนะนำสำหรับ end-user
├── .env                   ← config (RTX 3050 Ti preset)
├── main.py                ← FastAPI entry
├── launcher.py            ← (alt: opens browser)
├── requirements.txt       ← สำหรับอ้างอิง
├── app/                   ← source code
├── static/                ← UI (HTML/CSS/JS)
├── data/
│   ├── autosu.db          ← SQLite (สร้างอัตโนมัติตอน first-run)
│   ├── uploads/           ← วิดีโอที่ user upload
│   ├── outputs/           ← วิดีโอที่ burn เสร็จ + .ass + .srt
│   └── cache/             ← HF + triton caches (ไม่บังคับ)
├── models/whisper/
│   └── medium.pt          ← Whisper medium
├── ffmpeg/
│   ├── ffmpeg.exe
│   └── ffprobe.exe
├── samples/
│   ├── thai_test.mp4      ← 23.5s Thai TTS (success case)
│   ├── thai_sample.mp3    ← audio only
│   └── test30s.mp4        ← 30s sine wave (error case)
├── scripts/
│   └── init_db.py         ← first-run DB init
├── logs/
│   └── server.log         ← server stdout/stderr
└── .venv/                 ← Python 3.11 + ทุก package
    └── Scripts/python.exe
```

---

## วิธีใช้

### Windows (recommended — ใช้ exe)

1. Copy folder `dist_exe` ไปที่ไหนก็ได้ (USB, D:, E:, …)
2. Double-click `AutoSuStudio.exe`
3. Browser เปิดอัตโนมัติที่ http://127.0.0.1:55501 (หรือ port ที่ว่าง)
4. Login: `admin@autosu.site` / `admin123` (default)
5. หยุด: double-click `STOP.bat` หรือ close window ของ exe

### Windows (alt — ใช้ bat)

1. Copy folder `dist_exe` ไปที่ไหนก็ได้
2. Double-click `START.bat`
3. ... (เหมือนกัน)

### Any OS (manual)

```bash
cd dist_exe
APP_FFMPEG_PATH=$(pwd)/ffmpeg/ffmpeg.exe \
APP_FFPROBE_PATH=$(pwd)/ffmpeg/ffprobe.exe \
APP_HOST=127.0.0.1 APP_PORT=55501 \
./.venv/Scripts/python.exe main.py   # Windows
# หรือ
./.venv/bin/python main.py           # Linux/macOS
```

---

## ความต้องการ

| ต้องการ | Spec |
|--------|------|
| OS | Windows 10/11 x64 (Win.bat); Linux/macOS works with manual command |
| GPU | NVIDIA (any — fallback chain works) |
| VRAM | 2.5+ GB สำหรับ `speed` mode, 3+ GB สำหรับ `accuracy` |
| Driver | NVIDIA >= 525 (CUDA 12.1) |
| Disk | 7 GB free |
| Internet | **ไม่ต้อง** — ทุกอย่าง bundle แล้ว |

---

## วิธี rebuild

dist_exe/ ไม่ commit ใน git (6.4 GB) — สร้างใหม่ด้วย:

```bash
python scripts/build_dist_exe.py
```

ต้องการ:
- `.venv/` ที่ install dependencies ครบแล้ว
- `models/whisper/medium.pt` (1.5 GB) — Whisper จะ download ตอน first run ถ้าไม่มี
- ffmpeg bundled (script detect จาก WinGet path)

---

## Verified run (RTX 3050 Ti, 2026-08-08)

End-to-end test บนเครื่องนี้ ที่ folder `dist_exe/`:

| Step | Result |
|------|--------|
| Server start (cold) | OK, port 55501 listens |
| `/healthz` | 200, `{"ok":true,"db_ok":true}` |
| Login `admin@autosu.site` | 200, JWT token |
| Upload `thai_test.mp4` (1.14 MB) | 200, upload_id |
| Queue job (mode=speed) | 200, job_id |
| Engine load medium | ~2 min (cold, 1.5 GB read) |
| Transcribe 23.5s Thai | ~10s |
| ffmpeg burn (h264_nvenc) | ~3s |
| Output files | 3 (MP4 1.17 MB + ASS 10.6 KB + SRT 5.9 KB) |
| Total pipeline | ~130s cold, ~17s warm |
| VRAM peak | 3296 MB free / 4096 MB total |

Pipeline ทำงานได้ครบถ้วน — เมื่อ copy folder ไปที่อื่น + double-click START.bat
จะได้ผลเหมือนกัน ไม่ต้องมี internet

---

## Troubleshooting

| ปัญหา | วิธีแก้ |
|-------|--------|
| "Address already in use" | รัน `STOP.bat` ก่อน แล้ว `START.bat` อีกครั้ง |
| "ffmpeg not found" | ตรวจสอบ `dist_exe/ffmpeg/ffmpeg.exe` |
| "Whisper model not found" | ตรวจสอบ `dist_exe/models/whisper/medium.pt` (1.5 GB) |
| Login failed | ลบ `dist_exe/data/autosu.db` แล้ว START.bat (จะ re-init) |
| Server log | `dist_exe/logs/server.log` |
| เปลี่ยน port | แก้ `APP_PORT=55501` ใน `START.bat` |

---

## หมายเหตุ

- dist_exe/ ไม่ได้อยู่ใน git (ดู `.gitignore`)
- สร้างใหม่ด้วย `python scripts/build_dist_exe.py`
- สำหรับ production: ควรเปลี่ยน `APP_AUTH_SECRET` ใน `.env`
- สำหรับ Mac/Linux: รัน `python main.py` หลัง activate venv
- M3 polish (AI spellfix) optional — ถ้าไม่ตั้ง `MINIMAX_API_KEY` จะ skip
