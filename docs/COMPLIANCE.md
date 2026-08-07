# 📋 Compliance Guide

> **Audience:** Project owner, legal, anyone responsible for regulatory compliance.
> **Last updated:** 2026-08-05

---

## 📋 Table of Contents

1. [Overview](#overview)
2. [Applicable Regulations](#applicable-regulations)
3. [Thailand PDPA](#thailand-pdpa)
4. [GDPR (EU)](#gdpr-eu)
5. [Data We Collect](#data-we-collect)
6. [Data We Process](#data-we-process)
7. [Data Retention](#data-retention)
8. [User Rights](#user-rights)
9. [Privacy Policy](#privacy-policy)
10. [Terms of Service](#terms-of-service)
11. [Cookie Policy](#cookie-policy)
12. [Data Processing Agreement](#data-processing-agreement)
13. [Compliance Checklist](#compliance-checklist)
14. [Future Regulations](#future-regulations)

---

## Overview

### Current status

✅ **Mostly compliant** with Thailand PDPA (Personal Data Protection Act B.E. 2562)
⚠️ **Partial GDPR** compliance (likely no EU users, but ready if needed)
❌ **No formal privacy policy** published yet (TODO)

### Quick summary

| Regulation | Applies? | Status | Effort to comply |
|---|---|---|---|
| **Thailand PDPA** | ✅ Yes | Mostly compliant | Low (publish policy) |
| **GDPR** | ⚠️ If EU users | Partial | Medium (add features) |
| **CCPA (California)** | ⚠️ If CA users | Partial | Low (similar to GDPR) |
| **HIPAA** | ❌ No | N/A | N/A |
| **SOC 2** | ❌ No | N/A | N/A |

---

## Applicable Regulations

### Thailand PDPA (B.E. 2562 / 2019)

- **Effective:** June 1, 2022 (with grace period)
- **Applies to:** All entities collecting personal data in Thailand
- **Penalty:** Up to 5 million THB + criminal liability

### GDPR (EU General Data Protection Regulation)

- **Effective:** May 25, 2018
- **Applies to:** Any entity processing EU residents' data
- **Penalty:** Up to €20M or 4% of global revenue

### CCPA (California Consumer Privacy Act)

- **Effective:** January 1, 2020
- **Applies to:** Businesses with $25M+ revenue or 50K+ users
- **Penalty:** $2,500 per violation

### LGPD (Brazil)

- **Effective:** August 2020
- Similar to GDPR

### PDPA Singapore

- **Effective:** July 2014
- Similar to GDPR but less strict

---

## Thailand PDPA

### What is "personal data" under PDPA

Any data that can identify a person:
- Name, email, phone
- IP address
- User behavior (browsing, clicks)
- Photos, videos
- Cookies

### Our exposure

| Data | Personal? | Notes |
|---|---|---|
| Email | ✅ Yes | Required for account |
| Display name | ✅ Yes | Optional |
| Videos | ⚠️ Maybe | If contains identifiable people |
| IP address | ✅ Yes | Logged in nginx |
| User agent | ✅ Yes | Logged in nginx |
| Cookies (JWT) | ⚠️ Maybe | Auth tokens |
| Usage stats | ✅ Yes | Aggregated |

### Requirements

1. **Consent** — get user consent before collecting
2. **Purpose limitation** — only use for stated purpose
3. **Data minimization** — only collect what's needed
4. **Accuracy** — keep data accurate
5. **Storage limitation** — delete when no longer needed
6. **Integrity & confidentiality** — protect from breach
7. **Accountability** — demonstrate compliance

### How we comply

✅ **Consent:** Checkbox at signup ("I agree to terms")
✅ **Purpose:** Subtitle generation only
✅ **Minimization:** Email, name, videos (necessary)
⚠️ **Accuracy:** User can update profile (TODO: UI)
⚠️ **Storage limitation:** Auto-delete after 30 days (TODO: cron)
✅ **Integrity:** bcrypt passwords, encrypted at rest (TODO)
⚠️ **Accountability:** Privacy policy needed (TODO)

---

## GDPR (EU)

### When does it apply?

Even if we're in Thailand, GDPR applies if:
- We have EU users
- We process EU residents' data
- We offer goods/services to EU residents
- We monitor EU residents' behavior

### Likely applies to us?

**Unknown** — we don't track user location. If even 1 EU user signs up, technically yes.

### Key requirements

1. **Lawful basis** for processing (consent, contract, etc.)
2. **Right to be forgotten** (data deletion)
3. **Right to data portability** (export user data)
4. **Right to access** (user can see their data)
5. **Right to rectification** (user can correct data)
6. **Right to restrict processing**
7. **Data Protection Officer (DPO)** if large scale
8. **Data Protection Impact Assessment (DPIA)** for high-risk processing
9. **Breach notification** within 72 hours
10. **Privacy by design**

### How we'd comply

| Requirement | Current | Needed |
|---|---|---|
| Lawful basis (consent) | ✅ | Already have |
| Right to be forgotten | ⚠️ Partial | Add DELETE user endpoint |
| Right to data portability | ❌ | Add data export endpoint |
| Right to access | ⚠️ Partial | Show all user data |
| Right to rectification | ⚠️ Partial | Edit profile UI |
| Breach notification | ❌ | Add monitoring + alert |
| DPIA | ❌ | Write if needed |
| DPO | N/A | Not required at our scale |

---

## Data We Collect

### At signup

```json
{
  "email": "user@example.com",        // Required
  "password": "...",                    // Required (hashed)
  "display_name": "...",                // Optional
  "language": "th",                     // UI preference
  "created_at": "2026-08-05T..."
}
```

### During usage

```json
{
  "uploads": [
    {
      "filename": "video.mp4",
      "size_bytes": 12345678,
      "uploaded_at": "..."
    }
  ],
  "jobs": [
    {
      "id": "uuid",
      "status": "done",
      "settings": {...},
      "created_at": "..."
    }
  ],
  "events": [
    {
      "ts": "...",
      "level": "info",
      "message": "..."
    }
  ],
  "outputs": [
    {
      "filename": "video.autosu.mp4",
      "size_bytes": 9876543
    }
  ]
}
```

### Automatically (logs)

```json
{
  "ip": "1.2.3.4",
  "user_agent": "Mozilla/5.0...",
  "request": "GET /api/jobs",
  "response_code": 200,
  "timestamp": "..."
}
```

### What we DON'T collect

- ❌ Real name (unless user provides)
- ❌ Phone number
- ❌ Address
- ❌ Payment info (no payments yet)
- ❌ Biometric data
- ❌ Health data
- ❌ Government IDs

---

## Data We Process

### Purposes

1. **Account management** — email, password (bcrypt)
2. **Service delivery** — videos, settings
3. **Improvement** — aggregated usage stats
4. **Security** — IP, user agent (logs)
5. **Communication** — email (notifications, TODO)

### Legal basis

- **Account / service delivery:** Contract (user agreed to ToS)
- **Improvement:** Legitimate interest
- **Security:** Legitimate interest
- **Marketing email:** Consent (opt-in)

### Processors (third parties)

| Processor | What | Location | DPA available? |
|---|---|---|---|
| **M3 API** | Spellfix, suggestions | US/Global | ✅ (via ToS) |
| **HuggingFace** | Model download | US | ✅ (HF ToS) |
| **Let's Encrypt** | SSL cert | US | ✅ (ISRG ToS) |
| **Cloudflare** | DNS | US | ✅ (CF ToS) |
| **MySQL host (<mysql-host>)** | DB | Thailand | ❌ (need own DPA) |

### International transfers

- Data is stored in Thailand (<mysql-host>)
- M3 API is in US (transfer via HTTPS)
- HuggingFace is in US (model download, not user data)

**GDPR concern:** EU user data → Thailand → US (M3 spellfix)

**Mitigation:**
- Spellfix is optional (user can disable)
- If disabled, no data leaves Thailand
- For full GDPR, would need EU-based alternative

---

## Data Retention

### Current policy

| Data | Retention | Auto-delete? |
|---|---|---|
| User account | Until deleted by user | ❌ |
| Jobs | 30 days | ❌ (TODO) |
| Uploads | 30 days | ❌ (TODO) |
| Outputs | 30 days | ❌ (TODO) |
| Events | Indefinite | ❌ |
| Logs (nginx) | 30 days | ⚠️ logrotate |
| Logs (journald) | 30 days | ⚠️ config |
| MySQL backups | 30 days | ✅ cron |
| .env | Forever (in secret store) | N/A |

### Recommended changes

```sql
-- Add cron to delete old jobs
DELETE FROM jobs
WHERE created_at < DATE_SUB(NOW(), INTERVAL 30 DAY)
  AND status IN ('done', 'error');

-- And delete files
```

```bash
# Add to /etc/cron.d/autosu-cleanup
0 2 * * * sj88 find /opt/autosu-studio/data/uploads -mtime +30 -delete
0 2 * * * sj88 find /opt/autosu-studio/data/outputs -mtime +30 -delete
```

### Right to be forgotten (GDPR)

```python
# app/routers/auth.py
@router.delete("/me")
async def delete_account(user: dict = Depends(get_current_user)):
    """GDPR right to be forgotten: delete user + all data."""
    user_id = int(user["id"])
    
    # 1. Delete files
    for path in [
        f"/opt/autosu-studio/data/uploads/{user_id}",
        f"/opt/autosu-studio/data/outputs/{user_id}",
    ]:
        if os.path.exists(path):
            shutil.rmtree(path)
    
    # 2. Delete from DB (cascade)
    with transaction() as conn:
        conn.execute("DELETE FROM jobs WHERE user_id = ?", (user_id,))
        conn.execute("DELETE FROM refresh_tokens WHERE user_id = ?", (user_id,))
        conn.execute("DELETE FROM api_tokens WHERE user_id = ?", (user_id,))
        conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
    
    return {"status": "deleted"}
```

---

## User Rights

### Implemented

| Right | Endpoint | Notes |
|---|---|---|
| **View profile** | `GET /api/auth/me` | Returns user info |
| **Edit profile** | `PATCH /api/auth/me` (TODO) | Update name, language |
| **List jobs** | `GET /api/jobs` | All user's jobs |
| **Delete job** | `DELETE /api/jobs/{id}` | Single job + files |
| **Logout** | `POST /api/auth/logout` | Revoke refresh token |
| **Export data** | `GET /api/auth/me/export` (TODO) | JSON of all user data |

### TODO

| Right | Effort | Notes |
|---|---|---|
| **Right to be forgotten** (full account delete) | 4 hours | Add endpoint + cascade |
| **Data portability** (export) | 4 hours | JSON dump of user data |
| **Rectification** (profile edit) | 2 hours | PATCH endpoint |
| **Withdraw consent** | 1 hour | For optional features |
| **Object to processing** | 1 hour | For analytics |

---

## Privacy Policy

### TODO: Publish at `/privacy`

```markdown
# Privacy Policy (นโยบายความเป็นส่วนตัว)

Last updated: 2026-08-05

## What we collect
- Email (for account)
- Display name (optional)
- Uploaded videos
- Generated subtitles
- Usage logs (IP, user agent)

## How we use it
- Provide the service
- Improve the service
- Security (prevent abuse)

## What we DON'T do
- Sell your data
- Share with third parties (except listed)
- Track you across other sites

## Third parties
- M3 API (optional, for spellfix)
- HuggingFace (model download, no user data)
- MySQL host (Thailand)

## Your rights
- Access: GET /api/auth/me
- Delete: DELETE /api/auth/me (TODO)
- Export: GET /api/auth/me/export (TODO)
- Withdraw: disable optional features

## Data retention
- Account: until you delete it
- Videos/outputs: 30 days
- Logs: 30 days

## Contact
- Email: privacy@sj88ai.com (TODO)

## Changes
We'll notify you via email (if we have one on file) and in-app banner.
```

### Place at `/privacy` (route)

```python
# app/routers/static.py
@router.get("/privacy")
async def privacy():
    return FileResponse("static/privacy.html")
```

---

## Terms of Service

### TODO: Publish at `/terms`

```markdown
# Terms of Service (ข้อกำหนดการใช้บริการ)

Last updated: 2026-08-05

## What you can do
- Upload videos for subtitle generation
- Download the results
- Use the results commercially (you own your content)

## What you can't do
- Upload content you don't own
- Upload illegal content (CSAM, hate speech, etc.)
- Abuse the service (spam, DDoS)
- Reverse engineer or resell

## Our responsibilities
- Provide the service with reasonable uptime
- Protect your data
- Notify you of breaches (within 72h per GDPR)

## Your responsibilities
- Don't upload illegal content
- Don't abuse the service
- Provide accurate account info

## Termination
- We can suspend for ToS violations
- You can delete your account anytime
- After termination, data is deleted within 30 days

## Liability
- Service is provided "as is"
- We're not liable for damages from service use
- Maximum liability: amount paid in last 12 months (currently $0 for free tier)

## Governing law
- Thailand
```

---

## Cookie Policy

### Cookies we use

| Cookie | Purpose | Type | Expiry |
|---|---|---|---|
| `access_token_marker` | Auth (HttpOnly) | Strictly necessary | 15 min |
| `refresh_token_marker` | Auth (HttpOnly) | Strictly necessary | 30 days |
| `<slug>_user` | UI state | Functional | 30 days |
| `lang` | i18n preference | Functional | 1 year |
| `theme` | UI theme | Functional | 1 year |

### Banner

Show a cookie banner on first visit:

```javascript
// In static/app.js
if (!localStorage.getItem('cookies_accepted')) {
  showCookieBanner();
}

function acceptCookies() {
  localStorage.setItem('cookies_accepted', 'true');
  // Now we can use all cookies
}
```

---

## Data Processing Agreement (DPA)

### For B2B customers (future)

If we offer paid plans, B2B customers may need a DPA. Template:

```markdown
# Data Processing Agreement

Between: AutoSu Studio (Data Processor)
And: [Customer] (Data Controller)

## Scope
The Processor will process personal data on behalf of the Controller
for the purpose of providing the subtitle generation service.

## Data processed
[Same as Privacy Policy section]

## Obligations of Processor
- Process only on documented instructions from Controller
- Ensure confidentiality of personnel
- Implement appropriate security measures
- Assist Controller with data subject requests
- Notify Controller of breaches within 24h
- Delete data upon termination

## Sub-processors
[List of third parties, with notice of changes]

## Audit rights
Controller may audit Processor's compliance with this DPA,
with 30 days notice and at Controller's expense.

## Liability
[Cap at $X or as per ToS]
```

---

## Compliance Checklist

### Thailand PDPA

- [x] Consent at signup
- [x] Purpose limitation
- [x] Data minimization
- [x] Storage limitation (TODO: enforce)
- [ ] Privacy policy published
- [ ] DPO appointed (if required)
- [ ] Breach notification process
- [ ] User rights endpoints (partial)

### GDPR

- [x] Lawful basis (consent)
- [ ] Privacy policy (TODO)
- [ ] Right to be forgotten endpoint
- [ ] Data portability endpoint
- [ ] Breach notification (within 72h)
- [ ] Cookie banner
- [ ] DPIA (if applicable)

### General

- [x] bcrypt passwords
- [x] HTTPS only
- [x] No third-party tracking
- [x] Data minimization
- [x] Auto-delete (TODO)
- [x] Audit logging (partial)

---

## Future Regulations

### AI Act (EU, expected 2026)

- **Applies to:** AI systems
- **AutoSu Studio is:** Limited risk (content recommendation)
- **Requirements:** Transparency, user info

**Action:** Add "AI-generated" disclosure on outputs.

### DSA (Digital Services Act, EU, 2024)

- **Applies to:** Online platforms
- **AutoSu Studio is:** Not a platform (no user-generated content)
- **Likely:** Not applicable

### Thailand AI Ethics Guidelines (draft)

- Similar to EU AI Act
- Not yet enforced

---

## Related Documents

- **SECURITY_AUDIT.md** — security posture
- **SECURITY.md** — secrets handling
- **DEPLOYMENT_TOPOLOGY.md** — where data is stored
- **TROUBLESHOOTING.md** — breach response
