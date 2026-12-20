#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ENV_FILE="$ROOT_DIR/.env"
BACKUP_DIR="$ROOT_DIR/backups"
TIMESTAMP="$(date +%Y%m%d_%H%M%S)"
ARCHIVE_FILE="$BACKUP_DIR/sms_backup_${TIMESTAMP}.tar.gz"
ENCRYPTED_FILE="${ARCHIVE_FILE}.age"
DB_DUMP="$BACKUP_DIR/db_dump_${TIMESTAMP}.dump"
CHECKSUM_FILE="${ARCHIVE_FILE}.sha256"
LOCK_FILE="${BACKUP_LOCK_FILE:-/tmp/iqra_sms_backup.lock}"
BACKUP_SUCCEEDED=0

# Safely load simple KEY=VALUE lines from .env (ignores JSON quotes/comments without eval)
load_env_file() {
    local file="$1"
    [ -f "$file" ] || return 0
    while IFS= read -r line || [ -n "$line" ]; do
        case "$line" in
            ''|\#*) continue ;;
        esac
        if [[ "$line" =~ ^([A-Za-z_][A-Za-z0-9_]*)=(.*)$ ]]; then
            local key="${BASH_REMATCH[1]}"
            local val="${BASH_REMATCH[2]}"
            # Do not override variables already explicitly passed in the environment
            if [ -z "${!key+x}" ]; then
                # Strip matching outer single or double quotes
                if [[ "$val" =~ ^\"(.*)\"$ ]]; then
                    val="${BASH_REMATCH[1]}"
                elif [[ "$val" =~ ^\'(.*)\'$ ]]; then
                    val="${BASH_REMATCH[1]}"
                fi
                export "$key=$val"
            fi
        fi
    done < "$file"
}

load_env_file "$ENV_FILE"

POSTGRES_USER="${POSTGRES_USER:-sms_user}"
POSTGRES_DB="${POSTGRES_DB:-school_sms}"
RETENTION_DAYS="${BACKUP_RETENTION_DAYS:-7}"
DISK_MAX_USAGE="${DISK_MAX_USAGE:-85}"
RCLONE_DEST="${RCLONE_DEST:-b2:iqra-school-backups/full}"
AGE_RECIPIENT="${AGE_RECIPIENT:-}"
ALLOW_LOCAL_ONLY_BACKUP="${ALLOW_LOCAL_ONLY_BACKUP:-false}"
HEALTHCHECK_URL="${HEALTHCHECK_URL:-}"
BACKUP_ALERT_WEBHOOK_URL="${BACKUP_ALERT_WEBHOOK_URL:-}"

ping_healthcheck() {
    local suffix="${1:-}"
    [ -n "$HEALTHCHECK_URL" ] || return 0
    if command -v curl >/dev/null 2>&1; then
        curl -fsS -m 10 --retry 2 "${HEALTHCHECK_URL%/}${suffix}" >/dev/null 2>&1 || true
    fi
}

send_failure_alert() {
    local exit_code="$1"
    local msg="SMS backup FAILED on $(hostname) at ${TIMESTAMP} (exit code ${exit_code}). Check /var/log/iqra-backup.log."
    echo "[$TIMESTAMP] ALERT: $msg" >&2
    ping_healthcheck "/fail"
    if [ -n "$BACKUP_ALERT_WEBHOOK_URL" ] && command -v curl >/dev/null 2>&1; then
        local payload
        payload="{\"text\":\"${msg}\",\"content\":\"${msg}\"}"
        curl -fsS -m 10 -H "Content-Type: application/json" -d "$payload" "$BACKUP_ALERT_WEBHOOK_URL" >/dev/null 2>&1 || true
    fi
}

cleanup() {
    local ret=$?
    if [ "$ret" -ne 0 ] || [ "$BACKUP_SUCCEEDED" -ne 1 ]; then
        rm -f "$DB_DUMP" "$ARCHIVE_FILE" "$CHECKSUM_FILE" "$ENCRYPTED_FILE"
        send_failure_alert "${ret:-1}"
    fi
    exit "$ret"
}
trap cleanup EXIT

# Prevent overlapping backup runs
if command -v flock >/dev/null 2>&1; then
    exec 9>"$LOCK_FILE"
    if ! flock -n 9; then
        echo "[$TIMESTAMP] ERROR: Another backup process is already running ($LOCK_FILE)." >&2
        exit 1
    fi
fi

mkdir -p "$BACKUP_DIR"
cd "$ROOT_DIR"

COMPOSE=(docker compose)
if [ -f "$ROOT_DIR/docker-compose.prod.yml" ] && [ -n "${DOMAIN_NAME:-}" ]; then
    COMPOSE=(docker compose -f docker-compose.yml -f docker-compose.prod.yml)
fi

echo "[$TIMESTAMP] Starting full backup process..."
ping_healthcheck "/start"

# 0. Pre-flight config & tool checks
if [ -z "$AGE_RECIPIENT" ] || [[ "$AGE_RECIPIENT" == *"replace_me"* ]]; then
    echo "[$TIMESTAMP] ERROR: AGE_RECIPIENT is missing or still a placeholder in .env." >&2
    exit 1
fi
if ! command -v age >/dev/null 2>&1; then
    echo "[$TIMESTAMP] ERROR: 'age' encryption tool is not installed." >&2
    exit 1
fi
if ! command -v sha256sum >/dev/null 2>&1; then
    echo "[$TIMESTAMP] ERROR: 'sha256sum' is not installed." >&2
    exit 1
fi

# 1. Pre-flight Disk Space Check
DISK_USAGE=$(df "$ROOT_DIR" | tail -1 | awk '{print $5}' | sed 's/%//')
if [ "$DISK_USAGE" -ge "$DISK_MAX_USAGE" ]; then
    echo "[$TIMESTAMP] ERROR: Disk usage is at ${DISK_USAGE}%, which exceeds the ${DISK_MAX_USAGE}% threshold." >&2
    echo "[$TIMESTAMP] Aborting backup to prevent filling the disk and crashing production." >&2
    exit 1
fi
echo "[$TIMESTAMP] Disk usage check passed: ${DISK_USAGE}%"

# 2. Database Backup + Integrity Verification
echo "[$TIMESTAMP] Dumping database '$POSTGRES_DB'..."
if ! "${COMPOSE[@]}" exec -T db pg_dump -Fc -U "$POSTGRES_USER" -d "$POSTGRES_DB" > "$DB_DUMP"; then
    echo "[$TIMESTAMP] ERROR: Database dump failed." >&2
    exit 1
fi
if [ ! -s "$DB_DUMP" ]; then
    echo "[$TIMESTAMP] ERROR: Database dump file is empty (0 bytes)." >&2
    exit 1
fi
if ! "${COMPOSE[@]}" exec -T db pg_restore --list < "$DB_DUMP" >/dev/null; then
    echo "[$TIMESTAMP] ERROR: Database dump integrity check (pg_restore --list) failed." >&2
    exit 1
fi
echo "[$TIMESTAMP] Database dump verified ($(du -h "$DB_DUMP" | cut -f1))."

# 3. Package Database and Uploads
if [ ! -d "$ROOT_DIR/uploads" ]; then
    echo "[$TIMESTAMP] WARNING: $ROOT_DIR/uploads did not exist; creating empty directory."
    mkdir -p "$ROOT_DIR/uploads"
fi

echo "[$TIMESTAMP] Creating archive containing DB dump and uploads..."
if ! tar -czf "$ARCHIVE_FILE" \
    --exclude='.DS_Store' \
    --exclude='*.tmp' \
    --exclude='*.lock' \
    -C "$BACKUP_DIR" "db_dump_${TIMESTAMP}.dump" \
    -C "$ROOT_DIR" uploads/; then
    echo "[$TIMESTAMP] ERROR: Archiving failed." >&2
    exit 1
fi

rm -f "$DB_DUMP"
echo "[$TIMESTAMP] Archive created: $ARCHIVE_FILE ($(du -h "$ARCHIVE_FILE" | cut -f1))"

# 4. Checksum
echo "[$TIMESTAMP] Calculating SHA-256 checksum..."
sha256sum "$ARCHIVE_FILE" | awk '{print $1}' > "$CHECKSUM_FILE"

# 5. Encryption
echo "[$TIMESTAMP] Encrypting archive with age..."
if ! age -r "$AGE_RECIPIENT" -o "$ENCRYPTED_FILE" "$ARCHIVE_FILE"; then
    echo "[$TIMESTAMP] ERROR: Encryption failed." >&2
    exit 1
fi
if [ ! -s "$ENCRYPTED_FILE" ]; then
    echo "[$TIMESTAMP] ERROR: Encrypted backup file is empty." >&2
    exit 1
fi

rm -f "$ARCHIVE_FILE"
echo "[$TIMESTAMP] Encryption complete: $ENCRYPTED_FILE ($(du -h "$ENCRYPTED_FILE" | cut -f1))"

# 6. Offsite Sync (fails loudly unless ALLOW_LOCAL_ONLY_BACKUP=true)
echo "[$TIMESTAMP] Syncing offsite with rclone to '$RCLONE_DEST'..."
if ! command -v rclone >/dev/null 2>&1; then
    if [ "$ALLOW_LOCAL_ONLY_BACKUP" = "true" ]; then
        echo "[$TIMESTAMP] WARNING: rclone not found; ALLOW_LOCAL_ONLY_BACKUP=true so keeping backup locally only."
    else
        echo "[$TIMESTAMP] ERROR: rclone is not installed. Configure rclone or explicitly set ALLOW_LOCAL_ONLY_BACKUP=true." >&2
        exit 1
    fi
else
    if ! rclone copy "$ENCRYPTED_FILE" "$RCLONE_DEST/"; then
        echo "[$TIMESTAMP] ERROR: Offsite upload of encrypted archive failed." >&2
        exit 1
    fi
    if ! rclone copy "$CHECKSUM_FILE" "$RCLONE_DEST/"; then
        echo "[$TIMESTAMP] ERROR: Offsite upload of checksum file failed." >&2
        exit 1
    fi
    REMOTE_ARCHIVE="$(basename "$ENCRYPTED_FILE")"
    REMOTE_SUM="$(basename "$CHECKSUM_FILE")"
    if ! rclone lsf "$RCLONE_DEST/$REMOTE_ARCHIVE" | grep -qx "$REMOTE_ARCHIVE"; then
        echo "[$TIMESTAMP] ERROR: Remote verification failed for $REMOTE_ARCHIVE." >&2
        exit 1
    fi
    if ! rclone lsf "$RCLONE_DEST/$REMOTE_SUM" | grep -qx "$REMOTE_SUM"; then
        echo "[$TIMESTAMP] ERROR: Remote verification failed for $REMOTE_SUM." >&2
        exit 1
    fi
    echo "[$TIMESTAMP] Offsite sync and remote verification successful."
fi

# 7. Local Retention Policy
echo "[$TIMESTAMP] Enforcing local retention policy ($RETENTION_DAYS days)..."
deleted_count=$(find "$BACKUP_DIR" -type f -name "sms_backup_*.tar.gz.age" -mtime +"$RETENTION_DAYS" -delete -print | wc -l)
deleted_checksums=$(find "$BACKUP_DIR" -type f -name "sms_backup_*.sha256" -mtime +"$RETENTION_DAYS" -delete -print | wc -l)
echo "[$TIMESTAMP] Cleaned up $deleted_count old local backups and $deleted_checksums checksums."

BACKUP_SUCCEEDED=1
ping_healthcheck ""
echo "[$TIMESTAMP] Backup process finished successfully."
