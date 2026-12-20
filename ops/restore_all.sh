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
SAFE_DUMP_VALID=0
DB_MODIFIED=0
UPLOADS_BACKED_UP=0
UPLOADS_SAFETY_DIR=""
RESTORE_SUCCESS=0

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ENV_FILE="$ROOT_DIR/.env"
BACKUP_DIR="$ROOT_DIR/backups"

# Safely load simple KEY=VALUE lines from .env
if [ -f "$ENV_FILE" ]; then
    while IFS= read -r line || [ -n "$line" ]; do
        case "$line" in
            ''|\#*) continue ;;
        esac
        if [[ "$line" =~ ^([A-Za-z_][A-Za-z0-9_]*)=(.*)$ ]]; then
            key="${BASH_REMATCH[1]}"
            val="${BASH_REMATCH[2]}"
            if [ -z "${!key+x}" ]; then
                if [[ "$val" =~ ^\"(.*)\"$ ]]; then
                    val="${BASH_REMATCH[1]}"
                elif [[ "$val" =~ ^\'(.*)\'$ ]]; then
                    val="${BASH_REMATCH[1]}"
                fi
                export "$key=$val"
            fi
        fi
    done < "$ENV_FILE"
fi

POSTGRES_USER="${POSTGRES_USER:-sms_user}"
POSTGRES_DB="${POSTGRES_DB:-school_sms}"
COMPOSE=(docker compose)
if [ -f "$ROOT_DIR/docker-compose.prod.yml" ] && [ -n "${DOMAIN_NAME:-}" ]; then
    COMPOSE=(docker compose -f docker-compose.yml -f docker-compose.prod.yml)
fi

restore_uploads_ownership() {
    local dir="$1"
    if [ "$(id -u)" -eq 0 ]; then
        chown -R 1000:1000 "$dir"
    elif command -v sudo >/dev/null 2>&1 && sudo -n true 2>/dev/null; then
        sudo chown -R 1000:1000 "$dir"
    else
        echo "NOTE: Verify uploads ownership is UID:GID 1000:1000 (run: sudo chown -R 1000:1000 $dir)."
    fi
}

cleanup() {
    local exit_code=$?
    if [ "$exit_code" -ne 0 ] && [ "$RESTORE_SUCCESS" -ne 1 ]; then
        echo "==============================================================="
        echo "RESTORE FAILED (exit code $exit_code). Initiating rollback..."
        echo "==============================================================="

        if [ "$DB_MODIFIED" -eq 1 ]; then
            if [ "$SAFE_DUMP_VALID" -eq 1 ] && [ -s "$SAFE_DUMP" ]; then
                echo "Rolling back database from verified safety snapshot: $SAFE_DUMP..."
                "${COMPOSE[@]}" exec -T db psql -U "$POSTGRES_USER" -d postgres -c "DROP DATABASE IF EXISTS \"$POSTGRES_DB\" WITH (FORCE);" || true
                "${COMPOSE[@]}" exec -T db psql -U "$POSTGRES_USER" -d postgres -c "CREATE DATABASE \"$POSTGRES_DB\" OWNER \"$POSTGRES_USER\";" || true
                "${COMPOSE[@]}" exec -T db pg_restore -1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" < "$SAFE_DUMP" || true
                echo "Database rollback completed."
            else
                echo "CRITICAL: No valid pre-restore safety snapshot exists — manual intervention required!" >&2
            fi
        fi

        if [ "$UPLOADS_BACKED_UP" -eq 1 ] && [ -d "$UPLOADS_SAFETY_DIR" ]; then
            echo "Rolling back uploads from safety backup..."
            rsync -a --delete "$UPLOADS_SAFETY_DIR/" "$ROOT_DIR/uploads/" || true
            restore_uploads_ownership "$ROOT_DIR/uploads"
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
        "${COMPOSE[@]}" start backend || true
    fi
    exit "$exit_code"
}
trap cleanup EXIT

# 0. Tool & file checks
for tool in age rsync tar sha256sum; do
    if ! command -v "$tool" >/dev/null 2>&1; then
        echo "Error: required tool '$tool' is not installed." >&2
        exit 1
    fi
done

if [ ! -f "$BACKUP_FILE" ]; then
    echo "Error: Backup file not found at $BACKUP_FILE" >&2
    exit 1
fi
if [ ! -f "$AGE_KEY_FILE" ]; then
    echo "Error: age private key file not found at $AGE_KEY_FILE" >&2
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
echo "It will DROP the current '$POSTGRES_DB' database and OVERWRITE"
echo "the current uploads directory."
echo "==============================================================="
read -r -p "Type the database name ('$POSTGRES_DB') to confirm: " db_confirm
if [ "$db_confirm" != "$POSTGRES_DB" ]; then
    echo "Confirmation failed. Aborting restore."
    exit 1
fi

# 3. Decrypt Archive
echo "Decrypting archive..."
if ! age -d -i "$AGE_KEY_FILE" -o "$DECRYPTED_TAR" "$BACKUP_FILE"; then
    echo "Error: Decryption failed." >&2
    exit 1
fi

# 4. Checksum Verification
if [ -f "$CHECKSUM_FILE" ]; then
    echo "Verifying checksum..."
    EXPECTED_SUM=$(cat "$CHECKSUM_FILE")
    ACTUAL_SUM=$(sha256sum "$DECRYPTED_TAR" | awk '{print $1}')
    if [ "$EXPECTED_SUM" != "$ACTUAL_SUM" ]; then
        echo "ERROR: Checksum mismatch!" >&2
        echo "Expected: $EXPECTED_SUM" >&2
        echo "Actual:   $ACTUAL_SUM" >&2
        rm -f "$DECRYPTED_TAR"
        exit 1
    fi
    echo "Checksum verified."
fi

# Extract & verify dump inside archive BEFORE stopping backend
TMP_DIR="$(mktemp -d)"
echo "Extracting backup to temporary directory..."
if ! tar -xzf "$DECRYPTED_TAR" -C "$TMP_DIR"; then
    echo "Error: Failed to extract tar archive." >&2
    exit 1
fi

DB_DUMP=$(find "$TMP_DIR" -name "db_dump_*.dump" -o -name "db_dump_*.sql" | head -n 1)
if [ -z "$DB_DUMP" ] || [ ! -s "$DB_DUMP" ]; then
    echo "Error: No non-empty database dump found in the backup archive." >&2
    exit 1
fi

cd "$ROOT_DIR"
if [[ "$DB_DUMP" == *.dump ]]; then
    echo "Verifying backup dump integrity before modifying production..."
    if ! "${COMPOSE[@]}" exec -T db pg_restore --list < "$DB_DUMP" >/dev/null; then
        echo "ERROR: Backup dump failed pg_restore --list integrity check. Aborting before touching live DB." >&2
        exit 1
    fi
fi

UPLOADS_DIR="$TMP_DIR/uploads"

# 5. Pre-Restore Safety Snapshot
TIMESTAMP="$(date +%Y%m%d_%H%M%S)"
SAFE_DUMP="$BACKUP_DIR/pre-restore-safety-${TIMESTAMP}.dump"
echo "Taking pre-restore safety snapshot of the database..."
mkdir -p "$BACKUP_DIR"
if "${COMPOSE[@]}" exec -T db pg_dump -Fc -U "$POSTGRES_USER" -d "$POSTGRES_DB" > "$SAFE_DUMP" \
    && [ -s "$SAFE_DUMP" ] \
    && "${COMPOSE[@]}" exec -T db pg_restore --list < "$SAFE_DUMP" >/dev/null; then
    SAFE_DUMP_VALID=1
    echo "Verified safety snapshot saved to $SAFE_DUMP"
else
    rm -f "$SAFE_DUMP"
    SAFE_DUMP_VALID=0
    echo "WARNING: Pre-restore safety snapshot failed or was invalid. Automatic DB rollback will NOT be available."
    read -r -p "Do you want to proceed anyway WITHOUT rollback safety? (y/N): " proceed2
    if [[ ! "$proceed2" =~ ^[Yy]$ ]]; then
        echo "Aborting."
        exit 1
    fi
fi

if [ -d "$ROOT_DIR/uploads" ]; then
    UPLOADS_SAFETY_DIR="$TMP_DIR/uploads_safety"
    mkdir -p "$UPLOADS_SAFETY_DIR"
    rsync -a "$ROOT_DIR/uploads/" "$UPLOADS_SAFETY_DIR/"
    UPLOADS_BACKED_UP=1
fi

# 6. Execute Restore
echo "Stopping backend to prevent writes during restore..."
"${COMPOSE[@]}" stop backend
BACKEND_STOPPED=1

echo "Dropping and recreating database '$POSTGRES_DB'..."
"${COMPOSE[@]}" exec -T db psql -U "$POSTGRES_USER" -d postgres -c "DROP DATABASE IF EXISTS \"$POSTGRES_DB\" WITH (FORCE);"
"${COMPOSE[@]}" exec -T db psql -U "$POSTGRES_USER" -d postgres -c "CREATE DATABASE \"$POSTGRES_DB\" OWNER \"$POSTGRES_USER\";"
DB_MODIFIED=1

echo "Restoring database from dump..."
if [[ "$DB_DUMP" == *.dump ]]; then
    "${COMPOSE[@]}" exec -T db pg_restore -1 --exit-on-error -U "$POSTGRES_USER" -d "$POSTGRES_DB" < "$DB_DUMP"
else
    "${COMPOSE[@]}" exec -T db psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" < "$DB_DUMP"
fi

echo "Restoring uploads..."
if [ -d "$UPLOADS_DIR" ]; then
    mkdir -p "$ROOT_DIR/uploads"
    rsync -a --delete "$UPLOADS_DIR/" "$ROOT_DIR/uploads/"
    restore_uploads_ownership "$ROOT_DIR/uploads"
fi

echo "Starting backend..."
"${COMPOSE[@]}" start backend
BACKEND_STOPPED=0

echo "Waiting for backend /health/ready..."
READY=0
for i in $(seq 1 30); do
    if "${COMPOSE[@]}" exec -T backend python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health/ready', timeout=3)" >/dev/null 2>&1; then
        READY=1
        break
    fi
    sleep 2
done
if [ "$READY" -ne 1 ]; then
    echo "ERROR: Backend failed readiness check after restore! Inspect logs with: ${COMPOSE[*]} logs backend" >&2
    exit 1
fi

RESTORE_SUCCESS=1
echo "Restore process complete and backend verified healthy!"
