# 📈 Capacity Planning

> **Audience:** SRE, project owner, anyone planning for growth.
> **Last updated:** 2026-08-05

---

## 📋 Table of Contents

1. [Current Capacity](#current-capacity)
2. [Bottlenecks](#bottlenecks)
3. [When to Scale](#when-to-scale)
4. [Scaling Tiers](#scaling-tiers)
5. [Scaling Procedures](#scaling-procedures)
6. [Load Testing](#load-testing)
7. [Forecasting](#forecasting)
8. [Cost per Scale Tier](#cost-per-scale-tier)

---

## Current Capacity

### Measured limits (single VPS, 1 worker)

| Metric | Current | Theoretical max | Headroom |
|---|---|---|---|
| **Concurrent users (HTTP)** | 10-20 | 100+ (uvicorn async) | 5-10x |
| **Concurrent users (WebSocket)** | 5-10 | 50+ (in-process) | 5-10x |
| **Concurrent jobs** | 1 | 1 (VRAM limit) | 0x (need bigger GPU) |
| **Jobs/hour** | 5-10 | 80 (theoretical) | 8-16x |
| **DB rows** | 1K | 1M+ | 1000x |
| **DB connections** | 1-5 | 100+ (MySQL max) | 20x |
| **Disk** | 50 GB | 200 GB available | 4x |
| **VRAM** | 5.5 GB peak | 6 GB available | 0.5 GB (tight!) |

**Current state:** Limited by **VRAM** (can't add concurrent jobs without bigger GPU).

---

## Bottlenecks

### 1. VRAM (highest priority)

**Limit:** 6 GB RTX 3050, 5.5 GB peak for Pathumma
**Symptom:** CUDA OOM errors, intermittent job failures
**Fix:** Bigger GPU (RTX 4060 Ti 16GB) or smaller model

**Monitor:**
```bash
nvidia-smi --query-gpu=memory.used,memory.free --format=csv,noheader
# If memory.used > 5500 MB, near limit
```

### 2. Worker thread (1 job at a time)

**Limit:** Single thread, 1 concurrent job
**Symptom:** Queue grows, wait time > 5 min
**Fix:** Add more workers (requires multi-concurrency VRAM)

**Monitor:**
```sql
SELECT COUNT(*) FROM jobs WHERE status='pending';
-- If > 10, queue is long
```

### 3. ffmpeg slot (1 at a time)

**Limit:** `APP_FFMPEG_GLOBAL_MAX=1` (CPU bound)
**Symptom:** ffmpeg jobs queued behind each other
**Fix:** Increase max (CPU is the limit, ~2-4 cores per ffmpeg)

**Monitor:**
```bash
ps -eo pid,rss,cmd | grep ffmpeg | grep -v grep | wc -l
# If > 1, multiple ffmpeg (shouldn't happen with current config)
```

### 4. MySQL connections

**Limit:** 1 per request, max 100 in pool
**Symptom:** "Too many connections" error
**Fix:** Connection pooling (currently no pool)

**Monitor:**
```sql
SHOW PROCESSLIST;
SHOW STATUS LIKE 'Max_used_connections';
```

### 5. Disk space

**Limit:** 200 GB available
**Symptom:** Uploads fail, log errors
**Fix:** Cleanup old jobs (>30 days), add disk

**Monitor:**
```bash
df -h /opt
# If > 90%, action needed
```

### 6. Bandwidth

**Limit:** 1 Gbps
**Symptom:** Slow uploads (>5 min for 50 MB)
**Fix:** Upgrade to 10 Gbps (uncommon on VPS)

**Monitor:**
```bash
# During uploads:
iftop -i eth0
```

---

## When to Scale

### Trigger thresholds

| Metric | Threshold | Action |
|---|---|---|
| **VRAM > 90%** (5.4 GB) | Bump bigger GPU | Schedule in 1 week |
| **Queue > 10** | Bump concurrency | Schedule in 1 week |
| **Queue > 50** | Scale URGENT | Within 24h |
| **API p95 > 1s** | Optimize or scale | Investigate within 24h |
| **Disk > 90%** | Cleanup or add disk | Within 48h |
| **DB conns > 50** | Add pooling | Within 1 week |
| **DB size > 1 GB** | Add indexes, archive | Investigate |
| **Cert expiry < 7 days** | Force renew | Immediate |

### Forecasting

```python
# Rough capacity formula:
# max_jobs_per_day = 86400 / avg_job_duration_sec
#                   = 86400 / 45
#                   = 1920 jobs/day (theoretical)

# Realistic (with overhead):
# jobs_per_day = 1920 * 0.3 = 576 jobs/day
# jobs_per_month = 576 * 30 = 17,280 jobs/month
# (5,000-10,000 is comfortable for current VPS)

# If we exceed 10,000 jobs/month, scale.
```

### Decision matrix

| Scenario | Action |
|---|---|
| **< 1,000 jobs/month** | Current setup is fine |
| **1,000-5,000 jobs/month** | Optimize (compression, smaller model) |
| **5,000-10,000 jobs/month** | Bigger GPU (A4000) |
| **10,000-50,000 jobs/month** | Multiple VPS + shared DB |
| **50,000+ jobs/month** | Cloud (AWS) + multi-region |

---

## Scaling Tiers

### Tier 0: Current (≤ 1,000 jobs/month)

**Setup:** 1 VPS, 1 worker, Pathumma

- **VPS:** $50/month
- **VRAM:** 6 GB
- **Concurrency:** 1
- **Throughput:** 5-10 jobs/hour
- **Cost per job:** $0.05

### Tier 1: Optimized (1,000-5,000 jobs/month)

**Changes:**
- Switch to Pathumma medium (saves VRAM, allows 1.5x)
- Use h264 fast preset (faster burn)
- Add DB connection pool
- Enable service worker for static cache

**Setup:** Same VPS, smarter config

- **VPS:** $50/month
- **VRAM:** 6 GB
- **Concurrency:** 1 (but ~30% faster)
- **Throughput:** 7-15 jobs/hour
- **Cost per job:** $0.03

### Tier 2: Bigger GPU (5,000-15,000 jobs/month)

**Changes:**
- Upgrade to RTX 4060 Ti 16GB ($80/month)
- 2 concurrent workers
- Add job queue UI (priority)
- Pre-load models (no load time per job)

**Setup:** 1 VPS, 2 workers

- **VPS:** $80/month
- **VRAM:** 16 GB
- **Concurrency:** 2
- **Throughput:** 20-40 jobs/hour
- **Cost per job:** $0.01

### Tier 3: A4000 (15,000-50,000 jobs/month)

**Changes:**
- Upgrade to RTX A4000 16GB ($150/month)
- 3-4 concurrent workers
- Job priority (Pro users first)
- Prometheus metrics
- Sentry error tracking

**Setup:** 1 VPS, 3-4 workers

- **VPS:** $150/month
- **VRAM:** 16 GB
- **Concurrency:** 3-4
- **Throughput:** 50-100 jobs/hour
- **Cost per job:** $0.005

### Tier 4: Multi-VPS (50,000+ jobs/month)

**Changes:**
- 2-3 VPS with load balancer
- Shared MySQL (or RDS)
- S3 for file storage
- Cloudflare Pro ($20)
- Email service ($15)
- Monitoring ($30)

**Setup:** 2-3 VPS, HA

- **VPS:** $200-400/month total
- **VRAM:** 32-48 GB total
- **Concurrency:** 6-12
- **Throughput:** 200+ jobs/hour
- **Cost per job:** $0.002

### Tier 5: Cloud (100,000+ jobs/month)

**Changes:**
- AWS / GCP
- ECS / EKS for workers
- RDS MySQL with replicas
- S3 + CloudFront
- Multi-region

**Setup:** Cloud-native

- **Cost:** $1,000-3,000/month
- **VRAM:** 100+ GB (multi-GPU)
- **Concurrency:** 50+
- **Throughput:** 1,000+ jobs/hour
- **Cost per job:** $0.001-0.003

---

## Scaling Procedures

### Vertical scale (bigger VPS)

```bash
# 1. Stop service
sudo systemctl stop autosu-studio.service

# 2. Verify all jobs done
mysql -h <mysql-host> -u autosu -p -e "SELECT COUNT(*) FROM jobs WHERE status='running'"

# 3. Snapshot current VPS (VPS provider specific)
# e.g., DigitalOcean: snapshot
# e.g., Vultr: snapshot

# 4. Resize VPS (VPS provider specific)
# e.g., upgrade to bigger plan

# 5. Verify new resources
nvidia-smi  # bigger GPU
free -h     # more RAM
df -h       # bigger disk

# 6. Update .env if needed
# (e.g., APP_WORKER_MAX_CONCURRENCY=2 for 2 GPU slots)

# 7. Start service
sudo systemctl start autosu-studio.service

# 8. Verify
curl -s https://freesub.cutdee.com/healthz

# 9. Monitor for 24h
```

### Horizontal scale (add VPS)

**Not currently supported** — would require:
- Shared DB (already have, MySQL on <mysql-host>)
- Shared storage (NFS or S3, not yet set up)
- Load balancer (nginx upstream, not yet set up)
- Code changes (worker needs to coordinate with other workers)

**Estimated effort:** 2-3 weeks.

### Load balancer (nginx upstream)

```nginx
# /etc/nginx/sites-enabled/freesub.cutdee.com.ssl.conf

upstream autosu_backends {
    ip_hash;  # sticky session for WebSocket
    server 127.0.0.1:55501;
    server 127.0.0.1:55502;  # future second VPS
}

server {
    # ...
    location / {
        proxy_pass http://autosu_backends;
        # ...
    }
}
```

---

## Load Testing

See [LOAD_TESTING.md](LOAD_TESTING.md) for full procedure.

### Quick test

```bash
# 1. 100 concurrent API requests
ab -n 1000 -c 100 https://freesub.cutdee.com/api/dashboard/stats

# 2. Sustained load
while true; do
  curl -s https://freesub.cutdee.com/api/jobs -H "Authorization: Bearer <token>" > /dev/null
  sleep 0.1
done

# 3. Watch resources
htop
nvidia-smi pmon -c 1
mysql -e "SHOW PROCESSLIST"
```

### Expected results (current VPS)

| Test | Expected | Pass? |
|---|---|---|
| 100 RPS GET /api/dashboard | p50 < 50ms, p95 < 200ms | ✅ |
| 10 concurrent uploads | All complete | ✅ |
| 10 concurrent WebSockets | All stay connected | ✅ |
| 1 job per minute sustained | All complete | ✅ |
| 5 jobs per minute | Queue grows (1 worker limit) | ⚠️ expected |

---

## Forecasting

### Linear projection

```
Users:   1K → 10K → 100K → 1M
Jobs/mo: 100 → 1K → 10K → 100K
Cost:    $50 → $50 → $150 → $500
Team:    1   → 1   → 2    → 5
```

### Exponential growth scenario

If we go viral (10x growth/year):

```
Year 0:  1K users,   100 jobs/mo,   $50/mo,  1 dev
Year 1:  10K users,  1K jobs/mo,    $80/mo,  1 dev
Year 2:  100K users, 10K jobs/mo,   $150/mo, 2 devs
Year 3:  1M users,   100K jobs/mo,  $500/mo, 5 devs
```

### Inflection point

When to migrate to cloud: **> 50K jobs/month** OR **> 100K users**

Reason: At that scale, the dev-time cost dominates infra cost. Cloud saves dev time (managed services) more than it costs in $$.

---

## Related Documents

- **COST_ANALYSIS.md** — detailed costs
- **PERFORMANCE.md** — benchmarks
- **DEPLOYMENT_TOPOLOGY.md** — current setup
- **RUNBOOK.md** — when to scale procedures
- **LOAD_TESTING.md** — capacity tests
