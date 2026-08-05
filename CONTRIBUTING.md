# 🤝 Contributing to AutoSu Studio

> **Audience:** Developers contributing to the codebase.
> **Last updated:** 2026-08-05

---

## 📋 Table of Contents

1. [Code of Conduct](#code-of-conduct)
2. [Getting Started](#getting-started)
3. [Development Workflow](#development-workflow)
4. [Code Style](#code-style)
5. [Testing](#testing)
6. [Commit Messages](#commit-messages)
7. [Pull Request Process](#pull-request-process)
8. [Review Checklist](#review-checklist)
9. [Documentation](#documentation)
10. [Release Process](#release-process)
11. [Architecture Rules](#architecture-rules)
12. [Performance Guidelines](#performance-guidelines)
13. [Security](#security)

---

## Code of Conduct

Be respectful. Be direct. Help each other ship good work.

- **Direct** — Say what you think, but respectfully
- **Honest** — Admit mistakes, learn from them
- **Helpful** — Review PRs constructively
- **Inclusive** — Welcome contributors of all backgrounds

If you see something wrong, say so. If you disagree with a decision, propose an alternative.

---

## Getting Started

### Prerequisites

- **Python 3.12+** (3.11+ may work but 3.12 tested)
- **Git**
- **CUDA 12+** (for GPU)
- **ffmpeg 4.4+** (`apt install ffmpeg`)
- **MySQL 8+** OR SQLite (dev)
- **Node.js** — NOT required (vanilla JS, no build)

### Setup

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
# Edit .env with local values (DB_HOST=localhost, MINIMAX_API_KEY=<your-key>)

# 5. Create dirs
mkdir -p data/uploads data/outputs data/cache data/triton_cache
mkdir -p models

# 6. Run
python main.py
# Should start on http://localhost:55501
```

### Verify

```bash
# Health check
curl http://localhost:55501/healthz

# Should return: {"status": "ok", "version": "1.4.2"}
```

---

## Development Workflow

### Branching

- `main` — production, always deployable
- `feature/<name>` — new feature (e.g., `feature/sprint5-pwa`)
- `fix/<name>` — bug fix (e.g., `fix/pathumma-cue-grouping`)
- `docs/<name>` — documentation only
- `chore/<name>` — maintenance (deps, CI, etc.)

### Workflow

```bash
# 1. Update main
git checkout main
git pull origin main

# 2. Create branch
git checkout -b feature/my-new-thing

# 3. Make changes
# ... edit code ...

# 4. Test locally
python main.py  # verify it starts
# Try a real job
# Check DB after: SELECT * FROM jobs

# 5. Commit
git add .
git commit -m "feat: add my new thing"

# 6. Push and PR
git push origin feature/my-new-thing
# Open PR on GitHub
```

---

## Code Style

### Python

We follow **PEP 8** with these specifics:

| Rule | Value | Example |
|---|---|---|
| Indent | 4 spaces | `def foo():\n    pass` |
| Line length | 100 chars | (PEP 8 says 79, we allow 100) |
| Quotes | Double | `name = "AutoSu"` |
| Type hints | Required on public functions | `def foo(x: int) -> str:` |
| Docstrings | Google style | See below |
| Imports | Sorted (isort) | stdlib, third-party, local |
| Naming | snake_case (vars/funcs), PascalCase (classes) | `job_id`, `JobOut` |

### Example function

```python
def claim_pending_job(conn: sqlite3.Connection) -> Optional[str]:
    """Claim the oldest pending job atomically.

    Uses UPDATE...WHERE status=pending pattern to avoid race conditions.
    Multiple workers can call this simultaneously; only one will succeed.

    Args:
        conn: Active database connection.

    Returns:
        Job ID (str) if claimed, None if no pending jobs.

    Raises:
        DatabaseError: If the UPDATE fails for non-race reasons.
    """
    cursor = conn.execute(
        "UPDATE jobs SET status = 'running', started_at = ? "
        "WHERE id = (SELECT id FROM jobs WHERE status = 'pending' "
        "ORDER BY created_at ASC LIMIT 1) AND status = 'pending'",
        (datetime.now().isoformat(),)
    )
    if cursor.rowcount == 0:
        return None
    # Get the claimed ID
    row = conn.execute(
        "SELECT id FROM jobs WHERE status = 'running' "
        "AND started_at = ? ORDER BY started_at DESC LIMIT 1",
        (datetime.now().isoformat(),)
    ).fetchone()
    return row[0] if row else None
```

### JavaScript (Frontend)

Vanilla JS, no build step. Style:

| Rule | Value |
|---|---|
| Indent | 4 spaces |
| Line length | 100 chars |
| Quotes | Single (HTML uses double) |
| Vars | `const` > `let`, never `var` |
| Functions | Arrow for callbacks, named for top-level |
| Modules | IIFE / `<script>` tags, no import/export |

### CSS

| Rule | Value |
|---|---|
| Indent | 4 spaces |
| Variables | Defined in `:root` (see `static/app.css`) |
| Naming | kebab-case (`.job-card`, `.progress-bar`) |
| Units | `rem` for fonts, `px` for borders, `%` for layout |

---

## Testing

### Current state

**No formal test suite yet.** Manual testing is the norm.

### Manual testing checklist

Before any PR:

- [ ] App starts: `python main.py` → no traceback
- [ ] Health check: `curl /healthz` → 200
- [ ] Guest mode: open in browser, get auto-guest user
- [ ] Upload: drag a small MP4, get a job_id
- [ ] Job runs: status goes pending → running → done in < 2 min
- [ ] Output: download MP4, has Thai subtitles
- [ ] Re-burn: change template, output reflects change
- [ ] WebSocket: progress bar updates real-time
- [ ] Dashboard: stats are correct
- [ ] Logout/login: works
- [ ] Refresh: no infinite loop

### Future: pytest

When we add tests (Sprint 5+):

```
tests/
├── unit/
│   ├── test_db.py
│   ├── test_auth_service.py
│   └── test_autosu_engine.py
├── integration/
│   ├── test_api.py
│   └── test_worker.py
└── fixtures/
    ├── test_video.mp4
    └── test_settings.json
```

Run: `pytest tests/ -v`

---

## Commit Messages

We follow **Conventional Commits**:

```
<type>(<scope>): <subject>

<body>

<footer>
```

### Types

| Type | Description | Example |
|---|---|---|
| `feat` | New feature | `feat: add Pathumma Thai ASR` |
| `fix` | Bug fix | `fix: cue grouping makes subtitles readable` |
| `docs` | Documentation only | `docs: add ARCHITECTURE.md` |
| `style` | Code style (no logic change) | `style: reformat db.py with black` |
| `refactor` | Code refactor (no feature/fix) | `refactor: extract ffmpeg wrapper` |
| `perf` | Performance improvement | `perf: cache HF tokenizer` |
| `test` | Tests | `test: add auth service tests` |
| `chore` | Maintenance | `chore: bump transformers to 4.50` |
| `ci` | CI/CD | `ci: add GitHub Actions` |

### Scope (optional)

Module affected: `engine`, `db`, `auth`, `worker`, `frontend`, `nginx`, etc.

### Subject rules

- **Imperative mood**: "add", not "added" or "adds"
- **No period at end**
- **< 72 chars**
- **Lowercase** (except proper nouns)

### Examples

```
feat(engine): add Pathumma Thai ASR with HF transformers

Integrates nectec/Pathumma-asr-large-v3 as primary model for Thai
content. Uses HF transformers (not openai-whisper) for safetensors
support. Adds ASR_THAI_MODELS whitelist and faster-whisper auto-detect.

Closes #42
```

```
fix(engine): Pathumma cue grouping produces readable subtitles

Previously each 1-3 char token was its own cue at 0.25s, making
subtitles unreadable. Now groups by max_words_per_line (default 4),
distributing timing evenly across segment.

Fixes #58
```

---

## Pull Request Process

### Before opening

- [ ] Code follows style (PEP 8 + this guide)
- [ ] Manual test checklist passed
- [ ] CHANGELOG.md updated (if user-facing)
- [ ] No secrets committed (check `git diff`)
- [ ] Branch is up to date with main: `git rebase main`

### Opening

```bash
# Push branch
git push origin feature/my-thing

# Open PR on GitHub
# Title: feat: my new thing
# Description: use the PR template below
```

### PR template

```markdown
## What
[1-2 sentence summary]

## Why
[Link to issue, or explain the motivation]

## How
[Key implementation notes, especially anything tricky]

## Testing
[How you tested it — manual steps, screenshots, etc.]

## Checklist
- [ ] Code follows style
- [ ] Manual test passed
- [ ] CHANGELOG.md updated
- [ ] No secrets committed
- [ ] No breaking changes (or documented)
```

### Review

- **Reviewer:** Owner (or designated maintainer)
- **SLA:** 24h response time (best effort)
- **Approvals:** 1 (for now)

### Merge

- **Squash and merge** for feature branches (1 commit on main)
- **Merge commit** for long-running branches
- Delete branch after merge

---

## Review Checklist

When reviewing a PR, check:

### Functionality
- [ ] Does it work as described?
- [ ] Edge cases handled (empty input, large file, network fail)?
- [ ] Error messages helpful?

### Code quality
- [ ] Follows style (PEP 8, this guide)
- [ ] Type hints on public functions
- [ ] Docstrings on public functions
- [ ] No dead code, commented-out blocks
- [ ] No magic numbers (use constants)

### Performance
- [ ] No N+1 queries
- [ ] Large data not loaded entirely into memory
- [ ] VRAM bounded (model cache, idle unload)
- [ ] No new ffmpeg calls without timeout

### Security
- [ ] No secrets in code
- [ ] No SQL injection (use placeholders)
- [ ] No path traversal (`..` in user input)
- [ ] No new public endpoints without auth check

### Architecture
- [ ] Follows 5-layer architecture (no skipping)
- [ ] No circular imports
- [ ] No business logic in routers
- [ ] Service layer owns transactions

### Documentation
- [ ] CHANGELOG.md updated
- [ ] Docstrings on new public functions
- [ ] README/ARCHITECTURE updated if architecture changes
- [ ] Inline comments for non-obvious code

---

## Documentation

### What to update

| Change type | Update |
|---|---|
| New feature | CHANGELOG.md, possibly ARCHITECTURE.md |
| Bug fix | CHANGELOG.md |
| New endpoint | ARCHITECTURE.md, possibly DATABASE.md |
| New env var | README.md, RUNBOOK.md |
| New ASR model | docs/RECIPES/add-model.md, GLOSSARY.md |
| New template | docs/RECIPES/add-template.md |
| New error type | TROUBLESHOOTING.md |
| New metric | RUNBOOK.md |

### When to write a doc

- **Always**: README (if user-facing), CHANGELOG, inline docstrings
- **Usually**: ARCHITECTURE (if structural change), RUNBOOK (if ops change)
- **Sometimes**: TROUBLESHOOTING (if bug is non-obvious), RECIPES (if reusable pattern)

### Style

- **Markdown** (no HTML)
- **Headings:** ATX-style (`#`, `##`)
- **Code blocks:** Always specify language (`python`, `bash`, `sql`)
- **Links:** Relative to repo (`../path.md`) for docs, full URL for external
- **Emojis:** Used in section headers (consistent with existing)

---

## Release Process

### Versioning

We follow [Semantic Versioning](https://semver.org/):

- **MAJOR** (1.x → 2.x): Breaking changes
- **MINOR** (1.4 → 1.5): New features
- **PATCH** (1.4.2 → 1.4.3): Bug fixes

### Steps

```bash
# 1. Update version
# In app/main.py:
__version__ = "1.5.0"

# 2. Update CHANGELOG
# Move "Unreleased" to versioned section with date

# 3. Commit
git add .
git commit -m "chore(release): v1.5.0"

# 4. Tag
git tag v1.5.0
git push origin main --tags

# 5. Deploy (see RUNBOOK.md)
rsync ... # push to server
sudo systemctl restart autosu-studio.service
```

### Rollback

```bash
# If bad release:
git revert <bad-commit>  # creates new commit that undoes
# Or:
git checkout v1.4.2
# Re-deploy
```

---

## Architecture Rules

**Strict 5-layer architecture.** No layer-skipping.

| From | Can call | Cannot call |
|---|---|---|
| HTTP (routers) | Services, models | Core directly (go through service) |
| Services | Core, db, models | Routers (no upward call) |
| Core | Other core modules | Services, db, routers |
| Data (db, worker) | External, core | Routers, services |
| External | — | Anything (terminal) |

### Why

- **Testability** — Core has no I/O, easy to unit test
- **Reusability** — Same service called from multiple routers
- **Reasoning** — When something breaks, you know which layer

### Exceptions

None. If you think you need one, ask first.

---

## Performance Guidelines

### General

- **DB queries**: Use indexes for WHERE, ORDER BY columns
- **Loops**: Avoid N+1 — fetch all at once
- **Memory**: Stream large files, don't load entirely
- **Network**: Use connection pooling for external APIs
- **VRAM**: Cache models, unload after idle

### ASR / Engine

- **Model cache**: `APP_WHISPER_CACHE_MAX_MODELS=2` (don't load 5 models)
- **Idle unload**: `APP_WHISPER_UNLOAD_AFTER_RUN=1`
- **ffmpeg slot guard**: `APP_FFMPEG_GLOBAL_MAX=1` (one at a time)
- **WebSocket**: Publish via `publish_threadsafe()` (don't block event loop)

### Frontend

- **No build step** — vanilla JS, keep it that way
- **Lazy load** images: `loading="lazy"` (but disable for tests — see web-gotchas-registry)
- **Service Worker**: Bump `CACHE_VERSION` on every deploy
- **i18n**: Add new strings to BOTH `i18n.th` AND `i18n.en` (no English-only fallbacks)

### Database

- **One transaction** for multi-step writes
- **Placeholder translation** is automatic in `app/db.py`
- **No SELECT * in hot paths** — only fetch columns you need
- **No LIKE '%xxx%'** on large tables — full table scan

---

## Security

### Never commit

```bash
# Before commit, always check:
git diff --cached | grep -E "(password|secret|key|token).*=.*['\"]"
# If anything matches, REMOVE it
```

### What's safe

- `.env.example` (placeholder values only)
- `env.prod.example` (placeholder values only)
- Code that reads from `os.environ["..."]`
- Comments mentioning "see .env"

### What's NOT safe

- Real passwords
- Real API keys
- Real DB credentials
- SSH private keys
- Any `.env` file

See [SECURITY.md](SECURITY.md) for full policy.

---

## Related Documents

- **README.md** — Quick start
- **ARCHITECTURE.md** — System overview
- **DATABASE.md** — Schema, queries
- **RUNBOOK.md** — Operations
- **TROUBLESHOOTING.md** — Issue cookbook
- **CHANGELOG.md** — Version history
- **GLOSSARY.md** — Terms
- **SECURITY.md** — Secrets handling
- **docs/RECIPES/** — How-to guides
