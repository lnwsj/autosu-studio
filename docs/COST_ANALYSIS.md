# 💰 Cost Analysis

> **Audience:** Project owner, finance, anyone planning budget.
> **Last updated:** 2026-08-05

---

## 📋 Table of Contents

1. [Current Monthly Cost](#current-monthly-cost)
2. [Cost Breakdown](#cost-breakdown)
3. [Cost per Job](#cost-per-job)
4. [Scaling Costs](#scaling-costs)
5. [Cost Optimization](#cost-optimization)
6. [Break-even Analysis](#break-even-analysis)
7. [Future Projections](#future-projections)
8. [Comparison with Cloud](#comparison-with-cloud)

---

## Current Monthly Cost

### Direct infrastructure

| Item | Cost (USD/month) | Notes |
|---|---|---|
| **VPS 157.85.107.40** | $50 | RTX 3050 6GB, 32 cores, 15GB RAM |
| **MySQL host 62.84.178.0** | $0 (shared) | Shared with subcut |
| **Domain `freesub.cutdee.com`** | $1 | Annual $12, amortized |
| **Let's Encrypt SSL** | $0 | Free |
| **M3 API (LLM)** | $5 | ~1000 spellfix calls/month |
| **HuggingFace (model download)** | $0 | Free tier, public models |
| **Total** | **~$56/month** | |

### Indirect (user's time)

| Item | Hours/month | Cost (at $50/hr) |
|---|---|---|
| Maintenance | 4 | $200 |
| Feature dev | 20 | $1,000 |
| Support | 2 | $100 |
| **Total** | **26 hrs** | **$1,300** |

> **Note:** This is a single-developer project, so "indirect" cost is the dev's opportunity cost.

### Total true cost: **~$1,356/month**

Or **~$16,272/year**

---

## Cost Breakdown

### Per-component

```
VPS          $50  (37%)  ████████
Dev time     $1,300 (96%) ████████████████████████
API calls    $5   (0.4%)  █
Domain       $1   (0.1%)  ▏
```

Without dev time: **$56/month** is the "infrastructure" cost.

---

## Cost per Job

### Assumptions

- VPS: $50/month
- 1,000 jobs/month (typical workload)
- M3 API: $0.005/job (24 cues, 1 batch)
- 0% storage growth (users clean up after 30 days)

### Per-job cost

| Item | Cost/job | Notes |
|---|---|---|
| VPS (amortized) | $0.050 | $50 / 1,000 jobs |
| M3 API (spellfix) | $0.005 | Optional, can disable |
| MySQL (amortized) | $0.001 | Shared, ~$0 |
| **Total per job** | **$0.056** | |

### At different scales

| Jobs/month | Cost/job | Total cost | Notes |
|---|---|---|---|
| 100 | $0.500 | $50 | Dev time dominates |
| 500 | $0.100 | $50 | |
| 1,000 | $0.050 | $50 | Sweet spot |
| 5,000 | $0.010 | $50 | At this point, scale up VPS |
| 10,000 | $0.005 | $50 | Need bigger VPS ($150) → $0.015/job |
| 50,000 | $0.003 | $150 | Need dedicated GPU ($500) → $0.010/job |

> **Insight:** VPS cost is fixed, so per-job cost drops with volume. At 1,000+ jobs/month, the per-job cost is dominated by the M3 API (optional).

---

## Scaling Costs

### Vertical scale (bigger VPS)

| Scenario | VPS tier | Cost/month | Jobs/hour | Cost/job |
|---|---|---|---|---|
| **Current** | RTX 3050 6GB | $50 | 5-10 | $0.05 |
| **2x concurrency** | RTX 4060 Ti 16GB | $80 | 10-20 | $0.03 |
| **3-4x concurrency** | RTX A4000 16GB | $150 | 20-40 | $0.015 |
| **5-8x concurrency** | RTX A5000 24GB | $250 | 40-80 | $0.008 |
| **Production** | 2x A4000 + LB | $400 | 100+ | $0.005 |

### Horizontal scale (multiple VPS + LB)

| Scenario | Setup | Cost/month | Jobs/hour |
|---|---|---|---|
| **2 VPS** | 2x current | $100 | 10-20 |
| **3 VPS + HA** | 3x + Cloudflare LB | $200 | 30+ |
| **5 VPS + DB replica** | Production HA | $500 | 100+ |

### Add-ons (optional)

| Add-on | Cost/month | When to add |
|---|---|---|
| **Cloudflare Pro** | $20 | Need WebSocket + DDoS |
| **S3 / Backblaze B2 (1 TB)** | $5 | Need offsite backup |
| **Email service (SendGrid)** | $15 | Need email notifications |
| **Monitoring (Datadog)** | $30 | Need alerting |
| **Sentry (error tracking)** | $26 | Need error aggregation |

---

## Cost Optimization

### Immediate (no code change)

1. **Disable spellfix by default** — saves $0.005/job (M3 API)
2. **Use smaller model** — Pathumma medium (1.4 GB) instead of large (2.3 GB)
3. **Auto-cleanup old jobs** — keep disk small, avoid scaling storage
4. **Compress outputs** — h264 high efficiency (smaller files, same quality)

### Short-term (1-2 weeks)

1. **Connection pooling** — reduce MySQL connection overhead
2. **Cache static files longer** — less bandwidth
3. **Optimize ffmpeg** — `libx264 fast` preset instead of `medium` (40% faster, 5% larger)
4. **CDN for static** — Cloudflare free tier

### Medium-term (1-2 months)

1. **PWA + offline** — reduce server load
2. **Model quantization** — INT8 Pathumma (50% smaller, slight accuracy loss)
3. **Batch processing** — group small jobs (5 jobs in 1 video)
4. **API rate limits** — prevent abuse

### Long-term (3+ months)

1. **Migrate to A4000** — 2x concurrency, lower per-job cost
2. **Add paid tier** — monetize heavy users
3. **Self-host LLM** — Llama 3 8B on own GPU (no M3 cost)
4. **Multi-tenant** — share with subcut (already doing)

---

## Break-even Analysis

### If we charge users

**Assumptions:**
- $5/month subscription (creator tier)
- 50% margin (rest is cost + profit)
- 5,000 paying users = $25,000 MRR

| Cost item | Monthly | % of revenue |
|---|---|---|
| Infrastructure | $400 | 1.6% |
| Dev time | $1,300 | 5.2% |
| Support | $500 | 2.0% |
| Marketing | $5,000 | 20% |
| Misc | $300 | 1.2% |
| **Total cost** | **$7,500** | **30%** |
| **Net profit** | **$17,500** | **70%** |

### Break-even users

At $5/month subscription:

```
Break-even users = Total cost / ARPU
                = $7,500 / $5
                = 1,500 paying users
```

So we need 1,500 paying users to break even. With 5% conversion from free → paid, that's 30,000 free users.

---

## Future Projections

### 6 months (Dec 2026)

- 10,000 registered users
- 500 paying users ($2,500 MRR)
- 5,000 jobs/month
- Cost: $300/month
- Team: 2 devs

### 12 months (Jun 2027)

- 50,000 users
- 2,000 paying ($10,000 MRR)
- 20,000 jobs/month
- Cost: $1,500/month
- Team: 2 devs + 1 ops

### 24 months (Jun 2028)

- 200,000 users
- 8,000 paying ($40,000 MRR)
- 100,000 jobs/month
- Cost: $5,000/month
- Team: 3 devs + 2 ops

---

## Comparison with Cloud

### AWS equivalent

| Service | AWS | Our VPS | Saving |
|---|---|---|---|
| **GPU instance (g4dn.xlarge)** | $400/month | $50 (current) | $350 |
| **RDS MySQL (db.t3.medium)** | $80/month | $0 (shared) | $80 |
| **S3 (1 TB)** | $25/month | $0 (local) | $25 |
| **CloudFront (1 TB egress)** | $90/month | $0 | $90 |
| **Route 53** | $1/month | $0 (Cloudflare) | $1 |
| **CloudWatch** | $30/month | $0 (cron) | $30 |
| **Total** | **$626/month** | **$50/month** | **$576** |

**Saves 92%** vs AWS equivalent.

### Trade-offs

| Trade-off | VPS (ours) | AWS |
|---|---|---|
| **Cost** | 92% cheaper | $$$$ |
| **HA** | Single point of failure | Multi-AZ |
| **Auto-scaling** | Manual | Automatic |
| **Managed services** | DIY (MySQL, S3, etc.) | Fully managed |
| **Geographic reach** | 1 region | 30+ regions |
| **Compliance** | DIY | SOC2, HIPAA, etc. |

> **Verdict:** VPS wins for our scale (< 100K users). When we hit 100K+ users, AWS becomes viable (cost is amortized over more users).

---

## Related Documents

- **DEPLOYMENT_TOPOLOGY.md** — current setup
- **CAPACITY_PLANNING.md** — when to scale
- **PERFORMANCE.md** — benchmarks
- **RUNBOOK.md** — day-to-day ops
