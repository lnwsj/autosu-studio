# 👋 Developer Onboarding Guide

> **Audience:** New developers joining the AutoSu Studio team.
> **Goal:** Get productive in 1 week.
> **Last updated:** 2026-08-05
> **Production boundary:** AiSub uses `aisub.cutdee.com`, `/opt/aisub-studio`, and
> `aisub-studio.service`. The legacy `/opt/autosu-studio` / `autosu-studio.service` /
> `freesub.cutdee.com` deployment is read-only and must not be changed by AiSub work.

---

## 📋 Table of Contents

1. [Welcome](#welcome)
2. [Day 1: Setup](#day-1-setup)
3. [Day 2: Codebase Tour](#day-2-codebase-tour)
4. [Day 3: First Bug Fix](#day-3-first-bug-fix)
5. [Day 4: First Feature](#day-4-first-feature)
6. [Day 5: Deploy](#day-5-deploy)
7. [Week 2: Deep Dive](#week-2-deep-dive)
8. [Resources](#resources)
9. [Common Questions](#common-questions)
10. [Who to Ask](#who-to-ask)

---

## Welcome

Welcome to AutoSu Studio! This guide will get you from zero to productive in 1 week.

### What is AutoSu Studio?

A web app that does **automatic subtitle generation + burning** for videos, with **Thai-specialized support**. See [README.md](../README.md) for the full pitch.

### Who you are

- **You:** A new developer on the team
- **Us:** The maintainers (1-2 people)
- **Goal:** You can ship features independently by end of week 1

### What we expect

- **Self-directed:** Read the docs, try things, ask if stuck
- **Code-quality minded:** Follow the style, write tests (we'll add)
- **Communicative:** Slack/message when blocked, daily updates
- **Patient:** 3 days of reading before you can ship

---

## Day 1: Setup

### Goal: Get the app running locally

**Time:** 2-3 hours

#### Morning (1 hour): Read

Read these docs **in order**:

1. [README.md](../README.md) (15 min) — overview
2. [ARCHITECTURE.md](../ARCHITECTURE.md) (30 min) — how it fits together
3. [CHANGELOG.md](../CHANGELOG.md) (10 min) — what changed recently
4. [GLOSSARY.md](../GLOSSARY.md) (skim, 15 min) — terms you'll see

#### Afternoon (2 hours): Setup

```bash
# 1. Clone
git clone git@github.com:lnwsj/autosu-studio.git
cd autosu-studio

# 2. Create venv
python3.12 -m venv .venv
source .venv/bin/activate

# 3. Install deps
pip install -r requirements.txt

# 4. Set up env
cp .env.example .env
# Edit with local values:
#   DB_BACKEND=sqlite (for dev)
#   MINIMAX_API_KEY=<get from team>
#   APP_AUTH_SECRET=<generate: openssl rand -hex 32>

# 5. Create dirs
mkdir -p data/uploads data/outputs data/cache data/triton_cache
mkdir -p models

# 6. Run
python main.py
```

Verify it works:

```bash
# In another terminal
curl http://localhost:55501/healthz
# Should return: {"status": "ok", "version": "1.4.2"}

# Open in browser
open http://localhost:55501
```

#### End of Day 1: ✅ Checklist

- [ ] App starts locally
- [ ] Can open in browser
- [ ] Guest mode works
- [ ] Can submit a test job
- [ ] Job completes successfully
- [ ] Read all 4 docs above

---

## Day 2: Codebase Tour

### Goal: Understand the codebase

**Time:** 6-8 hours

#### Morning (3 hours): Read the code

Open these files **in this order** (skim, don't memorize):

1. `app/main.py` (181 LoC) — entry point, lifespan
2. `app/config.py` (137 LoC) — env vars
3. `app/db.py` (537 LoC) — DB adapter
4. `app/deps.py` — auth dependency
5. `app/routers/jobs.py` — biggest router
6. `app/services/job_service.py` — job CRUD
7. `app/workers/job_worker.py` (415 LoC) — background thread
8. `app/core/autosu_engine.py` (2,090 LoC) — main pipeline
9. `app/realtime.py` — WebSocket pub-sub
10. `static/index.html` + `static/app.js` — frontend

For each, take 15-20 min. Total: ~3 hours.

#### Afternoon (3 hours): Trace a request

Pick a request and trace it through the code:

1. **POST /api/jobs** (create a job)
2. **GET /api/jobs/{id}/events** (get events)
3. **WS /ws/jobs/{id}** (real-time progress)
4. **Worker run_job()** (the actual work)

For each:
- Find the route
- Find the service
- Find the DB call
- For WebSocket: trace the publish
- For worker: trace the ASR + burn

Take notes — what surprised you, what's complex, what's clear.

#### Evening (1 hour): Update memory

Add notes to your personal notes file:

```markdown
## My understanding after Day 2

- AutoSu Studio is a FastAPI app with in-process worker
- 5 DB tables, 12 routers, 45 endpoints
- Engine does ASR (Pathumma) + burn (ffmpeg)
- WebSocket is in-process pub-sub (no Redis)

## Confused about

- (list of things to ask tomorrow)
```

#### End of Day 2: ✅ Checklist

- [ ] Read all 10 key files
- [ ] Traced 4 request flows
- [ ] Can answer "where is X handled?" for any feature
- [ ] Knows the worker thread does the heavy lifting

---

## Day 3: First Bug Fix

### Goal: Find and fix a real bug

**Time:** 6-8 hours

#### Morning (2 hours): Find a bug

Look at:
- [GitHub Issues](https://github.com/lnwsj/autosu-studio/issues) — assigned to "good first issue"
- [TROUBLESHOOTING.md](../TROUBLESHOOTING.md) — common issues
- Run the app and find something annoying

If nothing fits, pick:
- A typo in error messages
- A missing i18n string
- A `print()` that should be `log.info()`
- An unhandled edge case in a router

#### Afternoon (4 hours): Fix and PR

```bash
# 1. Create branch
git checkout -b fix/<descriptive-name>

# 2. Make changes
# ... edit code ...

# 3. Test locally
python main.py
# Verify the bug is fixed
# Verify no new bugs introduced

# 4. Commit
git add .
git commit -m "fix: <description>"

# 5. Push and PR
git push origin fix/<descriptive-name>
# Open PR on GitHub
```

#### Evening (1 hour): Review

Ask the team to review. Be patient — first PRs may take longer to review.

#### End of Day 3: ✅ Checklist

- [ ] Identified a bug
- [ ] Wrote a fix
- [ ] Opened a PR
- [ ] Addressed review comments
- [ ] PR merged 🎉

---

## Day 4: First Feature

### Goal: Ship a small feature

**Time:** 6-8 hours

#### Choose a feature

Good first features (low complexity, high value):

1. **Add an ASR model** — see [RECIPES/add-model.md](RECIPES/add-model.md) (1-2 hours)
2. **Add a template** — see [RECIPES/add-template.md](RECIPES/add-template.md) (2-3 hours)
3. **Add a new i18n string** (1 hour, just edit `i18n.js`)
4. **Add a new endpoint** — see [RECIPES/add-router.md](RECIPES/add-router.md) (3-4 hours)

I'd start with #3 (simplest) then work up.

#### Pattern for any feature

```bash
# 1. Plan (1 hour)
# - What does the user want?
# - What's the API/UI?
# - What's the data model?
# - Any edge cases?

# 2. Code (3-5 hours)
# - Read related code first
# - Make small changes, test each
# - Follow the existing style

# 3. Test (1-2 hours)
# - Manual test all paths
# - Check edge cases
# - Verify no regressions

# 4. Document (1 hour)
# - Update CHANGELOG.md
# - Update relevant doc (RECIPES/, ARCHITECTURE.md, etc.)
# - Inline comments for non-obvious code

# 5. PR (1 hour)
# - Write good description
# - Reference any issues
# - Request review
```

#### End of Day 4: ✅ Checklist

- [ ] Shipped a small feature
- [ ] PR opened, reviewed, merged
- [ ] Updated CHANGELOG
- [ ] Updated relevant doc

---

## Day 5: Deploy

### Goal: Deploy a change to production

**Time:** 4-6 hours

#### Read first

- [RUNBOOK.md](../RUNBOOK.md) — service management
- [DEPLOYMENT_TOPOLOGY.md](DEPLOYMENT_TOPOLOGY.md) — network diagram
- [BACKUP_RESTORE.md](BACKUP_RESTORE.md) — DR (in case of disaster)

#### Deploy a small change

AiSub does not deploy with `git pull` into a mutable production tree. Follow
[RUNBOOK.md](../RUNBOOK.md) end to end: build a sanitized archive plus checksum/manifest,
back up the exact AiSub targets, extract a new immutable release, verify permissions and
imports, switch `/opt/aisub-studio/current` atomically, then restart only
`aisub-studio.service`.

Read-only verification after the authorized deployment:

```bash
sudo systemctl is-active aisub-studio.service
sudo ss -H -ltnp '( sport = :55502 )'
curl -fsS https://aisub.cutdee.com/healthz
curl -fsS https://aisub.cutdee.com/readyz
sudo journalctl -u aisub-studio.service --since '10 minutes ago' --no-pager
```

#### If something breaks

```bash
# Rollback uses the verified previous-release path captured in the AiSub backup.
# Follow RUNBOOK.md; do not guess a release path and do not touch the legacy service.
sudo cat /var/backups/aisub-studio/<timestamp>/previous_release.txt
```

#### End of Day 5: ✅ Checklist

- [ ] Deployed a change to prod
- [ ] Verified it's working
- [ ] Knows how to rollback
- [ ] Has the SSH password (or key) in their password manager

---

## Week 2: Deep Dive

### Goals

- [ ] Read all docs (ARCHITECTURE, DATABASE, RUNBOOK, TROUBLESHOOTING, etc.)
- [ ] Read all RECIPES
- [ ] Read all ADRs (`docs/adr/`)
- [ ] Read 2-3 past incidents in [INCIDENTS.md](INCIDENTS.md)
- [ ] Understand the engine deeply (`app/core/autosu_engine.py`)
- [ ] Understand the DB schema deeply ([DATABASE.md](../DATABASE.md))
- [ ] Make 2-3 more PRs (features, bug fixes, docs)
- [ ] Run a DR drill (backup → restore → verify)

### Suggested reading order

1. [ARCHITECTURE.md](../ARCHITECTURE.md) — full read, take notes
2. [DATABASE.md](../DATABASE.md) — schema, ER diagram, common queries
3. [PERFORMANCE.md](PERFORMANCE.md) — VRAM, benchmarks
4. [docs/adr/](adr/) — all ADRs (skim, read deeply the ones that interest you)
5. [INCIDENTS.md](INCIDENTS.md) — learn from past mistakes
6. [BACKUP_RESTORE.md](BACKUP_RESTORE.md) — DR procedures
7. [DEPLOYMENT_TOPOLOGY.md](DEPLOYMENT_TOPOLOGY.md) — network diagram
8. [RECIPES/](RECIPES/) — read all 4

### Suggested tasks

- [ ] **Performance audit:** Run a benchmark, identify a bottleneck, propose a fix
- [ ] **Doc improvement:** Pick a doc that's unclear, rewrite it
- [ ] **Add a missing piece:** Look at Sprint 5 candidates, propose one
- [ ] **Code review:** Review 2-3 open PRs (helps you learn)

---

## Resources

### Internal docs (in this repo)

- [README.md](../README.md) — start here
- [ARCHITECTURE.md](../ARCHITECTURE.md) — system overview
- [DATABASE.md](../DATABASE.md) — DB schema
- [RUNBOOK.md](../RUNBOOK.md) — ops
- [TROUBLESHOOTING.md](../TROUBLESHOOTING.md) — issues
- [CHANGELOG.md](../CHANGELOG.md) — versions
- [GLOSSARY.md](../GLOSSARY.md) — terms
- [CONTRIBUTING.md](../CONTRIBUTING.md) — how to contribute
- [SECURITY.md](../SECURITY.md) — secrets
- [PLAN.md](../PLAN.md) — roadmap
- [docs/adr/](adr/) — architecture decisions
- [docs/INCIDENTS.md](INCIDENTS.md) — postmortems
- [docs/PERFORMANCE.md](PERFORMANCE.md) — benchmarks
- [docs/BACKUP_RESTORE.md](BACKUP_RESTORE.md) — DR
- [docs/DEPLOYMENT_TOPOLOGY.md](DEPLOYMENT_TOPOLOGY.md) — network
- [docs/MIGRATION_FROM_V3.md](MIGRATION_FROM_V3.md) — history
- [docs/RECIPES/](RECIPES/) — how-to guides
- [deploy/manual/](../deploy/manual/index.html) — user manual
- [deploy/proposal/](../deploy/proposal/index.html) — project proposal

### External

- [FastAPI docs](https://fastapi.tiangolo.com/) — web framework
- [PyTorch docs](https://pytorch.org/docs/stable/index.html) — for ASR
- [transformers docs](https://huggingface.co/docs/transformers/index) — HF library
- [ffmpeg docs](https://ffmpeg.org/documentation.html) — burn pipeline
- [pythainlp docs](https://pythainlp.github.io/) — Thai NLP
- [Let's Encrypt](https://letsencrypt.org/docs/) — SSL

### Internal (user memory)

- [web-gotchas-registry] (skill) — common web gotchas
- [AutoSu dev instance patterns] (memory) — past dev session learnings

### Channels

- GitHub Issues: bug reports, feature requests
- GitHub Discussions: questions, ideas
- Direct message: ask the team lead

---

## Common Questions

### "How do I get the .env?"

Ask the team lead for the dev `.env` (DB credentials, M3 API key, JWT secret). It's gitignored.

### "Why isn't the dev DB on the prod MySQL?"

The dev `.env` uses SQLite (file-based, no setup). To use MySQL, change `DB_BACKEND=mysql` and use the dev DB (separate from prod).

### "What if I break the prod?"

Don't worry — we have backups (see [BACKUP_RESTORE.md](BACKUP_RESTORE.md)). Worst case: 30 min to restore from last backup. Always test in dev first.

### "Where do I ask questions?"

- Quick question: Slack/DM the team
- Bug or feature: GitHub Issue
- Architecture decision: GitHub Discussion, then write an ADR
- Stuck for > 1 hour: ask for help

### "What's the most important thing to learn first?"

The 5-layer architecture (HTTP → Services → Core → Data → External). Once you understand this, the rest makes sense. See [ARCHITECTURE.md](../ARCHITECTURE.md#layer-architecture).

### "Can I deploy on day 1?"

No — wait until you have:
1. Setup working (Day 1)
2. Read the codebase (Day 2)
3. Made a small fix (Day 3)
4. Made a small feature (Day 4)

Then deploy (Day 5). Don't skip steps.

---

## Who to Ask

| Question type | Who |
|---|---|
| Code question | Team lead |
| Architecture decision | Team lead (or open Discussion) |
| Production issue | Team lead (or on-call) |
| Bug in your PR | PR reviewer |
| Idea / feature | GitHub Discussion |
| HR / admin | Project owner |

### Team structure

Currently: 1-2 people (1 main dev + 1 reviewer). Lean and flat. No bureaucracy.

### Communication norms

- **Async first:** GitHub Issues, Discussions, PR comments
- **Replies:** within 24h (best effort)
- **Urgent:** Slack/DM (only for prod-down)
- **Status updates:** weekly (Friday)

---

## After 1 Month

By end of month 1, you should:

- [ ] Have 5+ merged PRs
- [ ] Have read all docs
- [ ] Have deployed 2-3 changes
- [ ] Be comfortable with the engine (`autosu_engine.py`)
- [ ] Be able to onboard the next dev (using this guide!)
- [ ] Have a Sprint 5 feature to propose

---

## Related Documents

- [README.md](../README.md) — project overview
- [ARCHITECTURE.md](../ARCHITECTURE.md) — start here on Day 2
- [CONTRIBUTING.md](../CONTRIBUTING.md) — code style
- [RUNBOOK.md](../RUNBOOK.md) — when you go to prod
- [CHANGELOG.md](../CHANGELOG.md) — what's new

---

Welcome aboard! 🚀
