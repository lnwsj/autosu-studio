# AiSub Studio operations runbook

อัปเดต: 2026-08-05
Target: `aisub.cutdee.com` / `157.85.107.40`
Service: `aisub-studio.service`

ห้ามเก็บ password/token/key ในไฟล์นี้, shell history, report หรือ Notion ใช้ interactive
credential/approved secret mechanism เท่านั้น

## Critical paths

| Purpose | Path |
|---|---|
| Releases | `/opt/aisub-studio/releases/<release>` |
| Active source | `/opt/aisub-studio/current` symlink |
| Environment | `/opt/aisub-studio/.env` mode 600 |
| DB/data | `/var/lib/aisub-studio` mode 700 |
| Runtime cache | `/var/cache/aisub-studio` mode 700 |
| Read-only media venv | `/opt/autosu-studio/.venv` |
| Read-only models | `/opt/autosu-studio/models` |
| systemd | `/etc/systemd/system/aisub-studio.service` |
| nginx | `/etc/nginx/sites-available/aisub.cutdee.com` |
| certificate | `/etc/letsencrypt/live/aisub.cutdee.com` |
| backups | `/var/backups/aisub-studio/<timestamp>` |

Legacy `autosu-studio.service`/`freesub.cutdee.com` และ dev service อยู่นอกขอบเขต
ห้าม stop/restart/edit เพื่อ deploy AiSub

## Preflight gate

```bash
df -B1 /
df -i /
sudo ss -H -ltnp '( sport = :55502 )'
sudo nginx -t
systemctl --failed --no-pager
curl -fsS https://freesub.cutdee.com/healthz
```

Gate:

- available disk อย่างน้อย 15 GiB ก่อน copy/test
- port 55502 ว่าง หรือเป็น `aisub-studio.service` ของ release ก่อนหน้าเท่านั้น
- nginx config เดิมผ่าน
- legacy health ยังผ่าน
- source archive SHA-256 ตรง deployment manifest

## Backup before mutation

สร้าง directory mode 700 แล้ว backup เฉพาะ target ที่ตรวจแล้ว:

```bash
stamp=$(date -u +%Y%m%dT%H%M%SZ)
backup="/var/backups/aisub-studio/$stamp"
sudo install -d -m 700 "$backup"
sudo cp -a /etc/nginx/sites-available/aisub.cutdee.com "$backup/" 2>/dev/null || true
sudo cp -a /etc/nginx/sites-enabled/aisub.cutdee.com "$backup/" 2>/dev/null || true
sudo cp -a /etc/systemd/system/aisub-studio.service "$backup/" 2>/dev/null || true
sudo cp -a /opt/aisub-studio/.env "$backup/" 2>/dev/null || true
sudo readlink -f /opt/aisub-studio/current | sudo tee "$backup/previous_release.txt" >/dev/null || true
```

ถ้ามี DB เดิม ให้ stop เฉพาะ AiSub แล้วใช้ SQLite backup command ก่อนเปลี่ยน schema/source:

```bash
sudo systemctl stop aisub-studio.service
sudo -u sj88 sqlite3 /var/lib/aisub-studio/autosu.db \
  ".backup '$backup/autosu.db'"
```

## Install release

1. Upload archive ไป `/home/sj88/aisub-staging` mode 700
2. ตรวจ SHA-256 จาก local และ remote เท่ากัน
3. Extract ไป release directory ใหม่ ห้าม extract ทับ current release
4. สร้าง persistent directories และ vendor เฉพาะ dependency ขนาดเล็กที่ venv เดิมไม่มี
5. สร้าง `.env` mode 600 จาก `env.prod.example`; generate `AUTH_SECRET` บน serverและห้าม print
6. เปลี่ยน `current` symlink แบบ atomic แล้วติดตั้ง systemd unit

