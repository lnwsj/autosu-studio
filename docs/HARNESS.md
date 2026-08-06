# 🧪 Paired-evidence harness — `scripts/run-paired-evidence.mjs`

> **Audience:** Engineers running pre-release / pre-rollback verification.
> **Last updated:** 2026-08-06
> **Companion:** [`DEPLOY_RUNBOOK.md`](DEPLOY_RUNBOOK.md), [`../reports/`](../reports/).

---

## 📋 Table of Contents

1. [What it is](#what-it-is)
2. [What it asserts](#what-it-asserts)
3. [Pre-conditions](#pre-conditions)
4. [Run](#run)
5. [Output bundle layout](#output-bundle-layout)
6. [Reading the verdict](#reading-the-verdict)
7. [Local vs production flag](#local-vs-production-flag)
8. [CI proposal](#ci-proposal)
9. [Debugging failures](#debugging-failures)

---

## What it is

A Playwright-driven Node.js script that pairs every UI interaction with the API
request/response it produces, captures browser screenshots at five semantic
stages per testcase, and materialises the entire bundle under
`docs/reports/<tag>_<YYYYMMDD_HHMMSS>/`. The bundle is the source of truth
for any acceptance claim.

```mermaid
    Browser (Playwright)
        │
        │ click events
        ▼
    UI screenshot stage 01─05  ───  PNG (semantic viewport)
        │
        │ XHR + X-Request-ID
        ▼
    app/api/{triplet}.json    ───  request + response + timing
        │
        │ canonical_text_sha256
        ▼
    pairs/{pair_id}__binding.json ───  evidence binding
        │
        ▼
    summary.json  test_matrix.json  artifact_manifest.json  report.md
```

The harness is **sealed**: the SHA-256 of the harness script itself is
recorded inside the bundle, and `artifact_manifest.json` lists every file
by SHA-256. Any post-hoc edit invalidates the bundle.

---

## What it asserts

Four testcases are exercised in the canonical run
(`aisub_production_final_20260806_011945`):

| Testcase | Pair count | Coverage |
|---|---|---|
| `tc01_auth_register` | 6 interactions / 14 checks | end-to-end registration → 200 → UI signed in |
| `tc02_subtitle` | 19 / 24 | upload init+chunks+complete → job create → done terminal state → compare-rendered playback |
| `tc03_normalize` | 14 / 23 | probe → preview → run → terminal state → playback proof |
| `tc04_mobile_security` | 8 / 21 | 390-px viewport → fail-closed feature flags + 404 paths + surface absence |

Total: **85 critical checks** + 3 bundle-wide gates (`no_unexpected_browser_errors_after_close`, `bundle_wide_secret_and_internal_path_scan`, `artifact_manifest_exact_hash_coverage`).

The following are NOT in the bundled assertions and must remain opt-in/secondary:

- Visual difference of normalize input vs output (the fixture is a dark portrait, intentionally similar)
- Stage-04 spinner screenshots (transient native UI)
- Provider spell-fix correctness (spell-fix is off unless a key is set)
- Mobile viewport geometry below 390 px
- WebSocket heartbeats (WS path is enabled but harness polls HTTP snapshot)

---

## Pre-conditions

| Need | Where |
|---|---|
| Node 20+ | (dev box) |
| `playwright@1.62.1` | `npm install` (only `devDependencies` in `package.json`) |
| Browser binary | `npx playwright install chromium` (one-off) |
| Test media | bundled at `aisub-e2e-en.mp4` (the harness fetches it from the suite) |
| Secret-free env | no `AUTH_SECRET` is needed; registration creates a fresh user |
| DNS | The harness hits whatever URL `EVIDENCE_BASE_URL` points to (e.g. `https://aisub.cutdee.com` for prod, `http://127.0.0.1:55502` for local) |

> **Production runs only ever use a fresh user.** The harness registers a
> new account via `/api/auth/register` and discards the credentials.
> Tokens/passwords/cookies/Authorization headers are redacted from
> recorded API bodies; only `access_token` excerpts used for assertion
> appear in test_matrix.json and are themselves SHA-256 hashed.

---

## Run

```bash
# Local-only smoke (against a dev server on http://127.0.0.1:55502)
npm install
npx playwright install chromium
npm run evidence -- --base http://127.0.0.1:55502 --tag local

# Production verification
npm run evidence -- --base https://aisub.cutdee.com --tag production
```

The script writes its bundle to `docs/reports/<tag>_<YYYYMMDD_HHMMSS>/`. The
folder name format matches `docs/reports/README.md`.

A run is "sealed" by SHA-256-asserting every JSON/PNG/log file in the manifest
at the end of execution. PASS requires:

- `checks_passed == checks_total` per testcase
- 0 critical errors
- `pair_completeness_pct == 100`
- `pair_consistency_pct == 100`
- `bundle_wide_secret_and_internal_path_scan` clean

---

## Output bundle layout

```
docs/reports/<tag>_<YYYYMMDD_HHMMSS>/
├── report.md                # one-page summary (humans)
├── report.html              # styled version (sharing)
├── summary.json             # rollup
├── test_matrix.json         # every check with expected vs actual
├── artifact_manifest.json   # SHA-256 of every file in the bundle
├── harness/
│   └── run-paired-evidence.mjs   # sealed copy of the runner
├── api/
│   └── <pair_id>__request|response|timing.json
├── pairs/
│   └── <pair_id>__binding.json  (canonical_text_sha256 + screenshot hashes)
├── screenshots/
│   └── <pair_id>__<01_open_page … 05_audio_ready_or_error>.png
└── logs/
    └── browser.log              # without secrets
```

The seal of every artifact (`report.md`, `report.html`, `summary.json`,
`test_matrix.json`, `artifact_manifest.json`, the harness script itself) is
listed in
[`PRODUCTION_ACCEPTANCE_20260806.md`](../PRODUCTION_ACCEPTANCE_20260806.md).

---

## Reading the verdict

Open `report.md`. The "Verdict" line is your green light.

If FAIL, open `test_matrix.json` and walk every `critical: true` check that
has `"passed": false`. Common patterns:

| Symptom | Meaning | Where to look next |
|---|---|---|
| `register_api_200` | Registration route returned non-200 | Service journal for stack trace; check `AUTH_REQUIRED`, `AUTH_RATE_LIMIT_PER_MINUTE` |
| `upload_*_200` | Upload protocol misbehaving | Read `docs/UPLOAD_PROTOCOL.md` (TODO) — confirm `UPLOAD_MAX_BYTES`, `UPLOAD_CHUNK_BYTES` and check nginx `client_max_body_size` |
| `terminal_status_reached` | Job did not finish | `journalctl -u aisub-studio.service` for the job_id; check FFmpeg and CUDA |
| `compare_playback_advanced` | Decoded video paused before 0.2s advance | Re-fetch the burned MP4; verify ASS sidecar exists |
| `feature_flags_fail_closed` | One of guest/gallery/webhooks returned enabled=false elsewhere | `.env` / `validate_runtime_security` |
| `gallery_api_fail_closed` | `/api/gallery/recent` returned non-404 | `GALLERY_ENABLED=false` must be in `.env` |
| `secret_scan_pass` | Credential leak in some recorded body | Look at the offending pair in `pairs/<pair_id>__binding.json`; ensure the harness redactor is up to date |

For per-request context, search `api/<pair_id>__response.json` by
`request_id`.

---

## Local vs production flag

The harness does not have a baked-in "prod" mode; what it sees depends on
`--base`. The outputs are structurally identical. However:

- **Production runs** are *the* acceptance record; the bundle is published and cited.
- **Local runs** are *smoke tests*, not "PASS_LOCAL" ≠ "PASS_PROD". This is enforced by `docs/reports/README.md` ("PASS_LOCAL_CONTRACT" is not a Production media claim).

It is intentional that any operator can rerun the harness against either
target with the same code path. The verdict table at the bottom of a local
report must be ignored for release decisions.

---

## CI proposal

A GitHub Actions workflow (sketch):

```yaml
name: paired-evidence (smoke)
on: [pull_request]
jobs:
  smoke:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: { python-version: '3.11' }
      - run: pip install -r requirements.txt -r requirements-dev.txt
      - run: python -m uvicorn main:app --port 55502 &  # background
      - uses: actions/setup-node@v4
        with: { node-version: '20' }
      - run: npm install && npx playwright install chromium
      - run: npm run evidence -- --base http://127.0.0.1:55502 --tag ci
      - uses: actions/upload-artifact@v4
        with: { name: paired-evidence, path: docs/reports/ci_*/ }
```

The artifact is uploaded but no `PASS` is enforced on PR — the harness is
designed for human review of the bundle, not as a pure green/red gate.
Promotion to prod should still go through a manual production harness run.

---

## Debugging failures

1. **`harness/run-paired-evidence.mjs` SHA-256 differs across runs** — you are editing the runner. Don't: rerun from a clean checkout of the branch you intend to release.
2. **Screenshots all blank** — your viewport is detached. Set `EVIDENCE_BROWSER_PROFILE_PATH` to a writable Chromium profile directory; check that the test box has a display server (or use `xvfb-run` on Linux).
3. **A pair has request ID echo mismatch** — server is rewriting `X-Request-ID` instead of echoing it. Check the ASGI middleware in `app/main.py` (`RequestIDMiddleware`) and any reverse-proxy `proxy_set_header X-Request-ID $http_x_request_id` (must be present in nginx vhost).
4. **`canonical_text_hash_consistency` fails** — the response body changes between the three places (request body, response body, binding) it should agree on. Inspect the affected pair's `pairs/<pair_id>__binding.json` to see which of the three diverged.
5. **`no_unexpected_browser_errors_after_close` > 0** — `logs/browser.log` will contain the error; inspect at the corresponding stage screenshot.

If a failure recurs in CI but the local run passes, suspect the testbox's
clock (timestamps in `pair_id`) and its TLS chain (cert handshake retried
by Chromium locally).
