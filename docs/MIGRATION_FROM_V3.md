# 🔄 Migration from tt2026online-v3

> **Audience:** Anyone who knew the old v3 codebase, or wants to understand the rebuild history.
> **Last updated:** 2026-08-05

---

## 📋 Table of Contents

1. [Background](#background)
2. [What was v3?](#what-was-v3)
3. [Why Rebuild?](#why-rebuild)
4. [What was Kept](#what-was-kept)
5. [What was Cut](#what-was-cut)
6. [What was Rebuilt](#what-was-rebuilt)
7. [Migration Timeline](#migration-timeline)
8. [Code Mapping (v3 → new)](#code-mapping-v3--new)
9. [Lessons Learned](#lessons-learned)
10. [What was Lost](#what-was-lost)

---

## Background

AutoSu Studio is the **second major version** of a project that started as `tt2026online-v3`. The "v3" refers to the third iteration of an internal tool at the user's company.

### Version history

| Version | Stack | Status |
|---|---|---|
| **v1** (2024) | Node.js + Express + SQLite | Deprecated |
| **v2** (2025) | Node.js + Next.js + Postgres | Deprecated |
| **v3** (2026) | Node.js + Next.js + MongoDB | **Deprecated 2026-08-04** |
| **Studio** (2026+) | Python + FastAPI + MySQL | **Current** |

The user explicitly chose to **rebuild from scratch** rather than incrementally refactor v3.

---

## What was v3?

### v3 tech stack

- **Backend:** Node.js + Next.js API routes
- **Database:** MongoDB (Mongoose ODM)
- **Frontend:** React (Next.js pages) + TypeScript
- **Auth:** NextAuth.js (server sessions in MongoDB)
- **Storage:** Local filesystem + S3 (uploads)
- **Deploy:** Docker + AWS EC2

### v3 size

- **334 files** (TS/TSX/JS/JSON)
- **~50,000 LoC** (rough estimate)
- **node_modules:** 800+ MB
- **Build time:** 8 minutes for `next build`
- **Deploy time:** 15 minutes (build + push + restart)

### v3 systems

v3 contained 4 major systems, all coupled:

1. **Subtitle** (core)
2. **TTS** (text-to-speech, dubbing)
3. **Class SSO** (central auth hub)
4. **VEO** (AI video generation, experimental)

### v3 architecture

```
┌─────────────────────────────────────┐
│  Next.js (React + API routes)       │
│  - 4 systems coupled                │
│  - Shared components                │
│  - Shared state (Zustand)           │
└─────────┬───────────────────────────┘
          │
          ▼
┌─────────────────────────────────────┐
│  Mongoose (MongoDB ORM)             │
│  - 12 collections                   │
│  - No transactions                  │
│  - Schema-less (loose)              │
└─────────┬───────────────────────────┘
          │
          ▼
┌─────────────────────────────────────┐
│  MongoDB (Atlas, shared cluster)    │
│  - 3-node replica set               │
│  - $200/month                       │
└─────────────────────────────────────┘
```

---

## Why Rebuild?

### Pain points with v3

1. **Build time:** 8 minutes per change = context switch hell
2. **Coupling:** changing TTS broke Subtitle
3. **No tests:** 0% coverage, every deploy was a gamble
4. **MongoDB:** no transactions, no FKs, no constraints
5. **Type safety:** TypeScript helped but easy to bypass
6. **Documentation:** scattered Confluence pages, outdated
7. **Onboarding:** new devs took 2 weeks to find their way around
8. **Velocity:** 1 feature per week (single dev)
9. **Cost:** $200/month for MongoDB alone
10. **Server:** MongoDB shared cluster had noisy neighbors

### Decision

User: *"ลอง rebuild ใหม่หมดเลย FastAPI สะอาดๆ แค่ 2 ระบบ (Membership + Subtitle) ไม่เอา TTS / Class SSO / VEO"*

Translation: *"Try rebuilding from scratch. Clean FastAPI, only 2 systems (Membership + Subtitle), no TTS / Class SSO / VEO."*

See [ADR-001](adr/001-rebuild-from-scratch.md) for the formal decision.

---

## What was Kept

### Features (user-facing)

- ✅ **Subtitle generation** (the core)
- ✅ **Membership** (auth, dashboard)
- ✅ **Subtitle templates** (carried over most, added new)
- ✅ **Real-time progress** (WebSocket)
- ✅ **Guest mode** (auto-anonymous)
- ✅ **Gallery** (showcase public jobs)

### Knowledge (re-applied)

- ✅ **Thai-specialized approach** (Pathumma research)
- ✅ **21 subtitle templates** (refined)
- ✅ **ffmpeg burn workflow**
- ✅ **Cue grouping patterns** (informed `max_words_per_line`)
- ✅ **VRAM management** (lessons from 3050)

### Infrastructure

- ✅ **VPS at <vps-host>** (same host)
- ✅ **MySQL at <mysql-host>** (shared with subcut)
- ✅ **nginx + Let's Encrypt** (proven)
- ✅ **systemd** (proven)
- ✅ **Certbot auto-renew** (proven)

---

## What was Cut

### Features (deliberately removed)

- ❌ **TTS (text-to-speech)** — separate service on user's other VPS
- ❌ **Class SSO** — separate `<registrar-domain>` SSO (may integrate later)
- ❌ **VEO (AI video)** — experimental, never production-ready

### Tech

- ❌ **MongoDB** → MySQL (relational, transactions, FKs)
- ❌ **Node.js** → Python (better for ASR ecosystem)
- ❌ **React/Next.js** → Vanilla JS (no build step)
- ❌ **TypeScript** → Python type hints (Pydantic for runtime)
- ❌ **NextAuth** → Custom JWT (simpler, cross-platform)
- ❌ **Mongoose** → Raw SQL + adapter (5 tables, simple)
- ❌ **Zustand** → Plain JS state
- ❌ **Webpack/Turbopack** → None (no build)

### Infrastructure

- ❌ **MongoDB Atlas** ($200/month) → MySQL on existing host (free)
- ❌ **S3** (uploads) → Local filesystem
- ❌ **Docker** → Bare metal + systemd
- ❌ **AWS EC2** → Single VPS (<vps-host>)

---

## What was Rebuilt

### Stack comparison

| Layer | v3 | Studio (new) | Improvement |
|---|---|---|---|
| **Backend** | Node.js + Next.js | Python + FastAPI | Native ASR support |
| **DB** | MongoDB (Mongoose) | MySQL (raw SQL) | Transactions, FKs |
| **Frontend** | React (Next.js) | Vanilla JS | No build, 0 KB deps |
| **Auth** | NextAuth sessions | JWT + refresh | Stateless, API-friendly |
| **ASR** | Whisper (any) | Pathumma primary | Better Thai, less VRAM |
| **Real-time** | SSE | WebSocket | Bidirectional, faster |
| **Total LoC** | ~50,000 | 8,722 | 83% reduction |
| **Build time** | 8 min | 0 | ∞ faster |
| **Files** | 334 | 40 | 88% reduction |

### New things added (not in v3)

- ✅ **WebSocket** real-time progress (v3 had SSE polling)
- ✅ **Multi-file drag-drop upload** (v3 was 1 file at a time)
- ✅ **Smart preflight** (warn before submit)
- ✅ **Template preview** (5s sample for each template)
- ✅ **Compare before/after** (split-screen)
- ✅ **Personal Access Tokens** (PAT for CLI)
- ✅ **Cue editor** (edit SRT/ASS in browser)
- ✅ **AI spellfix** (M3 cleans ASR output)
- ✅ **AI template suggestions** (M3 picks best template)
- ✅ **Public Gallery** (no auth, showcase)
- ✅ **Thai/English i18n** (bilingual)
- ✅ **Auto-guest mode** (no signup)
- ✅ **21 templates** (refined, with previews)
- ✅ **6 ASR models** (Whisper + Pathumma + Thai variants)
- ✅ **Re-burn** (change template without re-ASR)
- ✅ **Normalize setting** (preprocess video for better ASR)
- ✅ **Per-job memory cleanup** (kill stray ffmpeg)

---

## Migration Timeline

### 2026-08-04 (Day 1) — Sprint 0-1 (Foundation + WebSocket)

- 09:00 — Decision to rebuild
- 10:00 — Created `autosu-studio` repo
- 11:00 — FastAPI skeleton, 5 DB tables
- 13:00 — Auth (JWT + refresh)
- 15:00 — Upload endpoint (chunked)
- 17:00 — Basic subtitle generation (Whisper)
- 19:00 — Frontend Wizard v1
- 21:00 — Sprint 0 done (foundation)
- 23:00 — Sprint 1 done (WebSocket + multi-file)

### 2026-08-04 (Day 2) — Sprint 2-3 (Polish + AI)

- 09:00 — Template previews
- 11:00 — Compare before/after
- 13:00 — Smart preflight
- 15:00 — AI template suggestions (M3)
- 17:00 — Sprint 2 done
- 19:00 — Sprint 3 (Wizard v2, AI picker)
- 21:00 — Sprint 3 done

### 2026-08-05 (Day 3) — Sprint 4 (Pathumma + Docs)

- 09:00 — Pathumma research
- 11:00 — Pathumma integration
- 13:00 — Cue grouping (fix "err=th" bug)
- 15:00 — End-to-end test
- 17:00 — User manual (75 KB)
- 19:00 — Project proposal (84 KB)
- 21:00 — GitHub handoff package
- 23:00 — Documentation (Phase 1 + 2)

### Total: 3 days from decision to production-ready

---

## Code Mapping (v3 → new)

| v3 file/feature | New location | Notes |
|---|---|---|
| `pages/api/jobs/index.ts` | `app/routers/jobs.py` | FastAPI instead of Next.js |
| `pages/api/uploads.ts` | `app/routers/uploads.py` | Chunked upload, 5 MB chunks |
| `lib/db.ts` (Mongoose) | `app/db.py` | MySQL adapter, raw SQL |
| `models/User.ts` | `app/models/user.py` | Pydantic instead of Mongoose |
| `models/Job.ts` | `app/models/job.py` | Same |
| `pages/dashboard.tsx` | `static/index.html` + `app.js` | Vanilla JS, no React |
| `components/Wizard.tsx` | `static/app.js` | `data-wizard-panel` HTML |
| `lib/whisper.ts` | `app/core/autosu_engine.py` | ASR + burn pipeline |
| `lib/ffmpeg.ts` | `app/core/ffmpeg.py` | Subprocess wrapper |
| `pages/api/jobs/[id]/events.ts` (SSE) | `app/routers/ws.py` (WebSocket) | Bidirectional, faster |
| `middleware/auth.ts` (NextAuth) | `app/deps.py` + `auth_service.py` | JWT instead of session |
| `lib/next-auth/client.ts` | `app/services/auth_service.py` | Same logic, Python |
| `pages/gallery.tsx` | `app/routers/gallery.py` + `static/` | No-auth, public |
| `pages/api/templates.ts` | `app/core/autosu_settings.py` | 21 templates in code |
| `lib/ai-picker.ts` | `app/services/autosu_service.py` | M3-powered |

### What doesn't exist anymore

- `pages/api/tts/*` — TTS removed (separate service)
- `pages/api/sso/*` — SSO removed (separate service)
- `pages/api/veo/*` — VEO removed
- `lib/mongoose.ts` — Mongoose removed
- `next.config.js` — No Next.js
- `tsconfig.json` — No TypeScript (Python type hints instead)
- `Dockerfile` — No Docker (bare metal)

---

## Lessons Learned

### From v3

1. **Don't couple unrelated systems** — TTS, SSO, VEO, Subtitle shared too much state
2. **Use a build step only when necessary** — 8-minute builds kill velocity
3. **Test early** — 0% coverage is a debt that compounds
4. **Document as you go** — "I'll document later" = never
5. **Mongoose is not a database** — schema validation in app code, no FKs
6. **Serverless for everything is wrong** — WebSocket on Lambda = pain

### Applied to Studio

1. **Strict 5-layer architecture** — see [ARCHITECTURE.md](ARCHITECTURE.md)
2. **No build step** — vanilla JS
3. **Documentation-first** — this docs set
4. **Pydantic for validation** — runtime + type hints
5. **MySQL with FKs** — relational integrity
6. **Bare metal + systemd** — full control

### What we'd do differently next time

1. **Start with CI** — automated tests from day 1
2. **Add metrics earlier** — Prometheus from day 1
3. **PITR for MySQL** — not just daily dumps
4. **Connection pooling** — current code doesn't pool
5. **Migrations framework** (Alembic) — currently manual

---

## What was Lost

### Features we may want to add back

| Feature | Status | Path to add |
|---|---|---|
| **TTS** | Cut | Separate service, integrate via API |
| **Class SSO** | Cut (separate) | Use `<registrar-domain>` SSO, add OAuth client |
| **VEO** | Cut | Future research, maybe never |
| **S3 storage** | Cut (local FS) | If disk fills up, add S3 bucket |
| **MongoDB** | Cut (MySQL) | Sticking with MySQL |
| **Server sessions** | Cut (JWT) | If we need instant revoke, add back |

### Knowledge lost

- v3's TTS implementation (10+ models, voice cloning)
- v3's VEO experiments (prompt engineering, model selection)
- v3's MongoDB schema (had specific indexes for analytics)

All recoverable from git history if needed (repo still exists, archived).

---

## Side-by-Side Comparison

### Old v3

```typescript
// pages/api/jobs/index.ts
import { NextApiRequest, NextApiResponse } from 'next';
import dbConnect from '../../../lib/dbConnect';
import Job from '../../../models/Job';

export default async function handler(req: NextApiRequest, res: NextApiResponse) {
  await dbConnect();
  
  if (req.method === 'GET') {
    const jobs = await Job.find({ userId: req.userId }).sort({ createdAt: -1 }).limit(50);
    return res.json({ jobs });
  }
  
  if (req.method === 'POST') {
    const job = new Job({
      ...req.body,
      userId: req.userId,
      status: 'pending',
    });
    await job.save();
    return res.json({ job });
  }
  
  return res.status(405).json({ error: 'Method not allowed' });
}
```

### New Studio

```python
# app/routers/jobs.py
from fastapi import APIRouter, Depends
from app.deps import get_current_user
from app.services import job_service
from app.models.job import JobOut

router = APIRouter(prefix="/api/jobs", tags=["jobs"])

@router.get("", response_model=list[JobOut])
async def list_jobs(user: dict = Depends(get_current_user)):
    return job_service.list_user_jobs(user_id=int(user["id"]))

@router.post("", response_model=JobOut, status_code=201)
async def create_job(payload: JobCreate, user: dict = Depends(get_current_user)):
    return job_service.create_autosu_job(user_id=int(user["id"]), payload=payload)
```

**Old: 17 lines, TS, async/await, Mongoose**
**New: 14 lines, Python, type-driven, raw SQL**

Less code, more type safety, no build step.

---

## Related Documents

- **ADR-001** — Rebuild from scratch
- **ADR-002** — FastAPI
- **ADR-003** — MySQL
- **ADR-005** — Vanilla JS
- **ADR-008** — Cut TTS, SSO, VEO
- **ARCHITECTURE.md** — New system architecture
- **CHANGELOG.md** — Version history