```bash
set -euo pipefail
sudo install -d -o sj88 -g sj88 -m 700 \
  /opt/aisub-studio /opt/aisub-studio/releases
sudo install -d -o sj88 -g sj88 -m 700 \
  /var/lib/aisub-studio /var/cache/aisub-studio \
  /var/cache/aisub-studio/pythainlp
sudo install -d -o sj88 -g sj88 -m 700 /home/sj88/aisub-staging
release="/opt/aisub-studio/releases/<release>"
sudo -u sj88 /opt/autosu-studio/.venv/bin/python -m pip install \
  --no-cache-dir --target "$release/vendor" \
  'email-validator>=2.2.0,<3.0.0'
sudo -u sj88 env PYTHONPATH="$release/vendor" \
  /opt/autosu-studio/.venv/bin/python -c \
  'import email_validator,dns; print("vendor_import=ok")'

if ! sudo test -f /opt/aisub-studio/.env; then
  sudo install -o sj88 -g sj88 -m 600 "$release/env.prod.example" \
    /opt/aisub-studio/.env.template
  sudo -u sj88 sh -eu -c '
    umask 077
    secret=$(openssl rand -hex 48)
    tmp="/opt/aisub-studio/.env.new.$$"
    while IFS= read -r line || [ -n "$line" ]; do
      case "$line" in
        AUTH_SECRET=*) printf "AUTH_SECRET=%s\n" "$secret" ;;
        *) printf "%s\n" "$line" ;;
      esac
    done < "$1" > "$tmp"
    chmod 600 "$tmp"
    mv -f "$tmp" "$2"
    unset secret
  ' sh /opt/aisub-studio/.env.template /opt/aisub-studio/.env
  sudo rm -f /opt/aisub-studio/.env.template
fi
sudo chown sj88:sj88 /opt/aisub-studio/.env
sudo chmod 600 /opt/aisub-studio/.env
test "$(stat -c '%U:%G' /opt/aisub-studio/.env)" = 'sj88:sj88'
test "$(stat -c '%a' /opt/aisub-studio/.env)" = '600'
sudo -u sj88 sh -eu -c '. "$1"; test "${#AUTH_SECRET}" -ge 48' \
  sh /opt/aisub-studio/.env
sudo -u sj88 sh -eu -c '. "$1"; test "$PYTHAINLP_DATA" = "/var/cache/aisub-studio/pythainlp"' \
  sh /opt/aisub-studio/.env
test "$(stat -c '%U:%G:%a' /var/cache/aisub-studio/pythainlp)" = 'sj88:sj88:700'

sudo ln -sfn "/opt/aisub-studio/releases/<release>" /opt/aisub-studio/current.next
sudo mv -Tf /opt/aisub-studio/current.next /opt/aisub-studio/current
sudo install -m 644 "$release/deploy/systemd/aisub-studio.service" \
  /etc/systemd/system/aisub-studio.service
sudo systemctl daemon-reload
sudo systemd-analyze verify /etc/systemd/system/aisub-studio.service
sudo systemctl enable --now aisub-studio.service
```

Verify loopback before nginx:

```bash
set -euo pipefail
sudo systemctl status aisub-studio.service --no-pager
for endpoint in healthz readyz; do
  for attempt in {1..30}; do
    if curl --connect-timeout 3 --max-time 15 -fsS \
      -H 'Host: aisub.cutdee.com' \
      "http://127.0.0.1:55502/$endpoint"; then
      break
    fi
    test "$attempt" -lt 30
    sleep 2
  done
done
sudo ss -H -ltnp '( sport = :55502 )'
```

Listener ต้องเป็น `127.0.0.1:55502` ไม่ใช่ `0.0.0.0`

## First TLS issuance

1. Install bootstrap vhost และ ACME webroot
2. `nginx -t`, reload
3. issue certificate ด้วย webroot
4. ติดตั้ง final vhost แล้ว `nginx -t`, reload

