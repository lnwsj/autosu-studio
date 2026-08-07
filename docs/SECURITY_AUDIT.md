# 🔒 Security Audit

> **Audience:** Security reviewers, project owner, anyone responsible for data safety.
> **Last updated:** 2026-08-05
>
> ⚠️ **LEGACY DOC — describes v1.x `freesub.cutdee.com` threat model**
> with guest/gallery enabled and MySQL at `62.84.178.0`.
> The v2.0.0 `aisub.cutdee.com` deployment has different controls:
> - **Fail-closed production validator** ([`app/config.py:198-231`](app/config.py)) refuses to start on weak `AUTH_SECRET`, wildcard CORS, wildcard trusted hosts, or any of `guest/gallery/webhooks/realtime_enabled=true`.
> - **SQLite WAL** at `/var/lib/aisub-studio/autosu.db` (no shared MySQL host).
> - **Separate systemd unit** (`aisub-studio.service`) with `ProtectSystem=strict`, `ProtectHome=true`, `NoNewPrivileges=true`, `CapabilityBoundingSet=` (no caps), `ReadWritePaths=/var/lib/aisub-studio /var/cache/aisub-studio`.
> - **Nginx edge rate limiting** ([`deploy/nginx/aisub.cutdee.com.conf`](deploy/nginx/aisub.cutdee.com.conf)) — `aisub_auth:20r/m`, `aisub_work:5r/s`.
> - **Strict CSP** + HSTS + X-Frame-Options + Permissions-Policy (see [`app/main.py:169-192`](app/main.py)).
> - **Production validator** ([`Settings.validate_runtime_security`](app/config.py)) — module-import-time check, runs before app starts.
> See [`docs/adr/013-aisub-isolated-rebuild.md`](adr/013-aisub-isolated-rebuild.md)
> for the full architectural decision record.

---

## 📋 Table of Contents

