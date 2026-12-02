# Runbook: PostgreSQL Backup and Restore

## Backup (VPS / Docker Compose production)

Use `ops/backup_all.sh` to create an encrypted archive containing a PostgreSQL custom-format dump (`db_dump_<timestamp>.dump`) and `uploads/`, along with a SHA-256 checksum file:

```bash
export AGE_RECIPIENT="age1..."
./ops/backup_all.sh
```

`ops/backup_all.sh`:
- Checks free disk space (fails when usage >= `DISK_MAX_USAGE`, default `85%`).
- Dumps the `school_sms` database via `docker compose exec -T db pg_dump -Fc -U sms_user -d school_sms`.
- Packages the dump and `uploads/` into `backups/sms_backup_<timestamp>.tar.gz`, writes `backups/sms_backup_<timestamp>.tar.gz.sha256`, encrypts with `age` to `backups/sms_backup_<timestamp>.tar.gz.age`, and removes the unencrypted archive.
- Syncs the `.tar.gz.age` and `.sha256` files offsite via `rclone` when configured (`RCLONE_DEST`), and removes local archives older than `BACKUP_RETENTION_DAYS` (default `2`).

## Restore

Use `ops/restore_all.sh` with the encrypted archive and the matching `age` private key file:

```bash
./ops/restore_all.sh backups/sms_backup_<timestamp>.tar.gz.age /path/to/age.key
```

`ops/restore_all.sh` takes a safety snapshot before modifying the database or `uploads/`, and rolls back automatically on failure.

## Legacy DB-only scripts

For DB-only local Docker recovery flows you can also inspect:

- `./ops/backup_db.sh`
- `./ops/restore_db.sh <absolute-backup-path>`

## Recovery drill (recommended monthly)

1. Take fresh encrypted backup (`./ops/backup_all.sh`).
2. Restore into a non-production environment (`./ops/restore_all.sh ...`).
3. Validate login, student list, fee, and marks queries.
4. Record drill date, operator, and result.
