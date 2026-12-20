# Runbook: Cloud Deployment (Hostinger KVM 2 / VPS + SSL + Domain + Backups)

## 1) Provision VPS and base hardening

Choose **Ubuntu 24.04 LTS** (plain OS — do not install CyberPanel/cPanel/host Nginx).
Run as non-root user `deploy` with SSH key auth enabled:

```bash
sudo apt update && sudo apt upgrade -y
sudo timedatectl set-timezone Asia/Kolkata
curl -fsSL https://get.docker.com | sh
sudo usermod -aG docker deploy
sudo apt install -y certbot age rclone rsync curl jq git ufw fail2ban unattended-upgrades
sudo systemctl enable --now fail2ban
```

Configure firewall (do NOT install host `nginx` or `python3-certbot-nginx`):

```bash
sudo ufw default deny incoming
sudo ufw default allow outgoing
sudo ufw allow OpenSSH
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
sudo ufw enable
```

## 2) Clone application and prepare writable folders

```bash
sudo mkdir -p /opt/iqra-sms /var/www/certbot
sudo chown deploy:deploy /opt/iqra-sms /var/www/certbot
cd /opt/iqra-sms
git clone https://github.com/SAHAL-gpp-hub/sms.git .
git checkout main

mkdir -p uploads/homework backups
sudo chown -R 1000:1000 uploads backups
```

## 3) Domain + Let's Encrypt SSL (on the VPS — never locally)

1. Claim your domain and add `A` records for `@` and `www` pointing to your VPS IPv4 address.
2. Verify both resolve before continuing: `dig +short <YOUR_DOMAIN>` and `dig +short www.<YOUR_DOMAIN>`.
3. Request your certificate while port `80` is still free:

```bash
sudo certbot certonly --standalone \
  -d <YOUR_DOMAIN> -d www.<YOUR_DOMAIN> \
  --agree-tos -m your-email@example.com --non-interactive
```

4. Add a deploy hook so Nginx reloads cleanly after auto-renewal:

```bash
sudo tee /etc/letsencrypt/renewal-hooks/deploy/reload-sms-nginx.sh > /dev/null <<'EOF'
#!/bin/sh
docker exec sms_frontend nginx -s reload
EOF
sudo chmod +x /etc/letsencrypt/renewal-hooks/deploy/reload-sms-nginx.sh
```

5. After starting the stack in Step 5, switch `/etc/letsencrypt/renewal/<YOUR_DOMAIN>.conf` to `authenticator = webroot` with `webroot_path = /var/www/certbot` and run `sudo certbot renew --dry-run`.

## 4) Configure `.env`

Copy `.env.example` to `.env`, replace every placeholder (`DOMAIN_NAME`, `POSTGRES_PASSWORD`, `DATABASE_URL`, `SECRET_KEY`, `OTP_HMAC_KEY`, `FRONTEND_URL`, `PORTAL_PUBLIC_URL`, `CORS_ORIGINS`, email credentials, optional Razorpay/WhatsApp/MSG91, `AGE_RECIPIENT`, `RCLONE_DEST`, `HEALTHCHECK_URL`), and run:

```bash
chmod 600 /opt/iqra-sms/.env
```

Generate secrets with:
```bash
python3 -c "import secrets; print(secrets.token_hex(32))"  # SECRET_KEY / OTP_HMAC_KEY
python3 -c "import secrets; print(secrets.token_hex(24))"  # POSTGRES_PASSWORD (URL-safe)
```

## 5) Start production stack & verify

```bash
cd /opt/iqra-sms
# Confirm port 8000 is NOT published externally and nginx.conf.template is mounted:
docker compose -f docker-compose.yml -f docker-compose.prod.yml config | grep -E "published:|nginx\.conf|letsencrypt"

docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build
docker exec sms_backend python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8000/health/ready').read().decode())"
```

Note: `backend/Dockerfile` runs `alembic upgrade head` automatically before starting Uvicorn (`WEB_CONCURRENCY=1`).

## 6) Create the first admin safely (keep `REGISTRATION_ENABLED=false`)

```bash
docker exec -it sms_backend python - <<'PY'
import getpass
from app.core.database import SessionLocal
from app.core.security import get_password_hash
from app.models.base_models import User

name = input("Admin name: ").strip()
email = input("Admin email: ").strip().lower()
pw = getpass.getpass("Admin password (min 8 chars): ")
if len(pw) < 8:
    raise SystemExit("Password must be at least 8 characters.")
with SessionLocal() as db:
    if db.query(User).filter_by(email=email).first():
        raise SystemExit("User already exists.")
    u = User(name=name, email=email, password_hash=get_password_hash(pw), role="admin", is_active=True)
    db.add(u)
    db.commit()
    print(f"Created admin id={u.id} ({u.email})")
PY
```

## 7) Automated encrypted backups

See [backup-restore.md](backup-restore.md) for `age`, `rclone`, Healthchecks.io setup, and monthly restore drills.

```bash
sudo touch /var/log/iqra-backup.log
sudo chown deploy:deploy /var/log/iqra-backup.log
chmod +x /opt/iqra-sms/ops/backup_all.sh /opt/iqra-sms/ops/restore_all.sh
```

Test once manually:
```bash
/opt/iqra-sms/ops/backup_all.sh
```

Then install daily 2:00 AM IST cron via `crontab -e`:
```cron
0 2 * * * /opt/iqra-sms/ops/backup_all.sh >> /var/log/iqra-backup.log 2>&1
```
