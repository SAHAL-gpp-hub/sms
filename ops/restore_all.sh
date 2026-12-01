#!/usr/bin/env bash
set -euo pipefail

if [ "$#" -ne 2 ]; then
    echo "Usage: $0 <path_to_backup_tar_gz_age> <path_to_age_private_key>"
    exit 1
fi

BACKUP_FILE="$1"
AGE_KEY_FILE="$2"
BACKEND_STOPPED=0
TMP_DIR=""
DECRYPTED_TAR=""
SAFE_DUMP=""
DB_MODIFIED=0
UPLOADS_BACKED_UP=0
UPLOADS_SAFETY_DIR=""
RESTORE_SUCCESS=0

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BACKUP_DIR="$ROOT_DIR/backups"

cleanup() {
    local exit_code=$?
    if [ "$exit_code" -ne 0 ] && [ "$RESTORE_SUCCESS" -ne 1 ]; then
        echo "==============================================================="
        echo "RESTORE FAILED (exit code $exit_code). Initiating rollback..."
        echo "==============================================================="
        
        # Roll back DB if it was modified and we have a safety dump
        if [ "$DB_MODIFIED" -eq 1 ] && [ -n "$SAFE_DUMP" ] && [ -f "$SAFE_DUMP" ]; then
            echo "Rolling back database from safety snapshot: $SAFE_DUMP..."
            docker compose exec -T db psql -U sms_user -d postgres -c "DROP DATABASE IF EXISTS school_sms WITH (FORCE);" || true
            docker compose exec -T db psql -U sms_user -d postgres -c "CREATE DATABASE school_sms;" || true
            if [[ "$SAFE_DUMP" == *.dump ]]; then
                docker compose exec -T db pg_restore -1 -U sms_user -d school_sms < "$SAFE_DUMP" || true
            else
                docker compose exec -T db psql -U sms_user -d school_sms < "$SAFE_DUMP" || true
            fi
            echo "Database rollback completed."
        fi

        # Roll back uploads if they were modified
        if [ "$UPLOADS_BACKED_UP" -eq 1 ] && [ -d "$UPLOADS_SAFETY_DIR" ]; then
            echo "Rolling back uploads from safety backup..."
            rsync -a --delete "$UPLOADS_SAFETY_DIR/" "$ROOT_DIR/uploads/" || true
            echo "Uploads rollback completed."
        fi
    fi

    if [ -n "$TMP_DIR" ] && [ -d "$TMP_DIR" ]; then
        rm -rf "$TMP_DIR"
    fi
    if [ -n "$DECRYPTED_TAR" ] && [ -f "$DECRYPTED_TAR" ]; then
        rm -f "$DECRYPTED_TAR"
    fi
    if [ "${BACKEND_STOPPED:-0}" -eq 1 ]; then
        echo "Ensuring backend container is restarted..."
        docker compose start backend || true
    fi
    exit "$exit_code"
}
trap cleanup EXIT

if [ ! -f "$BACKUP_FILE" ]; then
    echo "Error: Backup file not found at $BACKUP_FILE"
    exit 1
fi

if [ ! -f "$AGE_KEY_FILE" ]; then
    echo "Error: age private key file not found at $AGE_KEY_FILE"
    exit 1
fi

DECRYPTED_TAR="${BACKUP_FILE%.age}"
CHECKSUM_FILE="${DECRYPTED_TAR}.sha256"

# 1. Checksum Presence Check
if [ ! -f "$CHECKSUM_FILE" ]; then
    echo "Warning: Checksum file not found at $CHECKSUM_FILE"
    read -r -p "Do you want to proceed without checksum verification? (y/N): " proceed
    if [[ ! "$proceed" =~ ^[Yy]$ ]]; then
        echo "Aborting."
        exit 1
    fi
fi

# 2. Confirmation Prompt
echo "==============================================================="
echo "WARNING: This is a DESTRUCTIVE operation!"
echo "It will DROP the current 'school_sms' database and OVERWRITE"
echo "the current uploads directory."
echo "==============================================================="
read -r -p "Type the database name ('school_sms') to confirm: " db_confirm
if [ "$db_confirm" != "school_sms" ]; then
    echo "Confirmation failed. Aborting restore."
    exit 1