1. [Security Posture](#security-posture)
2. [Threat Model](#threat-model)
3. [Past Findings](#past-findings)
4. [Authentication](#authentication)
5. [Authorization](#authorization)
6. [Input Validation](#input-validation)
7. [Data Protection](#data-protection)
8. [Network Security](#network-security)
9. [Dependencies](#dependencies)
10. [Operational Security](#operational-security)
11. [Compliance](#compliance)
12. [Recommendations](#recommendations)

---

## Security Posture

### Current state: **Medium-Low risk**

Single-developer project, not enterprise, but follows good practices:

✅ **Done well:**
- bcrypt password hashing
- JWT with refresh tokens
- HTTPS only (Let's Encrypt)
- SSH key-only auth (recommended)
- fail2ban enabled
- .env gitignored
- Input validation (Pydantic)
- SQL parameterization (no injection)
- Auth required on all sensitive endpoints

⚠️ **Could improve:**
- No rate limiting (TODO Sprint 5)
- No WAF / DDoS protection beyond fail2ban
- No security audit logging
- No anomaly detection
- Single-region (no geo-redundancy)
- No bug bounty program

---

## Threat Model

### What we protect

| Asset | Sensitivity | Protection |
|---|---|---|
| **User passwords** | Critical | bcrypt (12 rounds) |
| **API tokens (PAT)** | Critical | SHA-256 hashed, prefix-only display |
| **JWT secrets** | Critical | 64-char random, env-only |
| **M3 API key** | Critical | env-only, never logged |
| **User videos** | Medium | Auth required, private by default |
| **DB password** | Critical | env-only, never logged |
| **SSH access** | High | fail2ban, key-only |
| **Server itself** | High | firewall, systemd hardening |

### Threat actors

1. **Opportunistic attacker** (most common) — scans for known CVEs
2. **Credential brute-forcer** — tries common passwords
3. **API abuser** — sends high-volume requests
4. **Insider** (low risk) — single dev, no employees
5. **Nation state** (very low risk) — not a target

### Attack vectors

- SQL injection → **mitigated** (parameterized queries)
- XSS → **mitigated** (no innerHTML, CSP header)
- CSRF → **partial** (Bearer auth, not cookie-based)
- Brute force → **mitigated** (fail2ban, bcrypt)
- File upload exploit → **mitigated** (size limit, type check)
- Path traversal → **mitigated** (UUID for paths)
- SSRF → **low risk** (M3 API is fixed endpoint)
- DoS → **partial** (no rate limit yet)

---

## Past Findings

### Pre-launch audit (2026-08-04)

| # | Issue | Severity | Status |
|---|---|---|---|
| 1 | Password stored in plaintext (v3) | Critical | Fixed (bcrypt) |
| 2 | No HTTPS | High | Fixed (Let's Encrypt) |
| 3 | SQL injection in user lookup (v3) | Critical | Fixed (parameterized) |
| 4 | File upload no size limit | Medium | Fixed (500 MB max) |
| 5 | No CORS restriction | Low | Fixed (same-origin) |
| 6 | Verbose error messages leak info | Low | Fixed (sanitized) |
| 7 | No rate limit on login | Medium | TODO (Sprint 5) |
| 8 | JWT secret in source code (v3) | High | Fixed (env-only) |

### Post-launch audit (2026-08-05)

No new issues found. See [INCIDENTS.md](INCIDENTS.md) for operational issues.

---

## Authentication

### Password storage

```python
# app/services/auth_service.py
from passlib.hash import bcrypt

def hash_password(password: str) -> str:
    return bcrypt.hash(password)

def verify_password(password: str, hash: str) -> bool:
    return bcrypt.verify(password, hash)
```

**Strengths:**
- bcrypt (12 rounds) — slow by design, brute-force resistant
- Salt included automatically
- Constant-time comparison

**Weaknesses:**
- No password complexity requirements (TODO)
- No password rotation policy
- No "have I been pwned" check

### JWT

```python
# app/services/auth_service.py
import jwt

def create_access_token(user_id: int) -> str:
    payload = {
        "sub": str(user_id),
        "type": "access",
        "exp": datetime.now() + timedelta(seconds=900),  # 15 min
        "iat": datetime.now(),
    }
    return jwt.encode(payload, APP_AUTH_SECRET, algorithm="HS256")
```

**Strengths:**
- Short TTL (15 min) — limits damage if leaked
- Separate refresh token (30 days)
- Refresh tokens stored in DB (revocable)
- HS256 algorithm (fast, secure)

**Weaknesses:**
- No JWT key rotation (TODO)
- No "audience" claim (could be reused for other apps)
- HS256 vs RS256 (single secret vs public/private)

### Personal Access Tokens (PAT)

```python
# app/routers/api_tokens.py
def create_pat(user_id: int, name: str) -> tuple[str, str]:
    # Generate: pat_<32-char-hex>
    token = "pat_" + secrets.token_hex(16)
    
    # Store: SHA-256(token), display only first 12 chars
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    token_prefix = token[:12]  # "pat_abc12345"
    
    db.execute("INSERT INTO api_tokens ...", (user_id, name, token_hash, token_prefix))
    
    return token, token_prefix  # Return raw token ONLY at creation
```

**Strengths:**
- SHA-256 hashed (can't reverse)
- Only shown once (at creation)
- Prefix-only display (e.g., `pat_abc12345`)

**Weaknesses:**
- No expiration (TODO: add optional expiry)
- No scopes (all-or-nothing)

---

## Authorization

### Pattern

```python
# app/routers/jobs.py
@router.get("/{job_id}")
async def get_job(
    job_id: str,
    user: dict = Depends(get_current_user),  # 1. Verify token
):
    job = db.query_one("SELECT * FROM jobs WHERE id = ?", (job_id,))
    
    # 2. Verify ownership
    if int(job["user_id"]) != int(user["id"]) and user["role"] != "admin":
        raise HTTPException(403, "Forbidden")
    
    return job
```

**Strengths:**
- Every sensitive endpoint requires `get_current_user`
- Ownership check on every resource access
- Admin role for elevated permissions

**Weaknesses:**
- No row-level security in DB (only in app)
- No group/team permissions (single user only)

### Public endpoints

- `GET /healthz` — no auth (intentional)
- `GET /api/gallery` — no auth, only public jobs
- `POST /api/auth/register` — no auth (signup)
- `POST /api/auth/login` — no auth (login)
- `POST /api/auth/guest` — no auth (guest mode)
- `GET /manual/`, `GET /proposal/` — no auth (static)

**Risk:** Brute force on `/api/auth/login` and `/api/auth/register`.

**Mitigation:** fail2ban (SSH), but not yet on HTTP. TODO: nginx rate limit.

---

## Input Validation

### Pydantic models

```python
# app/models/job.py
class JobCreate(BaseModel):
    settings: dict
    
    @validator("settings")
    def validate_settings(cls, v):
        if "model_name" not in v:
            raise ValueError("model_name required")
        if v["model_name"] not in ASR_MODELS_SET:
            raise ValueError(f"unknown model: {v['model_name']}")
        # ... more validation
        return v
```

**Strengths:**
- All input goes through Pydantic
- Custom validators for business rules
- 422 error on invalid (no crash)

### File uploads

```python
# app/routers/uploads.py
@router.post("/chunk/{upload_id}")
async def upload_chunk(
    upload_id: str,
    chunk: UploadFile = File(...),
    user: dict = Depends(get_current_user),
):
    # Size limit (set by nginx client_max_body_size)
    # Type check (filename extension)
    if not chunk.filename.endswith(('.mp4', '.mov', '.avi', '.mkv', '.webm')):
        raise HTTPException(400, "Invalid file type")
    
    # Save to disk
    # ...
```

**Strengths:**
- File type validation
- Size limit (nginx)
- No execution of uploaded files

**Weaknesses:**
- Don't actually check magic bytes (could rename .exe to .mp4)
- No virus scan (TODO: ClamAV integration)

### Path traversal

```python
# All paths use UUIDs (not user input)
job_id = str(uuid.uuid4())  # "550e8400-e29b-41d4-a716-446655440000"
file_path = f"/opt/autosu-studio/data/uploads/{user_id}/{job_id}/original.mp4"
# user_id is from auth (int, validated)
# job_id is UUID (validated)
# No user input in path
```

✅ **No path traversal vulnerability**

---

## Data Protection

### At rest

| Data | Encrypted? | Why |
|---|---|---|
| User passwords | ✅ bcrypt | One-way hash |
| API tokens | ✅ SHA-256 | One-way hash |
| Refresh tokens | ✅ SHA-256 | One-way hash |
| User videos | ❌ Plain | On disk, not encrypted |
| DB data | ❌ Plain | MySQL not encrypted |
| .env | ⚠️ chmod 600 | File perms only |

**Risk:** If disk is stolen, videos and DB are readable.

**Mitigation (TODO):** Encrypt `/opt/autosu-studio/data` with LUKS or use encrypted FS.

### In transit

| Data | Encrypted? |
|---|---|
| Browser → Server | ✅ HTTPS (TLS 1.2+) |
| Server → MySQL | ❌ Plain TCP |
| Server → M3 API | ✅ HTTPS |
| Server → HF | ✅ HTTPS |

**Risk:** MySQL connection is unencrypted. If network is compromised, queries are visible.

**Mitigation (TODO):** Enable MySQL SSL.

### Backups

| Backup | Encrypted? |
|---|---|
| MySQL dump | ❌ Plain SQL (has user emails) |
| Files (videos) | ❌ Plain |
| .env backup | ⚠️ Optional gpg |

**Recommendation:** Encrypt backups before uploading to S3.

---

## Network Security

### Firewall (UFW)

```
Default: deny incoming
Allow:   SSH (22)
Allow:   HTTP (80, redirect to 443)
Allow:   HTTPS (443)
```

✅ **Good baseline**

### fail2ban

- Protects SSH from brute force
- 5 failed attempts → 1 hour ban
- Active jail: `sshd`

⚠️ **Missing:** fail2ban for HTTP (login, register endpoints)

### TLS

- Let's Encrypt cert (90-day, auto-renew)
- TLS 1.2+ (no TLS 1.0/1.1)
- Strong ciphers only
- HSTS header enabled

✅ **Good**

### Cloudflare

- DNS-only (not proxy)
- No DDoS protection beyond Cloudflare's free DNS
- No WAF

**Recommendation:** Enable Cloudflare proxy (orange cloud) for DDoS + WAF.

---

## Dependencies

### Current stack

```
fastapi==0.115.0
uvicorn[standard]==0.32.0
pydantic==2.9.0
sqlalchemy==2.0.0 (or raw sqlite3/pymysql)
pymysql==1.1.0
bcrypt==4.2.0
PyJWT==2.9.0
python-multipart==0.0.12
jinja2==3.1.0
httpx==0.28.0
openai-whisper==20231117
transformers==4.50.0
torch==2.5.0
soundfile==0.12.1
pythainlp==5.0.4
ffmpeg-python==0.2.0
```

### Vulnerability scanning

```bash
# Install safety
pip install safety

# Scan
safety check
```

**Status:** All dependencies are recent (2024+). No known critical CVEs.

### Auto-update strategy

- **Patch updates:** Weekly (every Sunday 2 AM)
- **Minor updates:** Monthly (review + test)
- **Major updates:** Quarterly (full testing)

```bash
# Update strategy
pip list --outdated
pip install --upgrade <package>
# Test
python main.py  # verify starts
# Run smoke test
```

### Known acceptable risks

- `pymysql` — pure Python, slower but no CVEs
- `openai-whisper` — old, but pinned
- `pythainlp` — many transitive deps, but trusted (NECTEC)

---

## Operational Security

### SSH

```bash
# Disable password auth (key-only)
sudo nano /etc/ssh/sshd_config
# PasswordAuthentication no

# Restart
sudo systemctl restart sshd
```

**Status:** ⚠️ Currently password auth enabled (for handoff). TODO: switch to key-only after handoff.

### Secrets

- ✅ .env in .gitignore
- ✅ .env chmod 600
- ✅ No secrets in code
- ✅ No secrets in logs
- ⚠️ Secrets in README.md (private repo only — authorized by user)

**Recommendation:** Move secrets out of README, use sealed-secrets or external secrets manager.

### Logging

- All requests logged in journald
- No passwords/tokens logged
- No API keys logged

✅ **Good** (but should add structured logging for audit)

### Monitoring

- 5-min cron checks service
- Manual `nvidia-smi`, `df -h`, `journalctl` checks
- No alerting (TODO: Slack/email on errors)

### Backups

- Daily MySQL dump (cron 3 AM)
- Files not backed up (TODO)
- Offsite not configured (TODO)

---

## Compliance

### GDPR (EU)

**Applies if:** EU users
**Current:** Likely no EU users (Thai-focused)

**If EU users:**
- Right to be forgotten (DELETE user → cascade delete jobs)
- Data export (download all user data)
- Privacy policy (TODO)

### PDPA (Thailand)

**Applies if:** Thai users (yes)
**Current:** Compliant by default (Thai PDPA is less strict than GDPR)

**Requirements:**
- Consent for data collection (signup checkbox)
- Purpose limitation (use for subtitle only)
- Data minimization (only collect what's needed)
- Storage limitation (auto-delete after 30/90 days)
- Privacy policy (TODO: write)

### HIPAA

**Not applicable** — not handling health data

### SOC 2

**Not applicable** — not enterprise SaaS

---

## Recommendations

### High priority (this quarter)

1. **Rate limiting on /api/auth/login and /api/auth/register**
   - Use nginx `limit_req_zone`
   - 5 requests per minute per IP
   
2. **Enable Cloudflare proxy** (orange cloud)
   - Free DDoS protection
   - Free WAF
   
3. **Encrypt /opt/autosu-studio/data**
   - LUKS on disk
   - Or use encrypted FS (ZFS, BTRFS)
   
4. **MySQL SSL**
   - Enable `require_secure_transport=ON`
   - Use SSL connection in PyMySQL

5. **Disable SSH password auth**
   - Switch to key-only
   - Add team member public keys to authorized_keys

### Medium priority (this year)

6. **Security audit logging**
   - Log all auth events
   - Log all admin actions
   - Store in separate audit_log table

7. **Anomaly detection**
   - Alert on unusual job patterns
   - Alert on failed login bursts
   - Alert on data exfiltration patterns

8. **Backup encryption**
   - GPG-encrypt MySQL dumps before upload
   - Encrypt file backups

9. **Privacy policy + ToS**
   - Publish at /privacy and /tos
   - Thai and English versions

10. **Bug bounty program** (optional)
    - Start with $100-500 per finding
    - HackerOne or self-hosted

### Low priority (nice to have)

11. **MFA for user accounts**
    - TOTP (Google Authenticator)
    - Backup codes
    
12. **JWT key rotation**
    - Rotate every 90 days
    - Support old + new during transition
    
13. **Content Security Policy**
    - Strict CSP header
    - Report-only mode first
    
14. **Subresource Integrity (SRI)**
    - Hash static files
    - Reject modified files
    
15. **DDoS simulation**
    - Use `slowloris` or `hping3` to test
    - Verify Cloudflare protection

---

## Related Documents

- **[SECURITY.md](../SECURITY.md)** — secrets handling
- **[TROUBLESHOOTING.md](../TROUBLESHOOTING.md)** — security incidents
- **[INCIDENTS.md](INCIDENTS.md)** — past incidents
- **[DEPLOYMENT_TOPOLOGY.md](DEPLOYMENT_TOPOLOGY.md)** — network
- **[COMPLIANCE.md](COMPLIANCE.md)** — GDPR, PDPA
