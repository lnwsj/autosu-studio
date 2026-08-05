# 📊 Metrics Reference

> **Audience:** SRE, on-call, anyone monitoring the system.
> **Last updated:** 2026-08-05 (Auto-generated)
> **Status:** 🚧 Sprint 5 will add Prometheus export; for now, see `GET /api/dashboard/stats`

---

## 📋 Table of Contents

1. [Overview](#overview)
2. [Where to Get Metrics](#where-to-get-metrics)
3. [System Metrics](#system-metrics)
4. [Application Metrics](#application-metrics)
5. [Job Metrics](#job-metrics)
6. [User Metrics](#user-metrics)
7. [GPU / VRAM Metrics](#gpu--vram-metrics)
8. [Database Metrics](#database-metrics)
9. [Alerts](#alerts)
10. [Custom Dashboards](#custom-dashboards)

---

## Overview

### Current state

We have **basic metrics** via:
- `GET /api/dashboard/stats` (per-user)
- `GET /api/dashboard/admin` (global, admin only)
- `GET /api/autosu/runtime` (VRAM, queue, model)
- `GET /api/stats` (uptime, request count)
- `journalctl` (logs)
- `nvidia-smi` (GPU)
- MySQL `SHOW STATUS` (DB)

### Future (Sprint 5+)

- Prometheus export at `/metrics`
- Grafana dashboard
- Custom alerts (Slack/email)

---

## Where to Get Metrics

### Quick stats (no auth)

```bash
# Service version
curl https://freesub.cutdee.com/version
# {"version": "1.4.2", "name": "autosu-studio"}

# Service stats
curl https://freesub.cutdee.com/api/stats
# {"uptime_sec": 86400, "requests_total": 12345, "errors_total": 23}

# Runtime
curl https://freesub.cutdee.com/api/autosu/runtime
# {"model_loaded": "pathumma", "vram_used_mb": 2337, ...}
```

### Per-user (requires auth)

```bash
# User's own stats
curl https://freesub.cutdee.com/api/dashboard/stats \
  -H "Authorization: Bearer <token>"
```

### Admin (global, requires admin role)

```bash
# Global stats
curl https://freesub.cutdee.com/api/dashboard/admin \
  -H "Authorization: Bearer <admin-token>"
```

### System (via SSH)

```bash
# CPU, RAM, disk
ssh sj88@157.85.107.40
htop
df -h
free -h

# GPU
nvidia-smi

# DB
mysql -h 62.84.178.0 -u autosu -p autosu -e "
  SELECT status, COUNT(*) FROM jobs GROUP BY status;
"

# Service
sudo systemctl status autosu-studio.service
```

---

## System Metrics

### CPU

```bash
# Current
top -bn1 | grep "Cpu(s)" | awk '{print $2}'

# Or via /proc
cat /proc/loadavg
# 0.45 0.32 0.28 1/234 5678
# 1min 5min 15min running/total last_pid
```

**Healthy:** < 70%
**Warning:** 70-90%
**Critical:** > 90%

### RAM

```bash
free -h
#               total        used        free      shared  buff/cache   available
# Mem:            15Gi       4.2Gi       2.1Gi       123Mi       8.7Gi        10Gi
# Swap:          2.0Gi       0.0Gi       2.0Gi
```

**Healthy:** < 80% used
**Warning:** 80-95%
**Critical:** > 95%

### Disk

```bash
df -h /opt
# Filesystem      Size  Used Avail Use% Mounted on
# /dev/sda1       200G   50G  150G  25% /
```

**Healthy:** < 80% used
**Warning:** 80-90%
**Critical:** > 90%

### Network

```bash
# Bandwidth (install iftop)
iftop -i eth0

# Connections
ss -tan | wc -l

# Per-IP
netstat -tn 2>/dev/null | awk '{print $5}' | cut -d: -f1 | sort | uniq -c | sort -rn | head
```

### Service uptime

```bash
# Via systemd
systemctl show autosu-studio --property=ActiveEnterTimestamp

# Via our API
curl https://freesub.cutdee.com/api/stats | jq .uptime_sec
```

---

## Application Metrics

### Request count

```bash
# Total (cumulative)
curl https://freesub.cutdee.com/api/stats | jq .requests_total
```

### Error rate

```bash
# Total errors
curl https://freesub.cutdee.com/api/stats | jq .errors_total

# Per minute (from journal)
sudo journalctl -u autosu-studio --since "1 minute ago" | grep -E "ERROR|Traceback" | wc -l
```

### Response time (p50, p95, p99)

**Currently NOT tracked.** Will be added with Prometheus in Sprint 5.

For now, sample manually:

```bash
# Time a request
time curl -s -o /dev/null https://freesub.cutdee.com/api/dashboard/stats \
  -H "Authorization: Bearer $TOKEN"
```

### Active connections

```bash
# WebSocket
ss -tan | grep :443 | grep -i upgrade | wc -l

# Total HTTP
ss -tan | grep :55501 | wc -l
```

### Worker status

```bash
curl https://freesub.cutdee.com/api/autosu/runtime
```

```json
{
  "worker_status": "running",  // "running" | "stopped" | "error"
  "queue_pending": 0,
  "queue_running": 1,
  "queue_error_last_hour": 2
}
```

---

## Job Metrics

### By status

```sql
SELECT status, COUNT(*) FROM jobs GROUP BY status;
```

**Expected:**
- `pending`: 0-10 (queue depth)
- `running`: 0-1 (worker concurrency)
- `done`: thousands (historical)
- `error`: <5% of done

### Per-user (last 30 days)

```sql
SELECT
  user_id,
  COUNT(*) AS total,
  SUM(CASE WHEN status='done' THEN 1 ELSE 0 END) AS done,
  SUM(CASE WHEN status='error' THEN 1 ELSE 0 END) AS error,
  ROUND(100.0 * SUM(CASE WHEN status='error' THEN 1 ELSE 0 END) / COUNT(*), 2) AS error_pct
FROM jobs
WHERE created_at > DATE_SUB(NOW(), INTERVAL 30 DAY)
GROUP BY user_id
ORDER BY total DESC
LIMIT 10;
```

### Average processing time

```sql
SELECT
  AVG(TIMESTAMPDIFF(SECOND, started_at, finished_at)) AS avg_sec,
  MIN(TIMESTAMPDIFF(SECOND, started_at, finished_at)) AS min_sec,
  MAX(TIMESTAMPDIFF(SECOND, started_at, finished_at)) AS max_sec,
  COUNT(*) AS jobs
FROM jobs
WHERE status='done'
  AND started_at > DATE_SUB(NOW(), INTERVAL 7 DAY);
```

### Error breakdown

```sql
SELECT error, COUNT(*) AS count
FROM jobs
WHERE status='error'
  AND created_at > DATE_SUB(NOW(), INTERVAL 7 DAY)
GROUP BY error
ORDER BY count DESC
LIMIT 10;
```

### Throughput (jobs/day)

```sql
SELECT
  DATE(created_at) AS day,
  COUNT(*) AS jobs,
  SUM(CASE WHEN status='done' THEN 1 ELSE 0 END) AS done
FROM jobs
WHERE created_at > DATE_SUB(NOW(), INTERVAL 30 DAY)
GROUP BY DATE(created_at)
ORDER BY day;
```

---

## User Metrics

### Total users

```sql
SELECT COUNT(*) FROM users WHERE status='active';
```

### New users (last 7 days)

```sql
SELECT COUNT(*) FROM users
WHERE created_at > DATE_SUB(NOW(), INTERVAL 7 DAY);
```

### Active users (last 30 days, any job)

```sql
SELECT COUNT(DISTINCT user_id) FROM jobs
WHERE created_at > DATE_SUB(NOW(), INTERVAL 30 DAY);
```

### Guest users

```sql
SELECT COUNT(*) FROM users WHERE role='guest';
```

### Users by plan

```sql
SELECT plan, COUNT(*) FROM users GROUP BY plan;
-- free: 100
-- pro: 0  (not yet)
```

### Per-user storage

```sql
SELECT
  u.id,
  u.email,
  COUNT(j.id) AS jobs,
  COALESCE(SUM(j.total_output_bytes), 0) AS total_bytes
FROM users u
LEFT JOIN jobs j ON j.user_id = u.id
GROUP BY u.id
ORDER BY total_bytes DESC
LIMIT 10;
```

---

## GPU / VRAM Metrics

### Current

```bash
nvidia-smi --query-gpu=memory.used,memory.free,memory.total,utilization.gpu,temperature.gpu --format=csv
# memory.used [MiB], memory.free [MiB], memory.total [MiB], utilization.gpu [%], temperature.gpu
# 2337, 3807, 6144, 0, 45
```

### Per-process

```bash
nvidia-smi pmon -c 1
# pid     gpu   sm   mem   cmd
# 12345   0     45   2300  python main.py
```

### Historical (track manually)

```bash
# Log every 5 min
*/5 * * * * nvidia-smi --query-gpu=memory.used --format=csv,noheader >> /var/log/vram.log
```

### Process-level VRAM

```bash
# All processes using GPU
nvidia-smi --query-compute-apps=pid,process_name,used_memory --format=csv

# Per-user (autosu)
ps -p $(pgrep -f "python main.py") -o pid,rss,cmd
# PID   RSS   CMD
# 1234  500MB python main.py
```

---

## Database Metrics

### Connection count

```sql
SHOW STATUS LIKE 'Max_used_connections';
SHOW STATUS LIKE 'Threads_connected';
```

### Slow queries

```sql
-- Enable slow query log
SET GLOBAL slow_query_log = 'ON';
SET GLOBAL long_query_time = 1;  -- log queries > 1 sec

-- View
SELECT * FROM mysql.slow_log ORDER BY start_time DESC LIMIT 10;
```

### Table sizes

```sql
SELECT
  table_name,
  ROUND(data_length/1024/1024, 2) AS data_mb,
  ROUND(index_length/1024/1024, 2) AS index_mb,
  table_rows
FROM information_schema.tables
WHERE table_schema = 'autosu'
ORDER BY data_length DESC;
```

### Index usage

```sql
SELECT
  object_schema,
  object_name,
  index_name,
  count_read,
  count_write
FROM performance_schema.table_io_waits_summary_by_index_usage
WHERE object_schema = 'autosu'
ORDER BY count_read DESC;
```

### Query cache hit rate (if enabled)

```sql
SHOW STATUS LIKE 'Qcache%';
```

---

## Alerts

### Current (cron-based)

`/etc/cron.d/autosu-monitor` runs every 5 min:

```bash
*/5 * * * * sj88 /opt/autosu-studio/scripts/monitor.sh >> /var/log/autosu-monitor.log 2>&1
```

Checks:
- Service active
- HTTPS returns 200
- Disk < 90%
- VRAM < 5.5 GB

### Future (Sprint 5): Slack/email alerts

```python
# Pseudocode
if vram_used_mb > 5500:
    send_slack(channel="#alerts", text="VRAM high: 5500 MB")

if disk_pct > 90:
    send_email(to="ops@sj88ai.com", subject="Disk 90% full")

if errors_last_5min > 10:
    send_slack(channel="#alerts", text="Error rate spike: 10 errors in 5 min")
```

### Alert thresholds (recommended)

| Metric | Warning | Critical |
|---|---|---|
| **CPU** | > 70% sustained 10 min | > 90% sustained 5 min |
| **RAM** | > 80% | > 95% |
| **Disk** | > 80% | > 90% |
| **VRAM** | > 5000 MB | > 5500 MB (OOM risk) |
| **Queue depth** | > 10 | > 50 |
| **Error rate** | > 5% in 1h | > 10% in 5min |
| **API p95** | > 500ms | > 2s |
| **Service down** | n/a | Immediate |
| **Cert expiry** | < 14 days | < 7 days |
| **DB connections** | > 50 | > 90 |

---

## Custom Dashboards

### Simple Grafana setup (TODO Sprint 5)

```yaml
# docker-compose.yml
version: '3.8'
services:
  prometheus:
    image: prom/prometheus
    ports:
      - "9090:9090"
    volumes:
      - ./prometheus.yml:/etc/prometheus/prometheus.yml
  
  grafana:
    image: grafana/grafana
    ports:
      - "3000:3000"
    environment:
      - GF_SECURITY_ADMIN_PASSWORD=admin
```

```yaml
# prometheus.yml
global:
  scrape_interval: 15s

scrape_configs:
  - job_name: 'autosu-studio'
    static_configs:
      - targets: ['157.85.107.40:9090']
    metrics_path: '/metrics'
```

### AutoSu Studio Prometheus export (TODO)

Add to FastAPI:

```python
from prometheus_client import Counter, Histogram, generate_latest

REQUEST_COUNT = Counter('http_requests_total', 'Total HTTP requests', ['method', 'endpoint', 'status'])
REQUEST_LATENCY = Histogram('http_request_duration_seconds', 'Request latency', ['endpoint'])

@app.middleware("http")
async def metrics_middleware(request: Request, call_next):
    start = time.time()
    response = await call_next(request)
    duration = time.time() - start
    
    REQUEST_COUNT.labels(
        method=request.method,
        endpoint=request.url.path,
        status=response.status_code,
    ).inc()
    
    REQUEST_LATENCY.labels(endpoint=request.url.path).observe(duration)
    
    return response

@app.get("/metrics")
async def metrics():
    return Response(generate_latest(), media_type="text/plain")
```

### Metrics to export

```python
# Counters
http_requests_total{method, endpoint, status}
jobs_submitted_total{model_name}
jobs_completed_total{model_name, status}
spellfix_requests_total{result}

# Gauges
vram_used_mb
vram_total_mb
queue_pending
queue_running
users_total
users_active_24h

# Histograms
http_request_duration_seconds{endpoint}
job_duration_seconds{model_name}
asr_duration_seconds{model_name}
ffmpeg_duration_seconds{template_id}
```

---

## Related Documents

- **[RUNBOOK.md](../RUNBOOK.md)** — day-to-day ops
- **[PERFORMANCE.md](PERFORMANCE.md)** — benchmarks
- **[CAPACITY_PLANNING.md](CAPACITY_PLANNING.md)** — scaling
- **[LOAD_TESTING.md](LOAD_TESTING.md)** — capacity tests
- **[TROUBLESHOOTING.md](../TROUBLESHOOTING.md)** — when things go wrong
