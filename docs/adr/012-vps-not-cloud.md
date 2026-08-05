# ADR-012: Single VPS Deploy (Not AWS/GCP)

## Status
Accepted

## Date
2026-08-04

## Context
Need to pick a deploy target. Options:
- **Single VPS** (current — 157.85.107.40)
- **AWS** (EC2, ECS, Lambda, RDS)
- **GCP** (Compute Engine, Cloud Run, Cloud SQL)
- **PaaS** (Render, Railway, Fly.io)
- **On-prem** (own hardware)

**Constraints:**
- Single developer
- Tight budget
- Need GPU (for ASR)
- Need to share MySQL with other tools (62.84.178.0)

## Decision
**Single VPS** (`157.85.107.40`, RTX 3050 6GB, 32 cores, 15GB RAM) with nginx + systemd + certbot.

## Consequences
### Positive
- **Cheap** — ~$50/month vs $200+ for cloud GPU
- **Full control** — root, no quotas
- **GPU available** — RTX 3050 for ASR
- **Shared MySQL** — same host as subcut, lower latency
- **Single ops model** — systemd, not 5 services
- **Predictable** — no surprise costs

### Negative
- **No auto-scaling** — fixed capacity
- **Single point of failure** — if host down, app down
- **Manual ops** — no managed services (DB backup, monitoring)
- **Limited redundancy** — no multi-AZ
- **Geographic latency** — depends on user location

### Neutral
- nginx + Let's Encrypt for SSL
- systemd for service management
- 5-min cron for monitoring
- User owns the machine, can reboot anytime

## Alternatives Considered
### AWS EC2 (g4dn.xlarge)
- Pro: managed, auto-scaling, multi-AZ
- Con: $400/month for GPU instance, more complex
- Why rejected: too expensive for our scale

### GCP Cloud Run
- Pro: serverless, scales to 0
- Con: no GPU, cold starts, vendor lock-in
- Why rejected: no GPU = can't run ASR

### Render / Railway
- Pro: easy deploy, free tier
- Con: no GPU on free tier, $50+ for GPU
- Why rejected: not cost-effective

### Multiple VPS + load balancer
- Pro: HA, can scale
- Con: 2-3x cost, more ops complexity
- Why rejected: not needed at current scale

## Notes
- VPS: 157.85.107.40, user `sj88`, 32 cores, 15 GB RAM, RTX 3050 6GB
- Service: `autosu-studio.service` (systemd, auto-restart)
- nginx: SSL termination, /manual/, /proposal/ static
- Backup: cron 3 AM, MySQL dump to local + remote
- See [DEPLOYMENT_TOPOLOGY.md](../DEPLOYMENT_TOPOLOGY.md) for network diagram
- See [RUNBOOK.md](../../RUNBOOK.md) for ops
- See [BACKUP_RESTORE.md](../BACKUP_RESTORE.md) for DR

## Future (Sprint 5+)

If we hit 100+ concurrent users:
- Move to larger VPS (or 2 VPS with shared DB)
- Or move to AWS g4dn.xlarge + RDS (~$500/month)
- Or add Cloudflare in front (already done for DNS)
