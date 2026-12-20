# Runbook: PostgreSQL Backup and Restore

## Backup (`ops/backup_all.sh`)

`ops/backup_all.sh` automatically loads `/opt/iqra-sms/.env`, prevents overlapping runs with `flock`, and fails loudly on any error (sending alerts via `HEALTHCHECK_URL` / `BACKUP_ALERT_WEBHOOK_URL` if configured).

Prerequisites:
- `age`, `rclone`, `sha256sum`, `curl`, and `flock` installed on the VPS.
- `AGE_RECIPIENT` set to your `age1...` public key in `.env` (**store the private key safely offline!**).
- `rclone` configured with a remote matching `RCLONE_DEST` (e.g., Backblaze B2 or Cloudflare R2).
  *(The script exits non-zero if `rclone` is missing or fails unless `ALLOW_LOCAL_ONLY_BACKUP=true` is explicitly set.)*

Run manually:
```bash
/opt/iqra-sms/ops/backup_all.sh
```

What it does:
1. Checks disk usage (aborts if usage >= `DISK_MAX_USAGE`, default `85%`).
2. Dumps PostgreSQL via `pg_dump -Fc`, checks dump is non-empty, and verifies integrity with `pg_restore --list`.
3. Packages the dump and `uploads/` into `backups/sms_backup_<timestamp>.tar.gz` and writes a `.sha256` checksum.
4. Encrypts the archive with `age` to `.tar.gz.age` and deletes the unencrypted archive.
5. Uploads both `.tar.gz.age` and `.sha256` via `rclone` and verifies both exist remotely.
6. Removes local archives older than `BACKUP_RETENTION_DAYS` (default `7`).
7. Cleans up any partial files and pings `HEALTHCHECK_URL/fail` (or `BACKUP_ALERT_WEBHOOK_URL`) on failure; pings `HEALTHCHECK_URL` on success.

## Restore (`ops/restore_all.sh`)

Requires the encrypted archive, its `.sha256` checksum alongside it, and your offline `age` private key file:

```bash
/opt/iqra-sms/ops/restore_all.sh backups/sms_backup_<timestamp>.tar.gz.age /path/to/age.key
```

What it does:
1. Verifies required tools (`age`, `rsync`, `tar`, `sha256sum`), decrypts, verifies SHA-256, and verifies dump integrity with `pg_restore --list` **before** touching production.
2. Takes and verifies a pre-restore safety snapshot (`backups/pre-restore-safety-<timestamp>.dump`) and copies `uploads/`.
3. Stops `backend`, drops & recreates the DB owned by `POSTGRES_USER`, restores DB with `--exit-on-error`, restores `uploads/` with UID `1000:1000`, restarts `backend`, and waits for `/health/ready` to return HTTP `200`.
4. Automatically rolls back DB (only if a valid verified safety snapshot exists) and `uploads/` on failure.

## Hostinger Built-in Backups vs. Our Backups
- **Hostinger weekly (free) / daily (add-on):** full-disk, crash-consistent off-VPS restore (irreversible whole-server overwrite).
- **Hostinger manual snapshot:** 1 slot only, expires after 24 hours — use right before major upgrades.
- **`ops/backup_all.sh`:** app-consistent `pg_dump` + `uploads/`, encrypted offsite outside Hostinger, supports independent DB/app restore and longer retention. Keep **both** enabled.

## Recovery drill (recommended monthly)
1. Download the latest `.tar.gz.age` and `.sha256` from offsite storage (`rclone copy`).
2. Restore into a non-production staging environment using `ops/restore_all.sh`.
3. Validate login, student list, fee ledger/receipt PDF, marks, and homework attachment downloads.
4. Record drill date, operator, and result.
