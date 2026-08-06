# 🚀 Deploy Runbook — AiSub Studio on VPS (157.85.107.40)

> **Audience:** SRE / owner-operator of the production VPS.
> **Audience:** New engineer taking over deployment.
> **Last updated:** 2026-08-06
> **Status:** Production (`https://aisub.cutdee.com`)
> **Companion:** [RUNBOOK.md](../../RUNBOOK.md) for higher-level ops, [ENV_REFERENCE.md](ENV_REFERENCE.md) for env vars.

---

## 📋 Table of Contents

1. [VPS at a glance](#vps-at-a-glance)
2. [Layout on disk](#layout-on-disk)
3. [Services & processes](#services--processes)
4. [Configuration files in git](#configuration-files-in-git)
5. [Configuration files on server (not in git)](#configuration-files-on-server-not-in-git)
6. [Daily verification](#daily-verification)
7. [Deploy a new release](#deploy-a-new-release)
8. [Rollback](#rollback)
9. [Logs & troubleshooting](#logs--troubleshooting)
10. [Capacity & disk](#capacity--disk)
11. [Certificate rotation](#certificate-rotation)
12. [Backup & restore](#backup--restore)
13. [Common incidents](#common-incidents)

---

## VPS at a glance

| Field | Value |
|---|---|
| Host | `157.85.107.40` (VPS, shared with `freesub.cutdee.com` legacy) |
| Domain | `https://aisub.cutdee.com` |
| TLS cert | Let's Encrypt (`/etc/letsencrypt/live/aisub.cutdee.com/`) |
| Certbot timer | `certbot.timer` (active) |
| Service | `aisub-studio.service` (user `sj88`, loopback `127.0.0.1:55502`) |
| Backend listener | `127.0.0.1:55502` (no public exposure) |
| vhost nginx | `/etc/nginx/sites-enabled/aisub.cutdee.com.conf` |
| OS family | Linux (systemd) |

The full acceptance record sits in
[`docs/reports/aisub_production_final_20260806_011945/report.md`](../reports/aisub_production_final_20260806_011945/report.md).
Any claim below about live state must be re-verified by running the matching
verification command and pointing at the new run bundle.

---

## Layout on disk

```
/opt/
├── aisub-studio/                    ← AiSub deploy root
│   ├── .env                          (mode 600; NOT in git; contains AUTH_SECRET)
│   ├── current → releases/aisub_20260806_010302    (symlink)
│   ├── releases/
│   │   └── aisub_20260806_010302/
│   │       ├── main.py
│   │       ├── app/  static/  scripts/  deploy/  tests/  docs/  …
│   │       └── requirements.txt  requirements-dev.txt  package.json
│   ├── data/                         (gitignored runtime data; symlink target or under /var/lib)
│   └── vendor/                       (gitignored; shared Python runtime if independent)
/opt/autosu-studio/                    ← Legacy `/opt/autosu-studio` belongs to
│   ├── .venv/                       the legacy freesub deploy. Read-only for
│   └── models/{whisper,pathumma}    AiSub; READ-ONLY (mounted) for PyTorch
/var/
├── lib/aisub-studio/
│   └── autosu.db                    ← Isolated SQLite WAL database
├── cache/aisub-studio/
│   ├── triton/                      (PyTorch Triton kernel cache)
│   ├── xdg/                         (XDG_CACHE_HOME for downstream libs)
│   └── pythainlp/                   (PyThaiNLP corpus data; ProtectHome-safe)
/var/backups/aisub-studio/            ← rollback archives before each release
```

> **Critical invariant:** the legacy `/opt/autosu-studio/.venv` and
> `/opt/autosu-studio/models/*` are mounted **read-only** by the AiSub service
> unit (`deploy/systemd/aisub-studio.service` lines 37-38). They are NEVER
> mutated by AiSub. Disk pressure on the shared VPS means we re-use the
> legacy Python runtime and model weights in this transitional deployment;
> the long-term target is fully isolated `/opt/aisub-studio/venv`.

---

## Services & processes

| Unit | Owner | Purpose |
|---|---|---|
| `nginx.service` | root | Reverse-proxy TLS + rate-limit + WebSocket |
| `aisub-studio.service` | sj88 | FastAPI process on `127.0.0.1:55502` (also runs the in-process job worker) |
| `certbot.timer` | root | Daily renew-execution + renewal hooks |

AiSub runs as a **single FastAPI process** that **also** drives the job worker
in a daemon thread (`app/workers/job_worker.py`). There is no separate worker
systemd unit.

```bash
sudo systemctl status aisub-studio.service --no-pager
sudo journalctl -u aisub-studio.service -n 200 --no-pager
sudo systemctl list-dependencies aisub-studio.service
```

---

## Configuration files in git

| File | Purpose |
|---|---|
| `env.prod.example` | Canonical `.env` template (no secrets, copy then fill) |
| `deploy/nginx/aisub.cutdee.com.conf` | nginx vhost (rate-limit, WS upgrade, security headers) |
| `deploy/nginx/aisub.cutdee.com.bootstrap.conf` | Placeholder used while TLS is being bootstrapped |
| `deploy/systemd/aisub-studio.service` | systemd unit with hardening + ReadOnlyPaths |
| `package.json` | Node devDeps for the paired-evidence harness |

---

## Configuration files on server (not in git)

These MUST exist on `/opt/aisub-studio/.env` for the service to start:

```bash
ls -la /opt/aisub-studio/.env
sudo head -1 /opt/aisub-studio/.env             # "AiSub Studio production env"
sudo grep -E '^(AUTH_SECRET|APP_PORT)=' /opt/aisub-studio/.env
```

If `AUTH_SECRET` is empty, set it (see
[`ENV_REFERENCE.md`](ENV_REFERENCE.md) > Production guardrails):

```bash
sudo systemctl stop aisub-studio.service
sudo bash -c 'echo "AUTH_SECRET=$(python3 -c "import secrets;print(secrets.token_urlsafe(64))")" \
  >> /opt/aisub-studio/.env'
sudo systemctl start aisub-studio.service
```

---

## Daily verification

```bash
# 1) Process / port / TLS
sudo systemctl is-active aisub-studio.service  # → active
ss -ltn 'sport = :55502'                       # → 127.0.0.1:55502
sudo nginx -t && sudo nginx -T 2>/dev/null | grep -E 'server_name aisub\.cutdee'

# 2) Liveness / readiness / config
curl -fsSL https://aisub.cutdee.com/healthz
curl -fsSL https://aisub.cutdee.com/readyz | jq
curl -fsSL https://aisub.cutdee.com/api/config | jq

# 3) Cert
echo | openssl s_client -connect aisub.cutdee.com:443 \
  -servername aisub.cutdee.com 2>/dev/null \
  | openssl x509 -noout -dates -fingerprint -sha256

# 4) Automation
sudo certbot renew --dry-run
sudo nginx -t
```

If any check above fails, follow the incident playbooks at the bottom of this
doc; do not "fix forward" without first capturing the failure bundle.

---

## Deploy a new release

```bash
# 0. From the dev box (Windows), produce a sealed release archive
python scripts/make_release.py --tag aisub_$(date -u +%Y%m%d_%H%M%S)
# → emits C:\temp\autosu-studio-deploy\<tag>\<tag>.tar.gz + SHA256

# 1. Copy to the VPS (scp / rsync)
scp C:\temp\autosu-studio-deploy\<tag>\<tag>.tar.gz \
  sj88@157.85.107.40:/tmp/

# 2. On the VPS: extract, replace symlink, reload (no downtime if you use the
#    procedure in scripts/install.sh). Minimum-risk variant:
ssh sj88@157.85.107.40
sudo -i
TAG=<tag>
mkdir -p /opt/aisub-studio/releases/${TAG}
tar -xzf /tmp/${TAG}.tar.gz -C /opt/aisub-studio/releases/${TAG}
ln -sfn /opt/aisub-studio/releases/${TAG} /opt/aisub-studio/current
sudo systemctl restart aisub-studio.service
sleep 3
curl -fsSL https://aisub.cutdee.com/readyz | jq .checks
```

The full deploy orchestration, including atomic symlink dance and
pre-flight checks, lives in `scripts/install.sh` — never bypass it on the
first deploy.

---

## Rollback

AiSub keeps every prior release on disk until manually pruned. To roll back:

```bash
sudo systemctl stop aisub-studio.service
ln -sfn /opt/aisub-studio/releases/<previous-tag> /opt/aisub-studio/current
sudo systemctl start aisub-studio.service
curl -fsSL https://aisub.cutdee.com/readyz | jq
```

If the rollback is required because the database schema changed, follow
`docs/BACKUP_RESTORE.md` instead — rollback of a schema-changing release
is not safe.

---

## Logs & troubleshooting

```bash
# Service journal (most recent 200 lines, follow)
sudo journalctl -u aisub-studio.service -n 200 -f

# nginx access + error
sudo tail -n 200 /var/log/nginx/aisub.cutdee.com.access.log
sudo tail -n 200 /var/log/nginx/aisub.cutdee.com.error.log

# Worker heartbeat (matches readyz check)
watch 'cat /var/lib/aisub-studio/worker_heartbeat.json 2>/dev/null | jq .'

# ffmpeg / whisper stall (if a job hangs)
ps -ef | grep -E 'ffmpeg|whisper' | grep -v grep
sudo lsof -p <pid> | grep -E 'cuda|whisper'
```

If a job is stuck in `running`:

1. Note its `job_id`.
2. Confirm `worker_enabled=true` in `.env`.
3. Confirm SQLite is not locked: `sudo fuser /var/lib/aisub-studio/autosu.db`.
4. If persistent, restart `aisub-studio.service` — `recover_stale_jobs()`
   on startup will re-queue jobs that have been `running` for more than
   `STALE_JOB_RECOVERY_MINUTES`.

---

## Capacity & disk

```bash
# Disk usage on the shared volumes
df -h /var /opt /var/cache
sudo du -sh /var/lib/aisub-studio /var/cache/aisub-studio
sudo du -sh /opt/autosu-studio/.venv /opt/autosu-studio/models

# Retention guard (runs inside the worker; double-check timestamps)
sudo -u sj88 sqlite3 /var/lib/aisub-studio/autosu.db \
  "SELECT id, status, output_paths, created_at, finished_at FROM jobs \
   ORDER BY finished_at DESC LIMIT 10;"
```

**Free-space playbook** (when disk < 10 GiB free):

1. `sudo du -sh /opt/autosu-studio/.venv /opt/autosu-studio/models /var/cache/aisub-studio/*` — understand who consumes what.
2. The legacy `external auto-cut-live` pip writer (see `docs/timesheet.md` > 2026-08-05 entry) was the previous cause; check `find / -name '*.dist-info' -newer /tmp/.diskclean -type d 2>/dev/null`.
3. Cold cleanup of the application — nothing should be evicted by hand, since the worker retries every 15 minutes. If free space does not recover within an hour, escalate.

---

## Certificate rotation

AiSub uses Let's Encrypt (certbot). The cert was issued with
`--register-unsafely-without-email` for the
[`aisub_production_final_20260806_011945`](../reports/aisub_production_final_20260806_011945/report.md)
deploy. **Renewal notifications are therefore disabled**; track expiry manually.

```bash
# Inspect the current cert and chain
echo | openssl s_client -connect aisub.cutdee.com:443 \
  -servername aisub.cutdee.com 2>/dev/null | openssl x509 -noout -dates -fingerprint
sudo certbot certificates

# Renew (dry-run first)
sudo certbot renew --dry-run
sudo certbot renew

# After renewal: nginx does NOT pick up new certs automatically
sudo nginx -s reload
```

To **attach a contact email** for expiry alerts (recommended before 2026-11-03):

```bash
sudo certbot update_account --email <ops-email> --agree-tos --no-eff-email
```

---

## Backup & restore

Automated by `scripts/backup.sh` (installed on cron, see
`deploy/cron/autosu-monitor`). The most important files to protect:

| Asset | Where | Size hint |
|---|---|---|
| SQLite DB | `/var/lib/aisub-studio/autosu.db` (and `-wal`/`-shm`) | grows ~KB / job |
| `.env` | `/opt/aisub-studio/.env` (mode 600) | < 1 KB but irreplaceable |
| Settings | `/var/lib/aisub-studio/autosu_settings.json`, `normalize_settings.json` | < 10 KB |
| Outputs | `/var/lib/aisub-studio/.../withsub/*.mp4` | per job |
| Rollback tarball | `/var/backups/aisub-studio/` (per release) | ~10 MB |

Restore procedure: see `docs/BACKUP_RESTORE.md` (procedures are written for
the legacy `/opt/autosu-studio` paths — substitute `/opt/aisub-studio` and
the relevant service name).

---

## Common incidents

| Symptom | First action |
|---|---|
| `https://aisub.cutdee.com/healthz` 502 | `sudo nginx -t` then `sudo nginx -s reload`; then `sudo systemctl status aisub-studio.service` |
| Readyz returns `model: false` | Check `WHISPER_MODELS_DIR` and `PATHUMMA_MODELS_DIR` are mounted; `ls -la /opt/autosu-studio/models/whisper/small.pt` |
| Cert renewal failed | `sudo certbot certificates`; on `error 2`, check `sudo nginx -t` (certbot pre-hook reloads nginx) |
| Worker stuck | `recover_stale_jobs` is invoked automatically on restart; otherwise `sudo systemctl restart aisub-studio.service` |
| OOM in ffmpeg | Confirm `FFMPEG_GLOBAL_MAX=1` in `.env` matches the host capability; reduce resolution cap |
| CSP / HSTS mismatch | Confirm nginx vhost includes all `add_header` directives from `deploy/nginx/aisub.cutdee.com.conf` |

For deeper history, see `docs/INCIDENTS.md` (most entries describe the legacy
`freesub` deployment; the methodology translates directly).

---

## Acceptance gate (mandatory before re-pointing DNS or releasing)

A production release is accepted only after the paired-evidence harness plus
an independent remote-media audit both pass. The harness invocation and
required output shape are documented in [`docs/HARNESS.md`](HARNESS.md); the
canonical example bundle for the current live release is at
[`docs/reports/aisub_production_final_20260806_011945/`](../reports/aisub_production_final_20260806_011945/report.md).
