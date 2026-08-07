# 📖 AutoSu Studio — Glossary

> **Audience:** Anyone new to the project or domain.
> **Last updated:** 2026-08-05

---

## 📋 Table of Contents

1. [Project-Specific Terms](#project-specific-terms)
2. [ASR / Speech Recognition](#asr--speech-recognition)
3. [NLP / Thai Language](#nlp--thai-language)
4. [Subtitle Formats](#subtitle-formats)
5. [Video / Encoding](#video--encoding)
6. [AI / ML Models](#ai--ml-models)
7. [Web / API](#web--api)
8. [Database](#database)
9. [DevOps / Linux](#devops--linux)
10. [M3 / API Concepts](#m3--api-concepts)
11. [Metrics / Performance](#metrics--performance)
12. [General Tech](#general-tech)

---

## Project-Specific Terms

### AutoSu Studio
The project. A web app for adding AI-generated subtitles to videos. Built from scratch (2026-08-04) as a clean FastAPI rewrite of the 334-file `tt2026online-v3` codebase.

### Autosu
"Subs" backwards (sub → bus → reversed). The "auto" prefix means AI-generated. So "AutoSu" = "auto-generated subtitles". When you see `autosu` (lowercase) in code, it refers to the same thing.

### SubPro / AB-Roll / AutoMix / etc.
Other subtitle tools in the user's portfolio. Not part of AutoSu Studio, but share patterns (see MEMORY).

### Cutdee SSO
Central auth hub at `https://www.cutdee.com`. NOT integrated with AutoSu Studio (yet — Sprint 5 candidate).

### Freesub
Brand name. Domain `freesub.cutdee.com`. The "Free" refers to free-tier, "sub" = subtitle.

### Guest mode
Auto-create an anonymous user on first visit. No signup, no email verification. User gets `role='guest'`, `email='guest_xxx@anonymous.local'`, random password_hash (no login possible).

### Wizard
The 7-step UI flow for creating a new subtitle job. Steps: 1) upload, 2) language, 3) model, 4) template, 5) settings, 6) confirm, 7) processing.

### Public Gallery
Browse page at `/gallery` showing all `is_public=1` completed jobs. No auth required.

### Preflight
Pre-submission check: VRAM available, time estimate, disk space, file format. Endpoints: `GET /api/preflight`, `POST /api/preflight/warn`.

---

## ASR / Speech Recognition

### ASR
**A**utomatic **S**peech **R**ecognition. Convert speech audio → text. The core AI task in AutoSu Studio.

### Whisper
OpenAI's open-source ASR model. Available in 5 sizes: tiny, base, small, medium, large. `large-v3` is the default. Uses encoder-decoder transformer architecture.

### Pathumma
Thai-specialized ASR by NECTEC (National Electronics and Computer Technology Center, Thailand). Model: `nectec/Pathumma-asr-large-v3`. Trained on Thai speech data. Better than Whisper for Thai (62.3% CER vs Whisper's 70%+).

### Typhoon
Alternative Thai ASR by SCB 10X. Model: `scb10x/typhoon-asr-realtime`. Has known tokenizer bug (missing `ฟ` character, outputs U+FFFD). Pathumma is recommended instead.

### CER
**C**haracter **E**rror **R**ate. Like WER but for characters instead of words. Especially useful for Thai (no word boundaries). Lower is better. 0% = perfect.

Formula: `CER = (substitutions + deletions + insertions) / total_chars_in_ground_truth`

### WER
**W**ord **E**rror **R**ate. Same as CER but for words. Useful for languages with clear word boundaries (English). 0% = perfect.

### RTF
**R**eal **T**ime **F**actor. `RTF = processing_time / audio_duration`. RTF=0.5 means 30s audio → 15s processing (faster than real-time). RTF=2.0 means 60s processing (slower).

### Forced alignment
Timestamp-accurate word boundaries. AutoSu Studio doesn't use traditional forced alignment — it relies on Whisper/Pathumma's segment-level timestamps (looser).

### Forced decoder IDs
Whisper feature. Pass `forced_decoder_ids=[(0, language_token), (1, task_token)]` to lock the model into a specific language/task. Speeds up inference, improves accuracy.

### VAD
**V**oice **A**ctivity **D**etection. Detect when someone is speaking vs silence. Some ASR systems use VAD to skip silent parts. Pathumma/Whisper have built-in VAD.

### Beam search vs Greedy
Decoding strategy. Greedy: pick highest-prob token at each step (fast, less accurate). Beam search: explore N alternative paths (slower, more accurate). Whisper default: greedy.

---

## NLP / Thai Language

### pythainlp
The Python library for Thai NLP. `pip install pythainlp`. Used for word tokenization.

### newmm
Default word tokenizer in pythainlp. Dictionary-based, handles longest-match. **NOT** ML-based — pure rule. Good for clean Thai text, struggles with typos/loanwords.

### word_tokenize
Function: `pythainlp.tokenize.word_tokenize(text, engine='newmm')`. Returns list of words. Example:
```python
word_tokenize("ทดสอบภาษาไทย", engine='newmm')
# → ['ทดสอบ', 'ภาษาไทย']
```

### longest-match
Algorithm used by newmm. Greedily match longest known word from left to right. Example: "โรงเรียน" → ['โรงเรียน'] (1 word, not 3).

### Thai segmentation
The hard problem of finding word boundaries in unspaced Thai. Different from English where spaces separate words. Done by pythainlp in AutoSu Studio.

### ICU vs newmm
Two main Thai tokenizers. newmm is faster, ICU is more accurate for edge cases. AutoSu Studio uses newmm.

### Syllable vs word
Thai has clear syllables but no spaces between words. So "ฉันชอบกินข้าว" (I like to eat rice) could be: 4 syllables OR 3 words (ฉัน/ชอบ/กินข้าว).

### Pathumma output
Pathumma outputs characters/syllables, NOT words. AutoSu Studio runs pythainlp over the output to get word boundaries for readable subtitles.

---

## Subtitle Formats

### SRT
**S**ub**R**ip **T**ext. Most common subtitle format. Plain text with timestamps.

```
1
00:00:00,000 --> 00:00:02,000
Hello world

2
00:00:02,500 --> 00:00:05,000
This is a test
```

Extension: `.srt`. Encoding: UTF-8.

### ASS / SSA
**A**dvanced **S**ub**S**tation **A**lpha. More powerful than SRT: styles, positioning, effects.

```
[Script Info]
Title: Test
ScriptType: v4.00+

[V4+ Styles]
Format: Name, Fontname, Fontsize, ...
Style: Default,Noto Sans Thai,42,...

[Events]
Format: Layer, Start, End, Style, ...
Dialogue: 0,0:00:00.00,0:00:02.00,Default,,Hello world
```

Extension: `.ass`. Used by AutoSu Studio for burn (richer styling than SRT).

### VTT
**W**eb**V**ideo **T**ext **T**racks. Web standard. Like SRT but with `WEBVTT` header.

```
WEBVTT

00:00:00.000 --> 00:00:02.000
Hello world
```

Extension: `.vtt`. AutoSu Studio exports VTT in addition to SRT.

### Burn
The act of "burning" (permanently embedding) subtitles into a video. After burn, the subtitles can't be removed (vs soft subs which can be turned off).

### Soft subs
Subtitles as a separate file (SRT, ASS) embedded in MKV/MP4 container, but not rendered into the video frames. Can be toggled by the viewer.

### Cue
A single subtitle entry with start time, end time, and text. "Cue" comes from broadcast captioning.

### Cue grouping
AutoSu Studio feature: group multiple short tokens (1-3 chars from Pathumma) into a single cue with `max_words_per_line` (default 4). Without grouping, Thai subtitles would be unreadable.

### max_words_per_line
Setting in `autosu_settings.py`. Default: 4. Range: 1-10. Lower = snappier (more cues, shorter). Higher = more text per cue.

---

## Video / Encoding

### H.264 / AVC
**A**dvanced **V**ideo **C**oding. Most common video codec. Compatible everywhere (iOS, Android, web, TV). File extensions: `.mp4`, `.m4v`. AutoSu Studio default output.

### H.265 / HEVC
**H**igh **E**fficiency **V**ideo **C**oding. Newer, 50% smaller files at same quality. Less compatible (iOS 11+, Android 5+). Not used by AutoSu Studio (compatibility > size).

### libx264
CPU encoder for H.264. Universal, slower than GPU. Used by AutoSu Studio as primary.

### h264_nvenc
GPU encoder for H.264 (NVIDIA). 5-10x faster than libx264 but lower quality at same bitrate. Not used by AutoSu Studio (RTX 3050 = shared, slower GPU).

### MP4
Container format. Holds H.264 video + AAC audio. Most universal. AutoSu Studio output.

### MKV
**M**atroska **V**ideo. Open container, supports many codecs. Better than MP4 for soft subs. AutoSu Studio outputs MP4 (for compat).

### MOV
Apple's QuickTime container. Like MP4 but Apple-flavored. iPhones record in MOV. AutoSu Studio auto-converts to MP4 on upload.

### AVI
Old Microsoft container. Avoid.

### CRF
**C**onstant **R**ate **F**actor. Quality-based bitrate. Range: 0-51 (lower = better). ffmpeg default for libx264: 23. AutoSu Studio default: 23.

### Bitrate
Bits per second of video. Higher = better quality, larger file. AutoSu Studio default: variable (CRF-based), results in ~10-15 Mbps for 1080p.

### Resolution
Width × height. Common: 1920×1080 (FHD), 1280×720 (HD), 1080×1920 (vertical/TikTok). AutoSu Studio preserves input resolution.

### framerate / FPS
Frames per second. Common: 24 (cinema), 30 (web), 60 (gaming). AutoSu Studio preserves input FPS.

### Keyframe (I-frame)
Full frame, no reference to other frames. Set every N seconds (default: every 10s in ffmpeg). Enables fast seek.

### GOP
**G**roup **O**f **P**ictures. Distance between I-frames. Smaller GOP = better seek, larger file.

---

## AI / ML Models

### Transformer
Neural network architecture with self-attention. Foundation of GPT, Whisper, Pathumma, BERT. Invented by Google 2017.

### HuggingFace (HF)
Company + platform for sharing ML models. `huggingface.co`. AutoSu Studio downloads Pathumma from here.

### safetensors
File format for storing model weights. Safer than pickle (no arbitrary code execution). Pathumma ships as safetensors.

### ctranslate2
Fast inference engine for transformer models. Used by faster-whisper. C++ backend, 4x faster than PyTorch.

### faster-whisper
Re-implementation of Whisper using ctranslate2. 4x faster than openai-whisper. **NOTE**: cannot load all HF models — only those with CTranslate2 conversion (Pathumma yes, Typhoon no).

### openai-whisper
Original Whisper implementation. Pure PyTorch. Slower but more compatible. AutoSu Studio uses this for standard Whisper (tiny/base/small/medium/large).

### Tokenizer
Converts text ↔ token IDs (numbers). Pathumma/Whisper each have their own. Missing tokenizer → falls back to `openai/whisper-tiny`.

### Vocab
The set of unique tokens a model knows. If a character isn't in vocab, the model outputs U+FFFD (replacement char). Typhoon has this bug for `ฟ`.

### FP16 / FP32 / BF16
**F**loating **P**oint precision. 16-bit (half), 32-bit (single), 16-bit (brain). FP16 uses half the VRAM of FP32 with minor accuracy loss. AutoSu Studio uses FP16 by default.

### Quantization
Reduce model precision (e.g., INT8, INT4). Smaller model, less VRAM, slightly worse accuracy. AutoSu Studio doesn't quantize (uses native FP16).

### VRAM
**V**ideo **R**AM. GPU memory. RTX 3050 has 6 GB. Pathumma uses 2.3 GB. Whisper large uses 10 GB (doesn't fit).

---

## Web / API

### FastAPI
Modern Python web framework. Async, type-driven, auto OpenAPI docs. AutoSu Studio's foundation.

### uvicorn
ASGI server that runs FastAPI. Fast, uvloop-based.

### ASGI
**A**synchronous **S**erver **G**ateway **I**nterface. Python standard for async web (vs WSGI for sync).

### Pydantic
Data validation library. FastAPI uses it for request/response models. Type-driven.

### Endpoint
A URL pattern + HTTP method that does something. `POST /api/jobs` = "create a job".

### REST
**Re**presentational **S**tate **T**ransfer. Architectural style. AutoSu Studio is mostly RESTful (some pragmatism for WebSocket).

### WebSocket
Bidirectional persistent connection. Used for real-time progress. `ws://` or `wss://`. AutoSu Studio: `/ws/jobs/{id}`.

### CORS
**C**ross-**O**rigin **R**esource **S**haring. Browser security: prevent JS from calling other domains. AutoSu Studio allows same-origin only.

### JWT
**J**SON **W**eb **T**oken. Stateless auth token. AutoSu Studio uses 15-min access + 30-day refresh.

### Bearer token
The `Authorization: Bearer <token>` header. Standard for API auth.

### PAT
**P**ersonal **A**ccess **T**oken. Long-lived API token, not tied to web session. Format: `pat_<32-char>`. AutoSu Studio: `/api/tokens`.

### bcrypt
Password hashing function. Slow by design (resists brute force). AutoSu Studio: `passlib.hash.bcrypt`.

### Hash
One-way function. `bcrypt(password) → hash` (can't reverse). Stored in DB, compared on login.

### Salt
Random bytes added to password before hash. Prevents rainbow tables. AutoSu Studio: bcrypt handles internally.

### TTL
**T**ime **T**o **L**ive. How long a token/session is valid. AutoSu Studio: `APP_AUTH_ACCESS_TTL_SEC=900` (15 min).

---

## Database

### SQLite
File-based SQL database. Zero-config. AutoSu Studio dev backend.

### MySQL
Server-based SQL database. Multi-user, concurrent. AutoSu Studio prod backend (<mysql-host>:3306).

### PyMySQL
Pure-Python MySQL client. No C dependencies. Used by AutoSu Studio.

### Schema
The structure of the database (tables, columns, types). Defined in `app/db.py` `init_schema()`.

### Migration
A change to the schema. AutoSu Studio: not yet using Alembic (TODO Sprint 5).

### Index
A data structure for fast lookups. Trade: faster reads, slower writes, more storage. AutoSu Studio: `idx_users_email`, `idx_events_job`, etc.

### Foreign Key (FK)
A column that references another table's primary key. Enforces referential integrity. AutoSu Studio: `jobs.user_id → users.id`.

### ON DELETE CASCADE
When parent row is deleted, child rows are auto-deleted. AutoSu Studio: `job_events.job_id → jobs.id`.

### Placeholder
The `?` in SQL queries. SQLite uses `?`, MySQL uses `%s`. AutoSu Studio's `app/db.py` auto-translates.

### SQL Injection
Attack: inject malicious SQL via user input. Defense: parameterized queries (placeholders). AutoSu Studio: all queries parameterized.

### Row-level locking
One transaction locks a row, blocking others. AutoSu Studio worker claim uses atomic `UPDATE ... WHERE status=pending`.

---

## DevOps / Linux

### systemd
Linux init system + service manager. AutoSu Studio runs as a systemd service.

### service unit
File at `/etc/systemd/system/<name>.service` describing a service. AutoSu Studio: `autosu-studio.service`.

### systemctl
CLI for systemd. `systemctl status/start/stop/restart`.

### journalctl
CLI for systemd logs. `journalctl -u <unit>` = logs for a service.

### nginx
Web server / reverse proxy. AutoSu Studio: SSL termination, static files, WebSocket upgrade.

### Let's Encrypt (certbot)
Free SSL/TLS certs. AutoSu Studio: `freesub.cutdee.com` cert auto-renews.

### SSL / TLS
**S**ecure **S**ockets **L**ayer / **T**ransport **L**ayer **S**ecurity. Encryption for HTTPS. AutoSu Studio: TLS 1.2+.

### Reverse proxy
Server in front of your app. Handles SSL, serves static, load balances. AutoSu Studio: nginx in front of uvicorn.

### WSGI / ASGI
Python web server interfaces. ASGI = async, supports WebSocket. FastAPI uses ASGI.

### Virtual environment (venv)
Isolated Python install. `python -m venv .venv`. AutoSu Studio: `.venv/` in app dir.

### pip
Python package manager. `pip install <package>`.

### requirements.txt
Pinned dependency list. AutoSu Studio: `requirements.txt` in root.

### systemd ProtectHome
Security feature: makes `/home`, `/root` inaccessible to the service. AutoSu Studio: needs to set `ReadWritePaths=/home/sj88` for pythainlp.

### fail2ban
Brute-force protection. Bans IPs after N failed logins. AutoSu Studio server: enabled for SSH.

### nvidia-smi
NVIDIA **S**ystem **M**anagement **I**nterface. CLI for GPU stats.

### CUDA
NVIDIA's GPU computing platform. Required for Whisper/Pathumma on GPU.

### cuDNN
NVIDIA's deep learning primitives library. Auto-installed with PyTorch.

---

## M3 / API Concepts

### M3 / M2.7
Model versions. M3 = newer (Anthropic-compat), M2.7 = older (OpenAI-compat). Auto-detected from model name.

### Anthropic-compat vs OpenAI-compat
Two API styles. M3 uses Anthropic's `messages` format. M2.7 uses OpenAI's `chat.completions`. AutoSu Studio auto-switches.

### Thinking mode
M3 feature: explicit reasoning before answer. Returns `<think>...</think>` blocks. AutoSu Studio strips these before display.

### Spellfix
AutoSu Studio's M3 use case: clean up ASR output (typos, wrong characters, missing spaces). Done in batches of 40 cues.

### Template suggestion
Another M3 use case: given a video's content, suggest the best subtitle template. Done via `POST /api/autosu/suggest-templates`.

### Context window
How much text the model can "see" at once. M3: 1M tokens. Pathumma/Whisper: much smaller (30s of audio).

### Token (LLM)
~4 characters of text. M3 1M context = ~4M chars = ~600K words.

### Hallucination
Model generates plausible-sounding but wrong text. M3 minimal, Whisper moderate (especially in silence).

### Temperature
Randomness. 0 = deterministic, 1 = creative. AutoSu Studio: 0.1 for spellfix (slightly creative for fixes).

---

## Metrics / Performance

### p50 / p95 / p99
**P**ercentile. p50 = median, p95 = 95% of requests faster than this, p99 = 99%. Useful for SLAs.

### Latency
Time from request to response. AutoSu Studio target: < 100ms for API, < 60s for job.

### Throughput
Requests per second. AutoSu Studio: low traffic (~1 RPS), not a concern.

### Memory leak
Process RAM grows over time. AutoSu Studio: bounded by `APP_WHISPER_CACHE_MAX_MODELS=2` and per-job cleanup.

### RSS
**R**esident **S**et **S**ize. Actual RAM used by a process. AutoSu Studio: ~500 MB base + 2.3 GB when Pathumma loaded.

### VRAM
**V**ideo **R**AM. GPU memory. RTX 3050 = 6 GB. Pathumma = 2.3 GB.

### Disk I/O
Read/write operations to disk. SSD vs HDD matters. AutoSu Studio uploads/outputs are I/O heavy.

### Network bandwidth
Bits per second of network. AutoSu Studio: 1 Gbps (VPS), not a bottleneck.

### GPU utilization
% of GPU compute used. `nvidia-smi` shows this. 100% = fully busy, 0% = idle.

### SM
**S**treaming **M**ultiprocessor. NVIDIA GPU compute unit. RTX 3050 = 16 SMs.

---

## General Tech

### Git
Version control. AutoSu Studio: `lnwsj/autosu-studio` (private).

### GitHub
Git hosting + issues + PRs. AutoSu Studio repo there.

### Commit
A snapshot of changes. AutoSu Studio uses `feat:`, `fix:`, `docs:`, `chore:` prefixes.

### PR / MR
**P**ull **R**equest (GitHub) / **M**erge **R**equest (GitLab). Propose changes to main branch.

### Branch
Parallel version of code. AutoSu Studio: `main` is production.

### Tag
Named pointer to a commit. AutoSu Studio: `v1.0.0`, `v1.1.0`, etc.

### Semantic versioning
MAJOR.MINOR.PATCH. AutoSu Studio follows this. See CHANGELOG.md.

### CI/CD
**C**ontinuous **I**ntegration / **C**ontinuous **D**eployment. Auto-test + auto-deploy. AutoSu Studio: not yet (manual deploy).

### Linux
OS. AutoSu Studio runs on Ubuntu 22.04 LTS.

### Ubuntu
Linux distribution. AutoSu Studio: 22.04 LTS (until 2027).

### systemd / journald
See above.

### bash
Shell scripting. AutoSu Studio: deploy + monitor scripts in bash.

### Cron
Time-based job scheduler. AutoSu Studio: 5-min monitor cron.

### Cron expression
`m h dom mon dow` = minute, hour, day-of-month, month, day-of-week. `*/5 * * * *` = every 5 min.

---

## Related Documents

- **ARCHITECTURE.md** — System overview
- **DATABASE.md** — Schema, queries
- **RUNBOOK.md** — Operations
- **TROUBLESHOOTING.md** — Issue cookbook
- **CHANGELOG.md** — Version history
- **CONTRIBUTING.md** — How to contribute
- **README.md** — Quick start
