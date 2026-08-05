# 🔒 SECURITY — Credential Handling

> **TL;DR** — NEVER commit plaintext passwords/API keys to git, even in private repos.
> Use the patterns in this document. Read before deploying.

---

## ⚠️ The Core Rule

**Plaintext credentials in git = a vulnerability waiting to happen.**

| Scenario | Likelihood | Impact |
|---|---|---|
| Accidentally make repo public | Medium | Total credential leak |
| GitHub employee reads private repo | Low | Insider threat |
| Collaborator's token compromised | Medium | All secrets in repo exposed |
| Repo forked to wrong org | Medium | Secrets leave your control |
| `.env` file leaked in error | Low | Local secret leak |
| Backup of git repo stolen | Low | History-wide credential leak |

**Git history is permanent** — even if you delete a file in a later commit, the old version is in every clone.

---

## ✅ What This Repo Does RIGHT

1. **`.gitignore` covers:**
   - `.env` (real secrets)
   - `SERVER.md` (server access — this repo only has dev/staging credentials)
   - `data/` (uploads, outputs, DB)
   - `models/` (large model weights)
   - `.venv/`, `__pycache__/`, etc.
   - `*.pem`, `*.key`, `secrets/`

2. **`env.prod.example`** is the sanitized template — all real values replaced with `<REDACTED>`.

3. **`SERVER.md`** (gitignored) is the only place with real server credentials. Treat it like a password manager entry.

4. **SSH preferred** — future deploys should use SSH keys (see below), not passwords.

---

## 🚫 What NEVER Goes in Git

```bash
# NEVER commit any of these:
- DB_PASSWORD=...
- MINIMAX_API_KEY=sk-cp-...
- APP_AUTH_SECRET=...
- APP_JWT_SECRET=...
- Server root passwords
- SSH private keys (*.pem, *.key, id_rsa)
- Let's Encrypt private keys
- API tokens (GitHub PAT, Cloudflare, etc.)
- OAuth client secrets
- Database connection strings with credentials

# These CAN go in git (sanitized):
- Server IPs (not secrets, just topology)
- User names (e.g., "sj88", "deploy")
- Port numbers, paths
- Public URLs
- Architecture diagrams
- Example .env with <REDACTED> placeholders
```

---

## 🔐 Recommended Pattern for This Project

### Local Development
```bash
# 1. Copy the example
cp env.prod.example .env

# 2. Fill in YOUR local values
nano .env  # never commit this

# 3. .gitignore already blocks .env
git status  # should show no .env file
```

### Production
```bash
# 1. Store real secrets in ONE safe place:
#    - 1Password / Bitwarden / LastPass
#    - Or: encrypted notes (gpg, age)
#    - Or: secrets manager (HashiCorp Vault, AWS Secrets Manager)

# 2. On the server, create .env from your secret store:
scp ~/secrets/autosu.env sj88@vps:/opt/autosu-studio/.env
# OR
ssh sj88@vps 'cat > /opt/autosu-studio/.env' <<'EOF'
APP_AUTH_SECRET=$(cat ~/secrets/.autosu_auth_secret)
DB_PASSWORD=$(cat ~/secrets/.autosu_db_pwd)
...
EOF
chmod 600 .env

# 3. Document the structure in SERVER.md (gitignored)
#    Real values NEVER go in SERVER.md either — only "where to find them"
```

### Server Access (SSH Keys, not Passwords)

**Recommended:** Use SSH keys instead of password auth.

```bash
# On your dev machine
ssh-keygen -t ed25519 -C "your-name@autosu-studio" -f ~/.ssh/autosu-studio
ssh-copy-id -i ~/.ssh/autosu-studio.pub sj88@vps

# Now login without password
ssh -i ~/.ssh/autosu-studio sj88@vps
```

**Benefits:**
- No password to leak in git
- Can be revoked instantly
- Audit trail in `~/.ssh/authorized_keys`
- Two-factor via passphrase on the key

**Server-side hardening** (already in deploy/systemd/):
- `PasswordAuthentication no` in `/etc/ssh/sshd_config`
- Only key-based auth
- fail2ban active

---

## 🚨 If You Accidentally Commit a Secret

1. **Rotate the secret immediately** — assume it's compromised.
2. Remove from git history:
   ```bash
   # Use BFG Repo-Cleaner or git filter-repo
   pip install git-filter-repo
   git filter-repo --path .env --invert-paths
   git push --force
   ```
3. **Audit access logs** — has anyone pulled the repo in the timeframe it was exposed?
4. **Update SERVER.md** with the new value.

---

## 📋 This Repo's Secret Inventory

| Secret | Where stored | Where documented |
|---|---|---|
| `APP_AUTH_SECRET` | `/opt/autosu-studio/.env` (server) | SERVER.md (gitignored) |
| `DB_PASSWORD` | `/opt/autosu-studio/.env` (server) | SERVER.md (gitignored) |
| `MINIMAX_API_KEY` | `/opt/autosu-studio/.env` (server) | SERVER.md (gitignored) |
| `APP_JWT_SECRET` | `/opt/autosu-studio/.env` (server) | SERVER.md (gitignored) |
| Server root password | VPS password manager | SERVER.md (gitignored) |
| MySQL user password | MySQL grant + `/opt/autosu-studio/.env` | SERVER.md (gitignored) |
| Let's Encrypt certs | `/etc/letsencrypt/live/*/` | Public cert only, no key in repo |
| GitHub PAT (repos) | 1Password | N/A (per-user) |

---

## 🔍 Pre-commit Hook (Recommended)

Add a hook to block accidental commits of common secret patterns:

```bash
# .git/hooks/pre-commit
#!/bin/bash
PATTERNS=(
  'sk-[a-zA-Z0-9]{20,}'      # OpenAI/Anthropic style
  'sk-cp-[a-zA-Z0-9-]{20,}'  # Custom prefix
  'BEGIN RSA PRIVATE KEY'
  'aws_access_key_id'
  'AKIA[0-9A-Z]{16}'         # AWS access key
)
for p in "${PATTERNS[@]}"; do
  if git diff --cached | grep -E "$p" > /dev/null; then
    echo "❌ Possible secret detected: $p"
    echo "Remove it before committing."
    exit 1
  fi
done
```

```bash
chmod +x .git/hooks/pre-commit
```

---

## ✅ Acceptance Checklist for Handoff

Before giving access to a new developer:

- [ ] They have read this SECURITY.md
- [ ] They have their own SSH key in `~/.ssh/authorized_keys` on the server
- [ ] They have access to the password manager / secret store
- [ ] They've signed an NDA (if applicable)
- [ ] They've run `git status` and verified no secrets in the working tree
- [ ] They know to NEVER commit `.env`, `SERVER.md`, or `*.key` files

---

**Last updated:** 2026-08-05
**Maintainer:** Mavis / SJ88
