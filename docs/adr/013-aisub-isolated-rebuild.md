# ADR-013: AiSub isolated rebuild (v2.0.0)

> **Status**: Accepted, 2026-08-06
> **Deciders**: sj88
> **Date**: 2026-08-06
> **Supersedes**: None (additive to ADR-001 rebuild-from-scratch)

## Context

The v1.x autosu deployment (`freesub.cutdee.com`, port 55501, MySQL at
`62.84.178.0`, path `/opt/autosu-studio/`) had grown to a point where
business-critical features were accumulating faster than the security
posture could be hardened. Three forces converged:

1. **Brand pivot** — the project needed a clean name and identity separate
   from the inherited "autosu" tooling brand.
2. **Operational risk** — single MySQL host (`62.84.178.0`), permissive
   nginx config, and 4-month-old JWT secret all needed remediation before
   the project could be called production-grade.
3. **Acceptance gate gap** — the existing process was "code passes tests
   + deploy". We needed a paired-evidence gate (Browser UI + API + real
   media + remote SHA verification) before any deploy could be called
   "accepted."

A full rebuild of the same codebase would have been expensive. A side-by-side
deployment on the same VPS was both cheaper and safer (rollback =
"don't switch the symlink"). This ADR captures the decision to deploy a
hardened, isolated instance (`aisub.cutdee.com`, port 55502) on the
same hardware.

## Decision

We will deploy **AiSub Studio v2.0.0** as a **physically isolated**
service on the same VPS:

- **Path**: `/opt/aisub-studio/` (separate from `/opt/autosu-studio/`)
- **Port**: 55502 (loopback only, behind nginx on 80/443)
- **Database**: SQLite WAL at `/var/lib/aisub-studio/autosu.db` (no shared
  MySQL host)
- **Cache**: `/var/cache/aisub-studio/` (separate from `/var/cache/`)
- **Service**: `aisub-studio.service` (separate from
  `autosu-studio.service`)
- **TLS**: separate Let's Encrypt cert under `aisub.cutdee.com` (SAN)
- **Shared dependency**: the legacy venv at `/opt/autosu-studio/.venv`
  is mounted **read-only** for the duration of the migration to avoid
  duplicating the 6.6 GiB of CUDA/PyTorch dependencies.

The deployment is **fail-closed** by default. The `Settings.validate_runtime_security`
in `app/config.py:198-231` refuses to start with:

- `APP_ENV in {production, prod}` AND any of:
  - Weak / default `AUTH_SECRET` (< 48 chars or known)
  - `CORS_ORIGINS=*` (wildcard)
  - `TRUSTED_HOSTS=*` (wildcard)
  - `GUEST_ENABLED | GALLERY_ENABLED | WEBHOOKS_ENABLED | REALTIME_ENABLED = True`
  - `SUBTITLE_MODEL_ALLOWLIST=*` (production must explicitly whitelist
    installed models)

This is enforced at module import time (the validator runs in
`Settings.__init__` because we instantiate the singleton at import).

## Consequences

### Positive

- ✅ **Rollback is trivial** — flip the symlink back to the previous
  release. The old `autosu-studio.service` stays untouched.
- ✅ **Production hardening is gradual** — features can be enabled one at
  a time by relaxing the fail-closed validator, with the deploy harness
  verifying each step.
- ✅ **Acceptance is verifiable** — paired-evidence harness produces a
  sealed bundle that can be audited independently (`summary.json`,
  `artifact_manifest.json`, `report.md`).
- ✅ **Risk isolation** — production failures of one service don't affect
  the other (separate systemd units, separate data dirs, separate DBs).

### Negative

- ❌ **Documentation duplication** — for a while, two parallel sets of
  docs existed (v1.x autosu + v2.0.0 AiSub). The v1.x docs are now
  marked **legacy** in their headers; new contributors should follow
  the v2.0.0 layer (`docs/Readme.md`, `RUNBOOK.md`,
  `docs/PRODUCTION_ACCEPTANCE_20260806.md`).
- ❌ **Shared venv is transitional** — `/opt/autosu-studio/.venv` is
  read-only mounted. When the legacy `autosu-studio` service is
  eventually retired, AiSub must vendor its own venv.
- ❌ **Manual fail-closed flag flips** — to enable webhooks, gallery,
  guest, etc. in production, the operator must explicitly set env vars
  AND restart the service. There's no admin UI for these.

### Migration / acceptance evidence

The first production acceptance run is
`docs/reports/aisub_production_final_20260806_011945/` with verdict
**PASS** (85/85 checks, 4 testcases, 0 critical errors, real media
output verified independently).

The failure history before that pass is preserved in earlier report
directories (`aisub_production_20260806_002504/` = FAIL,
`aisub_production_rerun_20260806_002647/` = INVALIDATED) as a learning
record. The INVALIDATED run is **explicitly NOT** acceptable evidence,
even though its structural checks passed.

## References

- `docs/PRODUCTION_ACCEPTANCE_20260806.md` — the acceptance verdict
- `docs/reports/aisub_production_final_20260806_011945/report.md` — the
  sealed evidence bundle
- `docs/PROGRAM_STUDY.md` — the audit that motivated the rebuild
- `docs/Readme.md` — the canonical Thai index that deprecates v1.x docs
- `app/config.py:198-231` — the fail-closed validator
- `deploy/systemd/aisub-studio.service` — the hardened unit
- `deploy/nginx/aisub.cutdee.com.conf` — the edge rate limiting + TLS
- ADR-001 (rebuild-from-scratch), ADR-006 (in-process worker),
  ADR-007 (in-process pub-sub), ADR-012 (VPS not cloud) — related