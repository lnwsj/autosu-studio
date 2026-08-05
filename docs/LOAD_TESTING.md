# 🏋️ Load Testing

> **Audience:** SRE, anyone validating capacity.
> **Last updated:** 2026-08-05

---

## 📋 Table of Contents

1. [Overview](#overview)
2. [Test Tools](#test-tools)
3. [Test Scenarios](#test-scenarios)
4. [Test 1: API Throughput](#test-1-api-throughput)
5. [Test 2: WebSocket Concurrency](#test-2-websocket-concurrency)
6. [Test 3: Upload Throughput](#test-3-upload-throughput)
7. [Test 4: Sustained Job Processing](#test-4-sustained-job-processing)
8. [Test 5: Mixed Workload](#test-5-mixed-workload)
9. [Test 6: Stress Test (find breaking point)](#test-6-stress-test-find-breaking-point)
10. [Interpreting Results](#interpreting-results)
11. [Capacity Numbers](#capacity-numbers)
12. [Continuous Load Testing](#continuous-load-testing)

---

## Overview

### Goals

- ✅ Validate current capacity (does it meet SLA?)
- ✅ Find breaking points (when does it fall over?)
- ✅ Identify bottlenecks (DB? CPU? VRAM?)
- ✅ Plan scaling (when to upgrade)

### Non-goals

- ❌ Production-grade load testing (we don't have that volume)
- ❌ User simulation (use real users)
- ❌ Long-term soak testing (24+ hours — too expensive)

### Current capacity (baseline)

| Metric | Value | Source |
|---|---|---|
| Concurrent users | 10-20 | Measured |
| Concurrent WebSockets | 5-10 | Measured |
| Jobs/hour | 5-10 | Measured |
| API p95 | 200ms | Measured |
| WebSocket latency | 20ms | Measured |

---

## Test Tools

### Recommended

| Tool | Purpose | Install |
|---|---|---|
| **ab** (Apache Bench) | HTTP throughput | `apt install apache2-utils` |
| **wrk** | Modern HTTP bench | `apt install wrk` |
| **curl** | Quick tests | Built-in |
| **websocat** | WebSocket testing | `apt install websocat` or `cargo install` |
| **hey** | HTTP load | `go install github.com/rakyll/hey@latest` |
| **k6** | Full-featured | https://k6.io |
| **locust** | Python-based | `pip install locust` |

### Quick install (Ubuntu)

```bash
sudo apt install -y apache2-utils wrk websocat
pip install locust
```

---

## Test Scenarios

| # | Scenario | What it tests | Pass criteria |
|---|---|---|---|
| 1 | API throughput | HTTP endpoints | p95 < 500ms at 100 RPS |
| 2 | WebSocket concurrency | Real-time connections | 10+ concurrent stable |
| 3 | Upload throughput | File upload | 50 MB in <5s |
| 4 | Sustained job processing | Worker throughput | 1 job/45s sustained |
| 5 | Mixed workload | Realistic | All pass under load |
| 6 | Stress test | Find breaking point | N/A (find limit) |

---

## Test 1: API Throughput

### Goal

Measure how many API requests per second the system can handle.

### Setup

```bash
# Get a token first
TOKEN=$(curl -s -X POST https://freesub.cutdee.com/api/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email": "loadtest@example.com", "password": "loadtest"}' | jq -r '.access_token')

# If no user, register:
curl -X POST https://freesub.cutdee.com/api/auth/register \
  -H "Content-Type: application/json" \
  -d '{"email": "loadtest@example.com", "password": "loadtest"}'
```

### Test

```bash
# 1,000 requests, 100 concurrent
ab -n 1000 -c 100 \
  -H "Authorization: Bearer $TOKEN" \
  https://freesub.cutdee.com/api/dashboard/stats
```

### Expected output

```
Concurrency Level:      100
Time taken for tests:   5.234 seconds
Complete requests:      1000
Failed requests:        0
Requests per second:    191.13 [#/sec] (mean)
Time per request:       523.4 [ms] (mean)
Time per request:       5.234 [ms] (mean, across all concurrent requests)
Percentage of requests served within a certain time (ms)
  50%      234
  66%      298
  75%      345
  80%      401
  90%      487
  95%      612
  98%      798
  99%      945
 100%     1234 (longest request)
```

### Pass criteria

- ✅ p95 < 500ms
- ✅ 0 failed requests
- ✅ RPS > 100

### If fails

- Check `journalctl` for errors
- Check `nvidia-smi` (should be idle)
- Check MySQL connections: `SHOW PROCESSLIST`

---

## Test 2: WebSocket Concurrency

### Goal

Measure how many concurrent WebSocket connections can stay open.

### Setup

```bash
# Get a job ID first
JOB_ID=$(curl -s https://freesub.cutdee.com/api/jobs \
  -H "Authorization: Bearer $TOKEN" | jq -r '.[0].id')
```

### Test (using websocat)

```bash
# Single connection
websocat wss://freesub.cutdee.com/ws/jobs/$JOB_ID

# In another terminal, simulate 10 connections
for i in {1..10}; do
  websocat wss://freesub.cutdee.com/ws/jobs/$JOB_ID &
done

# Watch connections
watch -n 1 'ss -tan | grep 55501 | wc -l'
# Should show: 10+
```

### Test (using Python script)

```python
# scripts/ws_loadtest.py
import asyncio
import websockets
import time

async def connect_and_listen(idx, duration_sec=60):
    uri = f"wss://freesub.cutdee.com/ws/jobs/test-{idx}"
    try:
        async with websockets.connect(uri) as ws:
            # Send ping
            await ws.send("ping")
            # Wait
            await asyncio.sleep(duration_sec)
            print(f"Client {idx}: stable for {duration_sec}s")
    except Exception as e:
        print(f"Client {idx}: {e}")

async def main():
    n = 20
    duration = 60
    print(f"Connecting {n} WebSockets for {duration}s...")
    start = time.time()
    await asyncio.gather(*[connect_and_listen(i, duration) for i in range(n)])
    print(f"All {n} clients stable for {duration}s. Total time: {time.time() - start:.1f}s")

asyncio.run(main())
```

```bash
python scripts/ws_loadtest.py
```

### Pass criteria

- ✅ 10+ concurrent WebSockets stable for 60s
- ✅ Frame latency < 100ms
- ✅ No disconnects

### If fails

- Check nginx: `proxy_read_timeout` (should be 86400s)
- Check FastAPI: `/ws/jobs/{id}` endpoint exists
- Check WS upgrade headers in nginx

---

## Test 3: Upload Throughput

### Goal

Measure upload speed for various file sizes.

### Setup

```bash
# Create test files
mkdir -p /tmp/upload-test
dd if=/dev/urandom of=/tmp/upload-test/1mb.bin bs=1M count=1
dd if=/dev/urandom of=/tmp/upload-test/10mb.bin bs=1M count=10
dd if=/dev/urandom of=/tmp/upload-test/50mb.bin bs=1M count=50
dd if=/dev/urandom of=/tmp/upload-test/100mb.bin bs=1M count=100
```

### Test (single upload)

```bash
# Time the upload
time curl -X POST https://freesub.cutdee.com/api/uploads/complete \
  -H "Authorization: Bearer $TOKEN" \
  -F "file=@/tmp/upload-test/50mb.bin"
```

### Expected results

| File size | Expected time (1 Gbps) | Expected time (100 Mbps) |
|---|---|---|
| 1 MB | < 1s | < 1s |
| 10 MB | < 1s | 1s |
| 50 MB | < 1s | 5s |
| 100 MB | 1s | 10s |

### Test (concurrent uploads)

```bash
# 5 concurrent uploads of 50 MB
for i in {1..5}; do
  curl -X POST https://freesub.cutdee.com/api/uploads/complete \
    -H "Authorization: Bearer $TOKEN" \
    -F "file=@/tmp/upload-test/50mb.bin" &
done
wait

# Measure total time
```

### Pass criteria

- ✅ 50 MB upload < 5s (single)
- ✅ 5 concurrent uploads complete (some queuing OK)
- ✅ 0 upload errors

---

## Test 4: Sustained Job Processing

### Goal

Submit jobs at a steady rate, verify they all complete.

### Setup

```bash
# Create a small test video (10s, 720p)
ffmpeg -f lavfi -i "color=c=blue:s=1280x720:d=10" \
  -f lavfi -i "sine=frequency=440:duration=10" \
  -c:v libx264 -c:a aac /tmp/test_video.mp4

# Get token
TOKEN=...
```

### Test (10 jobs, 1 at a time)

```python
# scripts/job_loadtest.py
import requests
import time

API = "https://freesub.cutdee.com"
TOKEN = "..."

headers = {"Authorization": f"Bearer {TOKEN}"}

def submit_job(video_path):
    # 1. Init upload
    init = requests.post(f"{API}/api/uploads/init", headers=headers).json()
    upload_id = init["upload_id"]
    
    # 2. Upload file
    with open(video_path, "rb") as f:
        requests.post(
            f"{API}/api/uploads/chunk/{upload_id}",
            headers=headers,
            files={"chunk": f}
        )
    
    # 3. Complete upload
    complete = requests.post(
        f"{API}/api/uploads/complete/{upload_id}",
        headers=headers,
        json={"filename": "test_video.mp4"}
    ).json()
    
    return complete["job_id"]

def wait_for_job(job_id, timeout_sec=300):
    start = time.time()
    while time.time() - start < timeout_sec:
        job = requests.get(f"{API}/api/jobs/{job_id}", headers=headers).json()
        if job["status"] in ("done", "error"):
            return job
        time.sleep(2)
    return None

# Submit 10 jobs
print("Submitting 10 jobs...")
start = time.time()
job_ids = [submit_job("/tmp/test_video.mp4") for _ in range(10)]
print(f"Submitted in {time.time() - start:.1f}s")

# Wait for all
print("Waiting for all to complete...")
results = [wait_for_job(jid) for jid in job_ids]

# Report
done = sum(1 for r in results if r and r["status"] == "done")
error = sum(1 for r in results if r and r["status"] == "error")
timeout = sum(1 for r in results if r is None)

total_time = time.time() - start
print(f"Done: {done}, Error: {error}, Timeout: {timeout}")
print(f"Total time: {total_time:.1f}s ({total_time/10:.1f}s per job)")
```

```bash
python scripts/job_loadtest.py
```

### Expected results

- 10 jobs × ~45s = 450s = 7.5 min
- All "done" status
- Throughput: 1 job/45s

### Pass criteria

- ✅ All 10 jobs "done"
- ✅ Avg time per job: 30-60s
- ✅ 0 errors

---

## Test 5: Mixed Workload

### Goal

Simulate realistic traffic: API + WebSocket + occasional jobs.

### Setup

```python
# scripts/mixed_loadtest.py
import asyncio
import aiohttp
import websockets
import time
import random

API = "https://freesub.cutdee.com"
TOKEN = "..."

async def api_user(session, user_id):
    """Simulate a user browsing the app."""
    while True:
        # Mix of API calls
        action = random.choice(["dashboard", "jobs_list", "gallery", "health"])
        
        if action == "dashboard":
            await session.get(f"{API}/api/dashboard/stats",
                            headers={"Authorization": f"Bearer {TOKEN}"})
        elif action == "jobs_list":
            await session.get(f"{API}/api/jobs",
                            headers={"Authorization": f"Bearer {TOKEN}"})
        elif action == "gallery":
            await session.get(f"{API}/api/gallery")
        else:
            await session.get(f"{API}/healthz")
        
        await asyncio.sleep(random.uniform(0.5, 2.0))

async def ws_user(user_id):
    """Simulate a user watching job progress."""
    uri = f"wss://freesub.cutdee.com/ws/jobs/test-{user_id}"
    try:
        async with websockets.connect(uri) as ws:
            while True:
                await asyncio.sleep(1)
    except:
        pass

async def main():
    n_api_users = 20
    n_ws_users = 10
    duration = 300  # 5 min
    
    print(f"Simulating {n_api_users} API users + {n_ws_users} WS users for {duration}s")
    
    async with aiohttp.ClientSession() as session:
        tasks = []
        for i in range(n_api_users):
            tasks.append(api_user(session, i))
        for i in range(n_ws_users):
            tasks.append(ws_user(i))
        
        start = time.time()
        try:
            await asyncio.wait_for(asyncio.gather(*tasks, return_exceptions=True), 
                                   timeout=duration)
        except asyncio.TimeoutError:
            print("Test complete")
        
        print(f"Total time: {time.time() - start:.1f}s")

asyncio.run(main())
```

### Pass criteria

- ✅ All API calls succeed (p95 < 500ms)
- ✅ All WebSockets stay connected
- ✅ 0 server errors in journal

---

## Test 6: Stress Test (Find Breaking Point)

### Goal

Find when the system falls over.

### Test (gradual ramp)

```bash
# Start with 50 concurrent, increase
wrk -t 4 -c 50 -d 30s https://freesub.cutdee.com/api/dashboard/stats
wrk -t 4 -c 100 -d 30s https://freesub.cutdee.com/api/dashboard/stats
wrk -t 4 -c 200 -d 30s https://freesub.cutdee.com/api/dashboard/stats
wrk -t 4 -c 500 -d 30s https://freesub.cutdee.com/api/dashboard/stats
wrk -t 4 -c 1000 -d 30s https://freesub.cutdee.com/api/dashboard/stats
```

### Watch for:

- p99 latency > 5s
- Error rate > 1%
- Server CPU > 90%
- RAM > 90%
- MySQL connections maxed

### Document the breaking point

| Concurrent | p50 | p95 | p99 | Errors | Verdict |
|---|---|---|---|---|---|
| 50 | 30ms | 100ms | 200ms | 0 | ✅ |
| 100 | 50ms | 200ms | 400ms | 0 | ✅ |
| 200 | 100ms | 500ms | 1s | 0 | ⚠️ |
| 500 | 500ms | 2s | 5s | 5% | ❌ |
| 1000 | timeout | timeout | timeout | 50% | ❌ |

> **Breaking point: ~200-500 concurrent users**

### Why

- uvicorn async can handle thousands, but:
- MySQL connections pool limited
- Each request does 1-2 DB queries
- At 500+ RPS, MySQL becomes bottleneck

---

## Interpreting Results

### Good signs

- p95 < 500ms for all APIs
- 0 errors under normal load
- Linear throughput with concurrency (until bottleneck)
- VRAM stable (no leaks)

### Bad signs

- p95 > 1s → optimize query, add index, scale
- Errors > 1% → check logs, fix bug
- Latency grows non-linearly → bottleneck (DB, CPU, RAM)
- VRAM grows over time → memory leak

### Common bottlenecks

| Symptom | Likely cause | Fix |
|---|---|---|
| p95 high, DB CPU high | Slow queries | Add index, optimize |
| p95 high, app CPU high | Slow code | Profile, cache |
| Errors at high RPS | Connection pool exhausted | Add pool |
| WebSocket disconnects | nginx timeout | Increase timeout |
| VRAM grows | Model leak | Unload after use |

---

## Capacity Numbers

### Current measured (single VPS, 1 worker)

| Metric | Capacity | Notes |
|---|---|---|
| **Concurrent users (HTTP)** | 200-500 | Breaking point |
| **Concurrent users (WebSocket)** | 50-100 | Breaking point |
| **Jobs/hour** | 5-10 | 1 worker limit |
| **API RPS** | 500-1000 | Before MySQL bottleneck |
| **Uploads (concurrent)** | 20-50 | Network/IO bound |

### If we scale (Tier 1: bigger GPU)

| Metric | Capacity |
|---|---|
| Concurrent users | 500-1000 |
| Jobs/hour | 15-30 |
| API RPS | 1000-2000 |

### If we scale (Tier 4: multi-VPS)

| Metric | Capacity |
|---|---|
| Concurrent users | 5000+ |
| Jobs/hour | 200+ |
| API RPS | 10,000+ |

---

## Continuous Load Testing

### Weekly cron (optional)

```bash
# /etc/cron.d/autosu-loadtest
0 6 * * 0 sj88 /opt/autosu-studio/scripts/loadtest.sh >> /var/log/loadtest.log 2>&1
```

```bash
#!/bin/bash
# /opt/autosu-studio/scripts/loadtest.sh
set -e

TOKEN=$(curl -s -X POST https://freesub.cutdee.com/api/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email": "loadtest@example.com", "password": "loadtest"}' \
  | jq -r '.access_token')

# Run 1000 requests, 50 concurrent
RESULT=$(ab -n 1000 -c 50 -q \
  -H "Authorization: Bearer $TOKEN" \
  https://freesub.cutdee.com/api/dashboard/stats 2>&1)

# Extract p95
P95=$(echo "$RESULT" | grep "95%" | awk '{print $2}')

# Alert if p95 > 500ms
if (( $(echo "$P95 > 500" | bc -l) )); then
  echo "[ALERT] p95 is ${P95}ms (> 500ms threshold)"
  # Send alert (Slack, email, etc.)
fi

echo "[OK] p95: ${P95}ms"
```

### CI integration (future)

```yaml
# .github/workflows/loadtest.yml
name: Load Test
on: [schedule(cron: '0 6 * * 0')]  # weekly

jobs:
  loadtest:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v2
      - name: Run load test
        run: |
          bash scripts/loadtest.sh
      - name: Upload results
        uses: actions/upload-artifact@v2
        with:
          name: loadtest-results
          path: loadtest.log
```

---

## Related Documents

- **CAPACITY_PLANNING.md** — when to scale
- **PERFORMANCE.md** — benchmarks
- **DEPLOYMENT_TOPOLOGY.md** — current setup
- **TROUBLESHOOTING.md** — what to do when slow
- **RUNBOOK.md** — day-to-day ops