```bash
set -euo pipefail
sudo install -d -m 755 /var/www/aisub-certbot/.well-known/acme-challenge
sudo install -m 644 "$release/deploy/nginx/aisub.cutdee.com.bootstrap.conf" \
  /etc/nginx/sites-available/aisub.cutdee.com
sudo ln -sfn /etc/nginx/sites-available/aisub.cutdee.com \
  /etc/nginx/sites-enabled/aisub.cutdee.com
sudo nginx -t && sudo systemctl reload nginx

printf 'aisub-acme-preflight\n' | sudo tee \
  /var/www/aisub-certbot/.well-known/acme-challenge/aisub-preflight.txt >/dev/null
for attempt in {1..6}; do
  loopback=$(curl --connect-timeout 3 --max-time 10 -fsS \
    -H 'Host: aisub.cutdee.com' \
    http://127.0.0.1/.well-known/acme-challenge/aisub-preflight.txt || true)
  public=$(curl --connect-timeout 3 --max-time 10 -fsS \
    http://aisub.cutdee.com/.well-known/acme-challenge/aisub-preflight.txt || true)
  if test "$loopback" = 'aisub-acme-preflight' && \
     test "$public" = 'aisub-acme-preflight'; then
    break
  fi
  test "$attempt" -lt 6
  sleep 10
done
test "$loopback" = 'aisub-acme-preflight'
test "$public" = 'aisub-acme-preflight'

sudo certbot certonly --webroot -w /var/www/aisub-certbot \
  -d aisub.cutdee.com --non-interactive --agree-tos \
  --register-unsafely-without-email

sudo test -r /etc/letsencrypt/live/aisub.cutdee.com/fullchain.pem && \
sudo test -r /etc/letsencrypt/live/aisub.cutdee.com/privkey.pem && \
sudo install -m 644 "$release/deploy/nginx/aisub.cutdee.com.conf" \
  /etc/nginx/sites-available/aisub.cutdee.com && \
sudo nginx -t && sudo systemctl reload nginx
sudo rm -f /var/www/aisub-certbot/.well-known/acme-challenge/aisub-preflight.txt
```

Certbot account ปัจจุบันไม่มี contact email ต้องบันทึกเป็น operations risk และห้ามเดาอีเมล

## Acceptance checks

```bash
curl -sS -o /dev/null -D - http://aisub.cutdee.com/
curl -fsS https://aisub.cutdee.com/healthz
curl -fsS https://aisub.cutdee.com/readyz
openssl s_client -connect aisub.cutdee.com:443 -servername aisub.cutdee.com </dev/null 2>/dev/null \
  | openssl x509 -noout -subject -issuer -dates -ext subjectAltName
sudo ss -H -ltnp '( sport = :55502 )'
sudo journalctl -u aisub-studio.service --since '15 minutes ago' --no-pager
nvidia-smi --query-gpu=memory.total,memory.used,memory.free \
  --format=csv,noheader,nounits
nvidia-smi --query-compute-apps=pid,process_name,used_memory --format=csv,noheader
```

จากนั้นต้องรัน Browser + API paired evidence และ real media จน terminal `done`, ตรวจ output
ด้วย ffprobe/frame และยืนยัน legacy health อีกครั้ง

ก่อน real-media test ใช้ conservative pre-test gate 3072 MiB สำหรับ production model `small`;
ค่านี้เป็น safety gate ไม่ใช่ peak ที่พิสูจน์แล้ว
ผลจริงต้องยืนยันจาก media run + `nvidia-smi` + journal หากไม่ถึง ให้รอหรือประสาน owner
ของ service ที่ถือ VRAM; ห้ามหยุด process ของระบบอื่นโดยเดา และห้ามตีความว่า deploy ผ่าน media gate

## Rollback

Rollback source ใช้ previous release ที่บันทึกไว้ ไม่ลบ release ที่พังจนกว่าจะเก็บ RCA/evidence:

```bash
previous=$(sudo cat /var/backups/aisub-studio/<timestamp>/previous_release.txt)
sudo ln -sfn "$previous" /opt/aisub-studio/current.next
sudo mv -Tf /opt/aisub-studio/current.next /opt/aisub-studio/current
sudo systemctl restart aisub-studio.service
```

ถ้า nginx/TLS failure ให้ restore file จาก backup, `nginx -t` แล้ว reload หาก schema/data
เปลี่ยนและ source rollback อ่านไม่ได้ ให้ stop service และ restore SQLite backup ก่อน start

## Routine operations

```bash
systemctl status aisub-studio.service --no-pager
journalctl -u aisub-studio.service -n 200 --no-pager
df -h /
du -sh /var/lib/aisub-studio /var/cache/aisub-studio
certbot renew --dry-run
```

Retention cleanup ทำใน worker ทุก 15 นาที; output/input policy อยู่ใน `.env` การเปลี่ยน
retention เป็น destructive policy change ต้อง backupและบันทึกเหตุผลก่อน