fi

# 3. Decrypt Archive
echo "Decrypting archive..."
if ! age -d -i "$AGE_KEY_FILE" -o "$DECRYPTED_TAR" "$BACKUP_FILE"; then
    echo "Error: Decryption failed."
    exit 1
fi

# 4. Checksum Verification
if [ -f "$CHECKSUM_FILE" ]; then
    echo "Verifying checksum..."
    EXPECTED_SUM=$(cat "$CHECKSUM_FILE")
    ACTUAL_SUM=$(sha256sum "$DECRYPTED_TAR" | awk '{print $1}')
    if [ "$EXPECTED_SUM" != "$ACTUAL_SUM" ]; then
        echo "ERROR: Checksum mismatch!"
        echo "Expected: $EXPECTED_SUM"
        echo "Actual:   $ACTUAL_SUM"
        rm -f "$DECRYPTED_TAR"
        exit 1
    fi
    echo "Checksum verified."
fi

# Extract
TMP_DIR="$(mktemp -d)"

echo "Extracting backup to temporary directory..."
if ! tar -xzf "$DECRYPTED_TAR" -C "$TMP_DIR"; then
    echo "Error: Failed to extract tar archive."
    exit 1
fi

DB_DUMP=$(find "$TMP_DIR" -name "db_dump_*.dump" -o -name "db_dump_*.sql" | head -n 1)
if [ -z "$DB_DUMP" ]; then
    echo "Error: No database dump found in the backup archive."
    exit 1
fi

UPLOADS_DIR="$TMP_DIR/uploads"

# 5. Pre-Restore Safety Snapshot
TIMESTAMP="$(date +%Y%m%d_%H%M%S)"
SAFE_DUMP="$BACKUP_DIR/pre-restore-safety-${TIMESTAMP}.dump"
echo "Taking pre-restore safety snapshot of the database..."
mkdir -p "$BACKUP_DIR"
cd "$ROOT_DIR"
if ! docker compose exec -T db pg_dump -Fc -U sms_user -d school_sms > "$SAFE_DUMP"; then
    echo "Warning: Safety snapshot failed. Ensure the DB container is running."
    read -r -p "Do you want to proceed anyway? (y/N): " proceed2
    if [[ ! "$proceed2" =~ ^[Yy]$ ]]; then
        echo "Aborting."
        exit 1
    fi
else
    echo "Safety snapshot saved to $SAFE_DUMP"
fi

# Safety snapshot of active uploads
if [ -d "$ROOT_DIR/uploads" ]; then
    UPLOADS_SAFETY_DIR="$TMP_DIR/uploads_safety"
    mkdir -p "$UPLOADS_SAFETY_DIR"
    rsync -a "$ROOT_DIR/uploads/" "$UPLOADS_SAFETY_DIR/"
    UPLOADS_BACKED_UP=1
fi

# 6. Execute Restore
echo "Stopping backend to prevent writes during restore..."
docker compose stop backend
BACKEND_STOPPED=1

echo "Dropping and recreating database..."
docker compose exec -T db psql -U sms_user -d postgres -c "DROP DATABASE IF EXISTS school_sms WITH (FORCE);"
docker compose exec -T db psql -U sms_user -d postgres -c "CREATE DATABASE school_sms;"
DB_MODIFIED=1

echo "Restoring database from dump..."
if [[ "$DB_DUMP" == *.dump ]]; then
    docker compose exec -T db pg_restore -1 -U sms_user -d school_sms < "$DB_DUMP"
else
    docker compose exec -T db psql -U sms_user -d school_sms < "$DB_DUMP"
fi

echo "Restoring uploads..."
if [ -d "$UPLOADS_DIR" ]; then
    mkdir -p "$ROOT_DIR/uploads"
    # Overwrite the uploads dir with the backup
    rsync -a --delete "$UPLOADS_DIR/" "$ROOT_DIR/uploads/"
fi

echo "Starting backend..."
docker compose start backend
BACKEND_STOPPED=0
RESTORE_SUCCESS=1

echo "Restore process complete!"
