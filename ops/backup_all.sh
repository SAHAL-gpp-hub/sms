#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BACKUP_DIR="$ROOT_DIR/backups"
TIMESTAMP="$(date +%Y%m%d_%H%M%S)"
ARCHIVE_FILE="$BACKUP_DIR/sms_backup_${TIMESTAMP}.tar.gz"
ENCRYPTED_FILE="${ARCHIVE_FILE}.age"
DB_DUMP="$BACKUP_DIR/db_dump_${TIMESTAMP}.dump"
CHECKSUM_FILE="${ARCHIVE_FILE}.sha256"

cleanup() {
    local ret=$?
    if [ "$ret" -ne 0 ]; then
        rm -f "$DB_DUMP" "$ARCHIVE_FILE" "$CHECKSUM_FILE"
    fi
    exit "$ret"
}
trap cleanup EXIT

# Configuration
RETENTION_DAYS="${BACKUP_RETENTION_DAYS:-2}"
DISK_MAX_USAGE="${DISK_MAX_USAGE:-85}"
RCLONE_DEST="${RCLONE_DEST:-b2:iqra-school-backups/full}"
AGE_RECIPIENT="${AGE_RECIPIENT:-age1replace_me_with_actual_pub_key}"

mkdir -p "$BACKUP_DIR"
cd "$ROOT_DIR"

echo "[$TIMESTAMP] Starting full backup process..."

# 1. Pre-flight Disk Space Check
# Get the usage percentage of the disk containing the ROOT_DIR
DISK_USAGE=$(df "$ROOT_DIR" | tail -1 | awk '{print $5}' | sed 's/%//')
if [ "$DISK_USAGE" -ge "$DISK_MAX_USAGE" ]; then
    echo "[$TIMESTAMP] ERROR: Disk usage is at ${DISK_USAGE}%, which exceeds the ${DISK_MAX_USAGE}% threshold."
    echo "[$TIMESTAMP] Aborting backup to prevent filling the disk and crashing production."
    exit 1
fi
echo "[$TIMESTAMP] Disk usage check passed: ${DISK_USAGE}%"

# 2. Database Backup
echo "[$TIMESTAMP] Dumping database..."
# Use docker compose exec
if ! docker compose exec -T db pg_dump -Fc -U sms_user -d school_sms > "$DB_DUMP"; then
    echo "[$TIMESTAMP] ERROR: Database dump failed."
    rm -f "$DB_DUMP"
    exit 1
fi

# 3. Package Database and Uploads
echo "[$TIMESTAMP] Creating archive containing DB and uploads..."
if ! tar -czf "$ARCHIVE_FILE" --exclude='.DS_Store' --exclude='*.tmp' --exclude='*.lock' -C "$BACKUP_DIR" "db_dump_${TIMESTAMP}.dump" -C "$ROOT_DIR" uploads/; then
    echo "[$TIMESTAMP] ERROR: Archiving failed."
    rm -f "$DB_DUMP" "$ARCHIVE_FILE"
    exit 1
fi

# Clean up raw sql file to save space
rm -f "$DB_DUMP"
echo "[$TIMESTAMP] Archive created: $ARCHIVE_FILE ($(du -m "$ARCHIVE_FILE" | cut -f1) MB)"

# 4. Checksum
echo "[$TIMESTAMP] Calculating checksum..."
CHECKSUM_FILE="${ARCHIVE_FILE}.sha256"
sha256sum "$ARCHIVE_FILE" | awk '{print $1}' > "$CHECKSUM_FILE"

# 5. Encryption
echo "[$TIMESTAMP] Encrypting archive with age..."
if ! command -v age >/dev/null 2>&1; then
    echo "[$TIMESTAMP] ERROR: age encryption tool not found. Please install age."
    exit 1
fi

if ! age -r "$AGE_RECIPIENT" -o "$ENCRYPTED_FILE" "$ARCHIVE_FILE"; then
    echo "[$TIMESTAMP] ERROR: Encryption failed."
    exit 1
fi

# Clean up unencrypted archive
rm -f "$ARCHIVE_FILE"
echo "[$TIMESTAMP] Encryption complete: $ENCRYPTED_FILE ($(du -m "$ENCRYPTED_FILE" | cut -f1) MB)"

# 6. Offsite Sync
echo "[$TIMESTAMP] Syncing offsite with rclone..."
if ! command -v rclone >/dev/null 2>&1; then
    echo "[$TIMESTAMP] WARNING: rclone not found. Skipping offsite sync."
else
    # Sync both the encrypted file and the checksum file
    if rclone copy "$ENCRYPTED_FILE" "$RCLONE_DEST/"; then
        rclone copy "$CHECKSUM_FILE" "$RCLONE_DEST/"
        echo "[$TIMESTAMP] Offsite sync successful."
    else
        echo "[$TIMESTAMP] ERROR: Offsite sync failed."
        exit 1
    fi
fi

# 7. Local Retention Policy
echo "[$TIMESTAMP] Enforcing local retention policy ($RETENTION_DAYS days)..."
deleted_count=$(find "$BACKUP_DIR" -type f -name "sms_backup_*.tar.gz.age" -mtime +"$RETENTION_DAYS" -delete -print | wc -l)
deleted_checksums=$(find "$BACKUP_DIR" -type f -name "sms_backup_*.sha256" -mtime +"$RETENTION_DAYS" -delete -print | wc -l)
echo "[$TIMESTAMP] Cleaned up $deleted_count old local backups and $deleted_checksums checksums."

echo "[$TIMESTAMP] Backup process finished successfully."
