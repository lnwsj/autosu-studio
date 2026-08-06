# Deployment topology — aisub.cutdee.com

## Production target

| Item | Value |
|---|---|
| DNS | `aisub.cutdee.com A 157.85.107.40` |
| TLS edge | nginx :443 |
| Upstream | `127.0.0.1:55502` |
| Code | `/opt/aisub-studio/releases/<release>` + `current` symlink |
| Persistent data | `/var/lib/aisub-studio` |
| Service | `aisub-studio.service` |
| Nginx config | `/etc/nginx/sites-available/aisub.cutdee.com` |
| Certificate | `/etc/letsencrypt/live/aisub.cutdee.com/` |

## Verified deployment snapshot — 2026-08-06

| Check | Verified value |
|---|---|
| Active release | `/opt/aisub-studio/releases/aisub_20260806_010302` |
| Archive SHA-256 | `38b9b54dcfd827bbe471e342834ae6a0e57870526ca83c307a41a019d99d9b74` |
| Service | `active/running`, `NRestarts=0` |
| HTTP/TLS | HTTP 301 to HTTPS; HTTPS 200 with certificate verification result 0 |
| Certificate | SAN `aisub.cutdee.com`, Let's Encrypt YE2, expires `2026-11-03 16:04:18 UTC` |
| Readiness | database, FFmpeg, worker and model checks all true |
| Public/backend bind | nginx public; application only `127.0.0.1:55502` |
| Renewal | `certbot.timer` active |
| Legacy isolation | `https://freesub.cutdee.com/` still returned 200 after deployment |

Production acceptance evidence is recorded in `docs/PRODUCTION_ACCEPTANCE_20260806.md`.
This is a dated snapshot, not a substitute for live checks during the next deployment.

## Isolation from existing services

Legacy `freesub.cutdee.com` remains at `/opt/autosu-studio` / port 55501 and development
remains at `/opt/autosu-studio-dev` / port 44441. AiSub uses neither their database nor
their uploads/outputs/cache. Only the large Python media environment and model weights are
temporarily consumed read-only because copying them would exceed the current disk gate.

## Network policy

- nginx is the only public listener for AiSub
- app bind is loopback; no UFW rule for 55502
- port 55502 was verified free across ss/lsof/systemd/nginx references before selection
- HTTP serves ACME then redirects to HTTPS
- nginx limits auth/work requests and accepts at most 9 MiB per HTTP body (chunks are 8 MiB)

## Capacity policy

Deployment requires enough space for source, isolated data/cache, a real input/output run and
rollback backup. Existing venv/models are not copied. If disk returns to critical threshold,
deployment is blocked and only exact verified recoverable caches may be cleaned.

## Certificate policy

Issue with webroot bootstrap and install final checked config only after certificate files exist.
Acceptance requires SAN `aisub.cutdee.com`, verified TLS without `-k`, HTTP→HTTPS redirect and
certbot renewal timer. Existing Certbot account has no contact email; this remains an operations risk.

`sudo nginx -t` passed at the verified snapshot. It also emitted pre-existing warnings from
other vhosts about repeated protocol options, proxy header hash sizing and a conflicting
`freesub.cutdee.com` server name. AiSub routing and legacy HTTP checks still passed; those
warnings are recorded for the owners of the other vhosts and were not changed as part of this scope.
