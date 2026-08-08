# 🌐 Deployment Topology

> **⚠️ IMPORTANT (2026-08-08):** AutoSu Studio now runs on **TWO servers**!
> See [`DEPLOYMENT_DUAL.md`](DEPLOYMENT_DUAL.md) for the complete guide.
> - `freesub.cutdee.com` → 157.85.107.40 (production, RTX 3050)
> - `vipsub.cutdee.com` → 110.164.146.205 (VIP, RTX 5060 Ti 16GB)

> **Audience:** Network admins, SRE, anyone deploying or troubleshooting.
> **Last updated:** 2026-08-08

---

## 📋 Table of Contents

1. [High-Level Architecture](#high-level-architecture)
2. [Components](#components)
3. [Network Diagram](#network-diagram)
4. [Ports & Protocols](#ports--protocols)
5. [DNS & Domains](#dns--domains)
6. [SSL/TLS Certificates](#ssltls-certificates)
7. [Firewall Rules](#firewall-rules)
8. [Internal Communication](#internal-communication)
9. [External Communication](#external-communication)
10. [CDN & Caching](#cdn--caching)
11. [Geographic Distribution](#geographic-distribution)

---

## High-Level Architecture

```
                              Internet
                                  │
                                  ▼
                    ┌──────────────────────────┐
                    │   Cloudflare (DNS)       │
                    │   - DDoS protection      │
                    │   - Free tier            │
                    └────────────┬─────────────┘
                                 │ HTTPS
                                 ▼
                    ┌──────────────────────────┐
                    │   VPS 157.85.107.40      │
                    │   (RTX 3050, 32 cores)   │
                    │                          │
                    │   ┌──────────────────┐  │
                    │   │  nginx :80,:443  │  │
                    │   │  (SSL, static)   │  │
                    │   └────────┬─────────┘  │
                    │            │ HTTP       │
                    │   ┌────────▼─────────┐  │
                    │   │  FastAPI :55501  │  │
                    │   │  (loopback only) │  │
                    │   └────────┬─────────┘  │
                    │            │            │
                    │   ┌────────▼─────────┐  │
                    │   │  Worker (thread) │  │
                    │   │  ASR + ffmpeg    │  │
                    │   └────────┬─────────┘  │
                    └────────────┼────────────┘
                                 │ MySQL
                                 ▼
                    ┌──────────────────────────┐
                    │   MySQL 62.84.178.0:3306 │
                    │   (shared with subcut)   │
                    └──────────────────────────┘
                                 │
                                 ▼
                              M3 API
                          api.minimax.io
```

---

## Components

### Edge layer

| Component | Purpose | Location |
|---|---|---|
| **Cloudflare** | DNS, DDoS protection | Cloudflare edge (global) |
| **nginx** | SSL termination, reverse proxy, static files | 157.85.107.40:80, 443 |
| **certbot** | Let's Encrypt client (auto-renew) | 157.85.107.40 (cron) |

### Application layer

| Component | Purpose | Location | Process |
|---|---|---|---|
| **uvicorn** | ASGI server | 157.85.107.40:55501 | `python main.py` |
| **FastAPI** | Web framework | in-process | (same process) |
| **Worker thread** | Background job processor | in-process | `app/workers/job_worker.py` |

### Data layer

| Component | Purpose | Location | Size |
|---|---|---|---|
| **MySQL** | Primary database | 62.84.178.0:3306 | ~50 MB |
| **Local FS** | Uploads + outputs | /opt/autosu-studio/data/ | grows |
| **Models** | ASR model weights | /opt/autosu-studio/models/ | 5+ GB |

### External

| Component | Purpose | Endpoint |
|---|---|---|
| **M3 API** | Spellfix, suggestions | api.minimax.io:443 |
| **HuggingFace** | Model download | huggingface.co:443 |
| **Pathumma model** | Thai ASR | nectec/Pathumma-asr-large-v3 |

---

## Network Diagram

### Detailed

```
                    ┌─────────────────────────────────────────────┐
                    │                  Internet                   │
                    │              (any user, anywhere)            │
                    └───────────────────┬─────────────────────────┘
                                        │
                                        │ HTTPS (443)
                                        ▼
                ┌──────────────────────────────────────────────┐
                │   Cloudflare Edge                            │
                │   - DNS (freesub.cutdee.com → 157.85.107.40) │
                │   - DDoS protection                          │
                │   - Caching (optional)                       │
                │   - Free tier (no proxy, DNS-only)           │
                └───────────────────┬──────────────────────────┘
                                    │ HTTPS (443)
                                    ▼
┌───────────────────────────────────────────────────────────────┐
│  VPS 157.85.107.40 (Ubuntu 22.04)                            │
│  CPU: 32 cores | RAM: 15 GB | GPU: RTX 3050 6 GB             │
│                                                               │
│  ┌──────────────────────────────────────────────────────┐  │
│  │  nginx (1.24)                                          │  │
│  │  - Listen: 0.0.0.0:80, 0.0.0.0:443                    │  │
│  │  - SSL: Let's Encrypt (auto-renew)                    │  │
│  │  - Static: /var/www/manual, /var/www/proposal        │  │
│  │  - Proxy: /api/*, /ws/*, / → 127.0.0.1:55501          │  │
│  └──────────────────────┬───────────────────────────────┘  │
│                         │ HTTP (loopback)                   │
│                         ▼                                    │
│  ┌──────────────────────────────────────────────────────┐  │
│  │  uvicorn (FastAPI)                                    │  │
│  │  - Listen: 127.0.0.1:55501 (loopback only)          │  │
│  │  - ASGI: 12 routers, 45 endpoints                    │  │
│  │  - WebSocket: /ws/jobs/{id}                           │  │
│  └──────────────────────┬───────────────────────────────┘  │
│                         │                                    │
│  ┌──────────────────────▼───────────────────────────────┐  │
│  │  Worker thread (in-process)                          │  │
│  │  - Polls DB every 0.5s                                │  │
│  │  - Runs: ASR (CUDA) → ffmpeg burn                    │  │
│  │  - 1 concurrent job                                   │  │
│  └──────────────────────┬───────────────────────────────┘  │
│                         │                                    │
│  ┌──────────────────────▼───────────────────────────────┐  │
│  │  Filesystem                                           │  │
│  │  - /opt/autosu-studio/.env (chmod 600)               │  │
│  │  - /opt/autosu-studio/app/ (8,722 LoC code)          │  │
│  │  - /opt/autosu-studio/data/uploads/ (input videos)  │  │
│  │  - /opt/autos-studio/data/outputs/ (burned videos)  │  │
│  │  - /opt/autosu-studio/models/pathumma/ (2.9 GB)    │  │
│  │  - /var/www/manual/, /var/www/proposal/ (static)   │  │
│  └──────────────────────────────────────────────────────┘  │
│                                                               │
│  GPU: RTX 3050 6 GB (shared with user's dubbing service)    │
└───────────────────────────────────────────────────────────────┘
                                    │
                                    │ MySQL (TCP 3306)
                                    ▼
            ┌──────────────────────────────────────────────┐
            │   MySQL 8.0 (62.84.178.0:3306)               │
            │   - Shared with subcut                        │
            │   - 5 tables: users, refresh_tokens, jobs,   │
            │     job_events, api_tokens                    │
            │   - ~50 MB (autosu only)                      │
            └──────────────────────────────────────────────┘
                                    │
                                    │ HTTPS
                                    ▼
            ┌──────────────────────────────────────────────┐
            │   External APIs                                │
            │   - M3 API (api.minimax.io:443)                │
            │   - HuggingFace (huggingface.co:443)          │
            └──────────────────────────────────────────────┘
```

---

## Ports & Protocols

### Inbound to VPS

| Port | Protocol | Service | Bound to | Firewall |
|---|---|---|---|---|
| 22 | TCP | SSH | 0.0.0.0 | fail2ban |
| 80 | TCP | nginx HTTP | 0.0.0.0 | open (redirects to 443) |
| 443 | TCP | nginx HTTPS | 0.0.0.0 | open |

### Inbound to MySQL host

| Port | Protocol | Service | Bound to | Firewall |
|---|---|---|---|---|
| 22 | TCP | SSH | 0.0.0.0 | fail2ban |
| 3306 | TCP | MySQL | 0.0.0.0 (or specific IPs) | UFW allow from 157.85.107.40 |

### Internal (loopback)

| Port | Protocol | Service | Bound to |
|---|---|---|---|
| 55501 | TCP | FastAPI (prod) | 127.0.0.1 |
| 44441 | TCP | FastAPI (dev) | 127.0.0.1 |
| 55502 | TCP | (future: staging) | 127.0.0.1 |

### Outbound (from VPS)

| Destination | Protocol | Purpose | Auth |
|---|---|---|---|
| api.minimax.io:443 | HTTPS | M3 LLM | Bearer token |
| huggingface.co:443 | HTTPS | Model download | Optional token |
| 62.84.178.0:3306 | TCP MySQL | Database | username/password |
| pypi.org:443 | HTTPS | pip install | None |

---

## DNS & Domains

### Current domains

| Domain | Type | Points to | Purpose |
|---|---|---|---|
| `freesub.cutdee.com` | A | 157.85.107.40 | Production app |
| `tt2026online-v3-dev.sj88ai.com` | A | 157.85.107.40 | Dev instance |

### DNS records (Cloudflare)

```
freesub.cutdee.com.        300 IN A 157.85.107.40
tt2026online-v3-dev.sj88ai.com. 300 IN A 157.85.107.40
```

### Cloudflare settings

- **Proxy:** DNS only (gray cloud, not orange) — direct IP exposure
- **SSL:** Full (Cloudflare → origin is HTTPS)
- **Caching:** Disabled (dynamic content)
- **Minify:** Off
- **Brotli:** Off (we gzip at nginx)

> **Note:** Currently using DNS-only (not proxied through Cloudflare). To enable proxy, set the cloud to orange in Cloudflare dashboard.

### Wildcard subdomains (not currently used)

If we need `*.freesub.cutdee.com`:

```
*.freesub.cutdee.com.   300 IN A 157.85.107.40
```

---

## SSL/TLS Certificates

### Let's Encrypt (via certbot)

| Domain | Cert path | Auto-renew |
|---|---|---|
| `freesub.cutdee.com` | `/etc/letsencrypt/live/freesub.cutdee.com/` | cron daily |
| `tt2026online-v3-dev.sj88ai.com` | `/etc/letsencrypt/live/tt2026online-v3-dev.sj88ai.com/` | cron daily |

### Cert files

For each domain:
- `fullchain.pem` — full chain (cert + intermediates)
- `privkey.pem` — private key (chmod 600)
- `chain.pem` — intermediates only
- `cert.pem` — cert only

### Auto-renew (cron)

certbot installs a cron or systemd timer:

```bash
# Test renewal (dry-run)
sudo certbot renew --dry-run

# Force renewal (if expiring soon)
sudo certbot renew --force-renewal

# After renewal, reload nginx
sudo systemctl reload nginx
```

### TLS settings (in nginx)

```nginx
ssl_protocols TLSv1.2 TLSv1.3;
ssl_ciphers 'ECDHE-ECDSA-AES256-GCM-SHA384:ECDHE-RSA-AES256-GCM-SHA384:ECDHE-ECDSA-CHACHA20-POLY1305:ECDHE-RSA-CHACHA20-POLY1305';
ssl_prefer_server_ciphers off;
ssl_session_cache shared:SSL:10m;
ssl_session_timeout 1d;
ssl_session_tickets off;
```

### Verify

```bash
# Check cert expiry
echo | openssl s_client -servername freesub.cutdee.com -connect freesub.cutdee.com:443 2>/dev/null | openssl x509 -noout -dates

# Should show:
# notBefore=...
# notAfter=... (90 days from issue)
```

---

## Firewall Rules

### UFW (Ubuntu Firewall)

On VPS 157.85.107.40:

```bash
sudo ufw default deny incoming
sudo ufw default allow outgoing
sudo ufw allow ssh
sudo ufw allow http
sudo ufw allow https
sudo ufw enable
```

On MySQL host 62.84.178.0:

```bash
sudo ufw default deny incoming
sudo ufw default allow outgoing
sudo ufw allow ssh
sudo ufw allow from 157.85.107.40 to any port 3306
sudo ufw enable
```

### fail2ban (SSH brute-force protection)

```bash
# Check jail status
sudo fail2ban-client status sshd

# Unban IP
sudo fail2ban-client set sshd unbanip 1.2.3.4
```

### Verify

```bash
# External port scan
nmap -p 22,80,443 freesub.cutdee.com

# Should show:
# 22/tcp  open  ssh
# 80/tcp  open  http
# 443/tcp open  https
# (no 55501 — that's loopback only)
```

---

## Internal Communication

### App → MySQL

```
FastAPI (157.85.107.40:55501)
    → PyMySQL (sync)
    → TCP 62.84.178.0:3306
    → MySQL user=autosu
    → DB autosu
```

- **Auth:** username + password (in .env)
- **Encryption:** None (plain TCP)
- **Risk:** If VPS is compromised, MySQL password is exposed

> **Future improvement:** Enable MySQL SSL (`require_secure_transport=ON`)

### Worker → GPU

```
Worker thread
    → CUDA (PyTorch / HF transformers)
    → /dev/nvidia0
    → RTX 3050
```

- **Local only** (no network)
- **Driver:** NVIDIA 560+ (CUDA 12+)

### Worker → ffmpeg

```
Worker thread
    → subprocess.run(['ffmpeg', ...])
    → /usr/bin/ffmpeg
    → CPU (all cores)
```

- **Local only**
- **CPU:** libx264 uses all cores by default

### Worker → M3 API

```
Worker thread
    → httpx.AsyncClient
    → HTTPS api.minimax.io:443
    → POST /v1/chat/completions
    → 60s timeout, 3 retries
```

- **Internet**
- **Auth:** Bearer token

### Worker → HuggingFace (one-time)

```
Worker (first run only)
    → HTTPS huggingface.co:443
    → GET model files
    → Save to /opt/autosu-studio/models/
```

- **One-time per model**
- **No auth** (public models)
- **Future:** Use HF token for private models

---

## External Communication

### Browser → Server

```
Browser
    → HTTPS (443)
    → Cloudflare (DNS only, no proxy)
    → nginx (SSL termination)
    → FastAPI (loopback)
```

- **Latency:** ~50-200ms (depends on user location)
- **Bandwidth:** 1 Gbps at VPS

### M3 API (LLM)

```
FastAPI
    → HTTPS (443) api.minimax.io
    → MiniMax-M3 (Anthropic-compat)
    → ~2-5s response time
```

- **Rate limit:** unknown, but reasonable
- **Cost:** pay per token (M3 is more expensive than M2.7)

### HuggingFace

```
FastAPI (first run)
    → HTTPS (443) huggingface.co
    → nectec/Pathumma-asr-large-v3
    → 2.9 GB download
    → ~2-5 min (depends on bandwidth)
```

- **Rate limit:** 100 GB/month free (HF Pro: $9/month, 1 TB)

---

## CDN & Caching

### Currently NOT using CDN

Cloudflare is DNS-only (not proxy). All traffic goes direct to origin.

### What we cache (nginx)

- `/manual/` — 7 days (static)
- `/proposal/` — 7 days (static)
- `/static/app.js`, `app.css`, `i18n.js` — 7 days (with version param for bust)
- `/api/*` — no cache (dynamic)

### Service Worker (frontend)

AutoSu Studio uses a service worker for:
- Offline shell
- Static asset cache
- API cache (with stale-while-revalidate)

See [web-gotchas-registry] (user memory) for SW gotchas.

### If we add Cloudflare proxy (orange cloud)

Would get:
- ✅ Global CDN
- ✅ DDoS protection
- ✅ HTTP/3 (QUIC)
- ✅ Brotli compression
- ❌ Origin IP hidden (good for security)
- ⚠️ WebSocket needs special config (Cloudflare supports WS but adds latency)
- ⚠️ Upload size limit (100 MB on free, 500 MB on Pro)

---

## Geographic Distribution

### Currently: single region (Bangkok / Singapore)

- VPS location: unknown (likely Singapore or Bangkok based on IP)
- All users in the same region
- Latency: ~50-200ms for most of Asia-Pacific

### Future: multi-region (if needed)

If we need global:
- Edge caching via Cloudflare (already in 300+ cities)
- Origin shield in 1-2 regions
- Database replication (read replicas in user regions)

Cost: $200-500/month for multi-region

---

## Disaster Recovery Topology

### Active (current)

```
User → Cloudflare → VPS-1 (157.85.107.40) → MySQL
```

### Failover (future, TODO)

```
User → Cloudflare LB → VPS-1 (active) ─┐
                                    → MySQL (shared)
                       → VPS-2 (standby)─┘
```

For now, manual failover (rebuild from backup).

---

## Monitoring Points

| What | How | Frequency |
|---|---|---|
| Service health | `curl /healthz` | 5 min (cron) |
| Disk space | `df -h` | 5 min (cron) |
| VRAM | `nvidia-smi` | 5 min (cron) |
| MySQL conns | `SHOW PROCESSLIST` | hourly (cron) |
| Cert expiry | `certbot renew --dry-run` | daily (cron) |
| Backup success | Cron exit code | daily (cron) |
| Error rate | `journalctl -p err` | 5 min (cron) |

See [RUNBOOK.md](RUNBOOK.md#monitoring-setup) for cron script.

---

## Related Documents

- **ARCHITECTURE.md** — System architecture
- **RUNBOOK.md** — Operations
- **BACKUP_RESTORE.md** — DR procedures
- **SECURITY.md** — Network security
- **TROUBLESHOOTING.md** — Network issues
