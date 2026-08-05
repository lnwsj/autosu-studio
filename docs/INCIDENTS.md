# 🚨 Incident Postmortems

> **Audience:** SRE, on-call, anyone learning from past issues.
> **Format:** [Etsy Debriefing Framework](https://extfiles.etsy.com/DebriefingFacilitationGuide.pdf) — light version.
> **Last updated:** 2026-08-05

---

## 📋 Table of Contents

1. [How to Use This Document](#how-to-use-this-document)
2. [INC-2026-08-05-01: Pathumma "err=th" — burn always skipped](#inc-2026-08-05-01-pathumma-errth)
3. [INC-2026-08-05-02: pythainlp Permission Denied on /home/sj88](#inc-2026-08-05-02-pythainlp-permission-denied)
4. [INC-2026-08-05-03: WebSocket 502 Through nginx](#inc-2026-08-05-03-websocket-502-nginx)
5. [INC-2026-08-05-04: Pathumma cues unreadable (1-3 char tokens)](#inc-2026-08-05-04-pathumma-cues-unreadable)
6. [INC-2026-08-05-05: VRAM contention with dubbing service](#inc-2026-08-05-05-vram-contention)
7. [INC-2026-08-04-01: Pathumma model download fails (typhoon tokenizer bug)](#inc-2026-08-04-01-pathumma-download)
8. [INC-2026-08-04-02: Service crash on startup (missing transformers/soundfile)](#inc-2026-08-04-02-missing-deps)
9. [INC-2026-08-04-03: nginx 502 — freesub.cutdee.com HTTP only](#inc-2026-08-04-03-nginx-502)
10. [INC-2026-08-02-01: Worker stuck — job in running for 12+ hours](#inc-2026-08-02-01-worker-stuck)

---

## How to Use This Document

Each incident follows this structure:

- **Summary** — what happened, in 1-2 sentences
- **Impact** — who was affected, for how long
- **Timeline** — when each step happened (T+0 = when detected)
- **Root Cause** — the underlying issue
- **Resolution** — what fixed it
- **Lessons Learned** — what to do differently
- **Action Items** — preventive measures

When writing a new postmortem:
- Be specific (not "the system broke" — "the pathumma function returned a non-empty string causing burn to skip")
- Be blameless (focus on systems, not individuals)
- Focus on improvements, not blame

---

## INC-2026-08-05-01: Pathumma "err=th"

### Summary
Pathumma-based jobs completed ASR but immediately failed at the burn step with `err=th`. The error wasn't a real error — it was the detected language code being passed as the error string.

### Impact
- **Duration:** ~30 minutes (15:00-15:30 UTC, 2026-08-05)
- **Users affected:** All Thai-language jobs during that window
- **Severity:** High (feature broken)

### Timeline
- **T+0 (15:00):** User reports Thai jobs failing with "err=th" in job detail
- **T+5 (15:05):** Check log, see `_run_ffmpeg_burn()` skips when `err != ""`
- **T+10 (15:10):** Find `_extract_cues_pathumma()` returns `(cues, detected_language)` — the language string is being treated as an error
- **T+15 (15:15):** Fix: return `(cues, "")` instead — empty string means "no error"
- **T+20 (15:20):** Test with 27s video — works! 24 cues produced, burned successfully
- **T+30 (15:30):** Commit `553fc80` to main, deploy

### Root Cause
```python
# In _extract_cues_pathumma() — WRONG:
return cues, detected_language  # "th" treated as error

# Caller checks: if err != "": skip burn
# So: skip burn because err = "th"
```

The function signature implied `(cues, error)` tuple, but the developer treated `detected_language` as a non-error return value. The caller interpreted it as an error string.

### Resolution
```python
# FIXED:
return cues, ""  # empty string = no error
```

The detected language is no longer returned (caller doesn't need it — language is in job settings).

### Lessons Learned
1. **Function signatures matter** — return type should be obvious from name. Rename to `_extract_cues_with_lang()` to be explicit.
2. **Type-driven design** — use a NamedTuple or dataclass instead of bare tuples. `CueResult(cues=cues, error=err, language=lang)` would have caught this.
3. **Empty string ≠ valid error** — use `Optional[str] = None` and check `if err is not None`, not `if err`.
4. **Test the burn step** — unit test should verify burn happens after ASR.

### Action Items
- [ ] Refactor `(cues, error)` → `CueResult` dataclass (Sprint 5)
- [ ] Add unit test for burn skip logic
- [ ] Add type hints to all return values

---

## INC-2026-08-05-02: pythainlp Permission Denied

### Summary
pythainlp (Thai word tokenizer) crashed with `Permission denied: '/home/sj88'` when loading newmm dictionary. Caused by systemd's `ProtectHome=true` security feature.

### Impact
- **Duration:** ~20 minutes (14:00-14:20 UTC, 2026-08-05)
- **Users affected:** All Thai jobs
- **Severity:** High

### Timeline
- **T+0 (14:00):** Submit a Thai job, fails with "pythainlp unavailable"
- **T+2 (14:02):** Test pythainlp manually in venv — works
- **T+5 (14:05):** Test pythainlp from service context — fails with PermissionError
- **T+8 (14:08):** Check journal: `Permission denied: '/home/sj88'`
- **T+10 (14:10):** Realize systemd `ProtectHome=true` blocks `/home/sj88`
- **T+15 (14:15):** Add `ReadWritePaths=/opt/autosu-studio /home/sj88` to service unit
- **T+20 (14:20):** Restart, test — works!

### Root Cause
systemd security feature `ProtectHome=true` (default in our service unit) makes `/home`, `/root`, and `/run/user` inaccessible to the service. pythainlp's newmm engine tries to write its dictionary cache to `/home/sj88/.local` (the default user cache), which is blocked.

### Resolution
```ini
# /etc/systemd/system/autosu-studio.service
[Service]
# ... existing config ...
ReadWritePaths=/opt/autosu-studio /home/sj88  # <-- ADD THIS

# Apply
sudo systemctl daemon-reload
sudo systemctl restart autosu-studio.service
```

Alternative (better long-term): set `XDG_CACHE_HOME=/opt/autosu-studio/data/cache` in `.env` so pythainlp writes to a writable location, and don't need to disable `ProtectHome`.

### Lessons Learned
1. **systemd hardening is sneaky** — `ProtectHome` is a great security feature but breaks apps that use `~/` paths.
2. **XDG base dirs** — apps should respect `XDG_CACHE_HOME` etc. and not assume `~/`.
3. **Test in service context** — testing in shell venv ≠ testing under systemd.
4. **Document dependencies** — if your app needs `/home/sj88`, document it!

### Action Items
- [x] Add `ReadWritePaths` to service unit (DONE)
- [x] Set `XDG_CACHE_HOME` in `.env` (DONE)
- [ ] Add systemd hardening guide to RUNBOOK.md

---

## INC-2026-08-05-03: WebSocket 502 Through nginx

### Summary
WebSocket connections from browser to `/ws/jobs/{id}` returned 502 through nginx, even though the FastAPI backend was running.

### Impact
- **Duration:** ~1 hour (16:00-17:00 UTC, 2026-08-05)
- **Users affected:** All users using live progress
- **Severity:** Medium (fallback to polling works)

### Timeline
- **T+0 (16:00):** Real-time progress stops working, UI shows "Disconnected"
- **T+5 (16:05):** Check nginx logs — `502 Bad Gateway` on `/ws/`
- **T+10 (16:10):** Test WS directly to FastAPI: `wscat -c ws://127.0.0.1:55501/ws/jobs/test` — works!
- **T+15 (16:15):** Realize nginx config missing WS upgrade headers
- **T+30 (16:30):** Try: `proxy_set_header Upgrade $http_upgrade; proxy_set_header Connection "upgrade";` in `/ws/` location
- **T+45 (16:45):** Still 502 — realize the `proxy_pass http://127.0.0.1:55501;` was stripping path prefix
- **T+55 (16:55):** Fix: use `proxy_pass http://127.0.0.1:55501$request_uri;` to preserve path
- **T+60 (17:00):** Test — works!

### Root Cause
Two nginx config issues:
1. Missing WebSocket upgrade headers (`Upgrade`, `Connection: upgrade`)
2. `proxy_pass` with trailing `/` was rewriting the path, breaking WS routing

### Resolution
```nginx
# /etc/nginx/sites-enabled/freesub.cutdee.com.ssl.conf
location /ws/ {
    proxy_pass http://127.0.0.1:55501$request_uri;  # preserve path
    proxy_http_version 1.1;
    proxy_set_header Upgrade $http_upgrade;
    proxy_set_header Connection "upgrade";
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_read_timeout 86400s;  # 24h, no timeout
}
```

### Lessons Learned
1. **nginx WS gotcha** — needs upgrade headers + `proxy_http_version 1.1` + `Connection: upgrade`
2. **`proxy_pass` with trailing `/` strips prefix** — without it, preserves
3. **Test through full stack** — FastAPI working ≠ full stack working
4. **nginx `map` directive** — use `map $http_upgrade $connection_upgrade` for default fallback

### Action Items
- [x] Fix nginx config (DONE)
- [x] Add WebSocket to RUNBOOK.md troubleshooting (DONE)
- [ ] Add nginx config template to deploy/nginx/

---

## INC-2026-08-05-04: Pathumma Cues Unreadable

### Summary
Pathumma output was producing 1-3 character tokens per cue, displayed at 0.25s each. Thai subtitles were unreadable.

### Impact
- **Duration:** ~45 minutes (17:30-18:15 UTC, 2026-08-05)
- **Users affected:** All Pathumma jobs after first integration
- **Severity:** High (feature unusable)

### Timeline
- **T+0 (17:30):** User reports Thai subtitles show as random characters at high speed
- **T+5 (17:35):** Check output: SRT has 90+ cues, each 1-3 chars
- **T+10 (17:40):** Realize Pathumma outputs characters, not words. No word boundary info.
- **T+20 (17:50):** Add pythainlp `word_tokenize` to group tokens
- **T+30 (18:00):** First try: 1 token per cue (still 1-3 chars). Bad.
- **T+40 (18:10):** Add `max_words_per_line=4` setting, group every 4 tokens into 1 cue
- **T+45 (18:15):** Test: 24 cues × 1.16s each, readable! Commit `c1460ad`

### Root Cause
Pathumma's output format is character/syllable-level, not word-level. Without grouping, each character became a separate cue, displayed for 0.25s (1 frame at 4 FPS or similar).

### Resolution
Added cue grouping logic:

```python
def _thai_segment_chunks(text: str, settings: AutoSuSettings, log) -> list[str]:
    """Group tokens into chunks of max_words_per_line."""
    try:
        from pythainlp.tokenize import word_tokenize
        words = word_tokenize(text, engine='newmm')
    except Exception:
        words = list(text)  # fallback: 1 char per word
    
    chunks = []
    for i in range(0, len(words), settings.max_words_per_line):
        chunks.append(' '.join(words[i:i+settings.max_words_per_line]))
    return chunks

# Distribute timing evenly across segment
def _distribute_cues(chunks, seg_start, seg_end):
    seg_duration = seg_end - seg_start
    cue_duration = seg_duration / len(chunks)
    return [
        Cue(
            start=seg_start + i * cue_duration,
            end=seg_start + (i + 1) * cue_duration,
            text=chunk,
        )
        for i, chunk in enumerate(chunks)
    ]
```

### Lessons Learned
1. **ASR output format varies** — Whisper gives words, Pathumma gives chars. Adapter needed.
2. **Subtitle readability** — 0.25s/cue is unreadable. 1-2s is the sweet spot.
3. **Configurable** — `max_words_per_line` should be user-tunable (1=snappy, 5=educational).
4. **Test with real output** — don't just check "ASR produced text" — verify it's readable in a video player.

### Action Items
- [x] Add `max_words_per_line` to settings (DONE)
- [x] Add i18n helper text for the setting (DONE)
- [ ] Add unit test for cue grouping
- [ ] Add benchmark for different `max_words_per_line` values

---

## INC-2026-08-05-05: VRAM Contention

### Summary
User's dubbing service (1.9 GB VRAM) and autosu Pathumma (2.3 GB VRAM) together exceeded the 6 GB RTX 3050 budget, causing CUDA OOM errors intermittently.

### Impact
- **Duration:** Ongoing (low frequency)
- **Users affected:** Users who submitted jobs while dubbing was active
- **Severity:** Medium (some jobs fail, retry usually works)

### Timeline
- **T+0 (18:30):** User reports intermittent CUDA OOM on Pathumma jobs
- **T+5 (18:35):** Check VRAM: `nvidia-smi` shows dubbing (1.9 GB) + autosu (2.3 GB) = 4.2 GB, should fit
- **T+10 (18:40):** Realize: model load peak is 5.5 GB (during initialization), exceeds 4.2 GB available
- **T+15 (18:45):** Solutions: (1) wait for dubbing to finish, (2) user manually kills dubbing, (3) use smaller model
- **T+20 (18:50):** Add `preflight` check that warns if model peak + 1.9 GB > available
- **T+30 (19:00):** Preflight endpoint deployed. Users see warning before submit.

### Root Cause
Model peak VRAM (during PyTorch load + first inference) is significantly higher than steady-state VRAM. Pathumma: 2.3 GB steady, 5.5 GB peak. Combined with dubbing (1.9 GB), peak total is 7.4 GB, exceeding 6 GB.

### Resolution
Added preflight check:

```python
# app/routers/preflight.py
@router.get("")
async def check_vram():
    free_vram = get_free_vram_mb()
    model_peak = get_model_peak_vram_mb()  # 5500 for Pathumma
    other_usage = get_other_gpu_usage_mb()  # 1900 for dubbing
    
    if model_peak + other_usage > 6144:
        return {"ok": False, "warning": "Model peak + other usage exceeds 6GB"}
    return {"ok": True}
```

UI shows warning: "VRAM อาจไม่พอ — โปรดปิดบริการอื่นที่ใช้ GPU ก่อน"

### Lessons Learned
1. **Peak vs steady VRAM** — model load peaks are 2-3x steady state
2. **Shared GPU is risky** — multi-tenant GPU = intermittent failures
3. **Preflight is valuable** — better to warn than fail mid-job
4. **Document VRAM budget** — for each model, document peak + steady

### Action Items
- [x] Add preflight check (DONE)
- [x] Document VRAM in PERFORMANCE.md (TODO)
- [ ] Add VRAM contention auto-retry (backoff + retry)
- [ ] Consider model quantization (INT8) to reduce peak

---

## INC-2026-08-04-01: Pathumma Model Download

### Summary
Initial Pathumma integration failed — model download was slow (2.9 GB), and once downloaded, the tokenizer was missing for some variants.

### Impact
- **Duration:** ~2 hours (10:00-12:00 UTC, 2026-08-04)
- **Users affected:** Devs trying to test Pathumma
- **Severity:** Medium (slowdown, not blocker)

### Timeline
- **T+0 (10:00):** First Pathumma integration attempt
- **T+30 (10:30):** Model download: 2.9 GB, takes 4-5 min over 1 Gbps
- **T+60 (11:00):** Load fails: "Tokenizer not found"
- **T+90 (11:30):** Realize: Pathumma doesn't ship `tokenizer.json`. Need fallback.
- **T+120 (12:00):** Add fallback: use `openai/whisper-tiny` tokenizer
- **T+130 (12:10):** Test works!

### Root Cause
Pathumma (Nectec) ships as safetensors but doesn't include `tokenizer.json`. HF transformers expects it for some operations.

### Resolution
```python
# In _extract_cues_pathumma() — defensive loading:
try:
    tokenizer = AutoTokenizer.from_pretrained(model_name)
except OSError:
    log(f"No tokenizer for {model_name}, using whisper-tiny fallback")
    tokenizer = AutoTokenizer.from_pretrained("openai/whisper-tiny")
```

Also added pre-download to `models/pathumma/` to avoid 2.9 GB download on first use.

### Lessons Learned
1. **Not all HF models are complete** — some ship weights only, need tokenizer separately
2. **Pre-download large models** — avoid surprising users with 3 GB download
3. **Defensive loading** — try the standard, fall back gracefully
4. **Document dependencies** — if your model needs a tokenizer, say so

### Action Items
- [x] Add fallback tokenizer (DONE)
- [x] Pre-download model (DONE)
- [x] Document in RECIPES/add-model.md (DONE)
- [ ] Add health check that verifies model is loadable

---

## INC-2026-08-04-02: Missing Dependencies

### Summary
After deploy, the service failed to start with `ModuleNotFoundError: No module named 'transformers'`. The new Pathumma code required `transformers`, `torch`, `soundfile` which weren't in `requirements.txt`.

### Impact
- **Duration:** ~15 minutes
- **Users affected:** All users (service down)
- **Severity:** High (full outage)

### Timeline
- **T+0:** Deploy new code
- **T+1:** Service fails to start
- **T+5:** Check journal: `ModuleNotFoundError: No module named 'transformers'`
- **T+8:** Add to requirements.txt: `transformers`, `torch`, `soundfile`
- **T+12:** `pip install -r requirements.txt`
- **T+15:** Restart, works

### Root Cause
requirements.txt was out of date. New code required new deps but they weren't listed.

### Resolution
Updated `requirements.txt`:

```text
# ASR
openai-whisper==20231117
transformers==4.50.0  # <-- ADDED
torch==2.5.0  # <-- ADDED
soundfile==0.12.1  # <-- ADDED

# Thai NLP
pythainlp==5.0.4
```

### Lessons Learned
1. **requirements.txt must be updated with code** — easy to forget
2. **Test on clean venv** — if you can deploy from a fresh venv, requirements are correct
3. **Pin versions** — `transformers==4.50.0` not `transformers>=4.0`
4. **CI would catch this** — install fresh + test in CI

### Action Items
- [x] Update requirements.txt (DONE)
- [ ] Add CI to verify clean install (TODO Sprint 5)
- [ ] Add pre-commit hook to check imports match requirements

---

## INC-2026-08-04-03: nginx 502 — freesub.cutdee.com HTTP Only

### Summary
The `freesub.cutdee.com` domain was returning 502 because only the HTTP server block was configured in nginx, but the SSL block was missing.

### Impact
- **Duration:** Several hours (HTTP worked, HTTPS didn't)
- **Users affected:** Users trying to use HTTPS
- **Severity:** Medium (workaround: use HTTP, or use IP)

### Timeline
- **T+0:** User reports `https://freesub.cutdee.com` returns 502
- **T+5:** Check nginx: only `freesub.cutdee.com.conf` exists (HTTP, port 80)
- **T+10:** No SSL block. The cert exists (`/etc/letsencrypt/live/freesub.cutdee.com/`)
- **T+30:** Create `freesub.cutdee.com.ssl.conf` with SSL config
- **T+45:** Test: HTTPS works!

### Root Cause
Initial nginx setup only configured the HTTP server block. When Let's Encrypt issued the cert, the SSL block wasn't created. Only HTTP→FastAPI worked, HTTPS was 502.

### Resolution
Created `/etc/nginx/sites-enabled/freesub.cutdee.com.ssl.conf`:

```nginx
server {
    listen 443 ssl;
    server_name freesub.cutdee.com;
    
    ssl_certificate /etc/letsencrypt/live/freesub.cutdee.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/freesub.cutdee.com/privkey.pem;
    
    # ... rest of config (proxy to FastAPI, static files, etc.)
}
```

### Lessons Learned
1. **certbot --nginx** should auto-create SSL block, but didn't for this domain
2. **Test both HTTP and HTTPS** — easy to only test one
3. **Manual SSL block** — sometimes need to write it yourself
4. **Document nginx setup** — for reproducibility

### Action Items
- [x] Add SSL block (DONE)
- [x] Add to deploy/nginx/ (DONE in commit 877d982)
- [ ] Add deploy test that verifies both HTTP and HTTPS work

---

## INC-2026-08-02-01: Worker Stuck

### Summary
A job was stuck in `status='running'` for 12+ hours. Worker was alive but not processing it. Caused by a ffmpeg subprocess hang.

### Impact
- **Duration:** 12 hours (job stuck), 10 min (recovery)
- **Users affected:** 1 user (the job owner)
- **Severity:** High for that user (lost 30+ min of work)

### Timeline
- **T+0 (Day 1, 14:00):** User submits 30-min video for subtitle
- **T+0+5min:** ASR completes (Pathumma), burn starts
- **T+0+10min:** Burn hangs (ffmpeg stuck on large output)
- **T+0+30min:** Should have been done, but `status='running'`
- **T+12h (Day 2, 02:00):** User notices, contacts support
- **T+12h+5min:** Manually mark as error
- **T+12h+10min:** Add 5-min timeout to ffmpeg calls
- **T+12h+30min:** Add `recover_stale_jobs()` to startup — auto-mark running > 30 min as error

### Root Cause
ffmpeg subprocess hung (probably on a malformed frame). Worker waited indefinitely. No timeout, no heartbeat.

### Resolution
1. **Add timeout to ffmpeg calls:**

```python
# app/core/ffmpeg.py
def run_ffmpeg(args, timeout_sec=300):
    proc = subprocess.Popen(args, ...)
    try:
        proc.wait(timeout=timeout_sec)
    except subprocess.TimeoutExpired:
        proc.kill()
        raise FfmpegTimeoutError(...)
```

2. **Add stale job recovery on startup:**

```python
# app/main.py lifespan
async def recover_stale_jobs():
    # Mark jobs running > 30 min as error
    db.execute("""
        UPDATE jobs SET status='error',
            error='worker crashed, recovered at startup',
            finished_at=?
        WHERE status='running' AND started_at < ?
    """, (now, now - timedelta(minutes=30)))
```

3. **Add per-job memory cleanup** (kill ffmpeg on job end):

```python
# app/workers/job_worker.py
try:
    run_job(job)
finally:
    # Always clean up, even on error
    if ffmpeg_proc and ffmpeg_proc.poll() is None:
        ffmpeg_proc.kill()
```

### Lessons Learned
1. **Every subprocess needs a timeout** — ffmpeg, curl, anything
2. **Startup recovery is critical** — must assume process can die at any time
3. **Heartbeats / progress** — if no progress for 5 min, suspect hung
4. **Per-job cleanup** — `finally` block to kill subprocesses

### Action Items
- [x] Add ffmpeg timeout (DONE)
- [x] Add recover_stale_jobs (DONE)
- [x] Add per-job cleanup (DONE)
- [ ] Add heartbeat (progress_pct update every 5s)
- [ ] Add auto-retry for transient errors

---

## How to Write a New Postmortem

After resolving an incident, within 48 hours:

1. **Create new file** in `docs/incidents/YYYY-MM-DD-NN-short-name.md`
2. **Use this template** (or the inline format above)
3. **Focus on systems** — not blame
4. **Be specific** — include timestamps, error messages, commits
5. **Action items** — concrete, assignable, with deadlines
6. **Link to related** — code commits, Slack threads, issues

### Template

```markdown
# INC-YYYY-MM-DD-NN: <Title>

## Summary
<1-2 sentences>

## Impact
- Duration: ?
- Users affected: ?
- Severity: ?

## Timeline
- T+0 (?): ?
- T+5: ?
- T+?: ?
- T+?: Resolved

## Root Cause
<The actual underlying issue>

## Resolution
<What fixed it>

## Lessons Learned
1. ?
2. ?

## Action Items
- [ ] ? (assignee, deadline)
```

---

## Related Documents

- **TROUBLESHOOTING.md** — Current issue cookbook
- **RUNBOOK.md** — Day-to-day ops
- **CHANGELOG.md** — Version history
- **docs/RECIPES/** — How-to guides
