#!/usr/bin/env bash
set -euo pipefail

# ops/cleanup_uploads.sh
# 
# This script enforces the data retention policy for uploaded files (e.g., homework).
# It deletes physical files from the ./uploads directory and removes their 
# corresponding database records if they belong to GRADED/ARCHIVED assignments
# and are older than the retention window.
#
# Usage:
#   ./ops/cleanup_uploads.sh [--dry-run]
#   CLEANUP_RETENTION_DAYS=90 ./ops/cleanup_uploads.sh

DRY_RUN=0
if [ "${1:-}" = "--dry-run" ] || [ "${DRY_RUN:-0}" = "1" ]; then
    DRY_RUN=1
fi

RETENTION_DAYS="${CLEANUP_RETENTION_DAYS:-90}"
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
UPLOADS_DIR="$ROOT_DIR/uploads"
TIMESTAMP="$(date +%Y%m%d_%H%M%S)"

if [ "$DRY_RUN" -eq 1 ]; then
    echo "[$TIMESTAMP] [DRY RUN] Scanning for attachments older than $RETENTION_DAYS days tied to GRADED/ARCHIVED homework..."
else
    echo "[$TIMESTAMP] Starting cleanup of uploads older than $RETENTION_DAYS days tied to GRADED/ARCHIVED homework..."
fi

cd "$ROOT_DIR"

# 1. Fetch attachments to delete: MUST be older than RETENTION_DAYS AND belong to an archived/completed homework
TMP_LIST=$(mktemp)
trap 'rm -f "$TMP_LIST"' EXIT

docker compose exec -T db psql -U sms_user -d school_sms -t -A -F '|' -c \
  "SELECT ha.id, ha.file_path, h.title, h.status \
   FROM homework_attachments ha \
   JOIN homework h ON ha.homework_id = h.id \
   WHERE ha.uploaded_at < NOW() - INTERVAL '$RETENTION_DAYS days' \
     AND (h.status = 'archived' OR h.is_deleted = true);" > "$TMP_LIST"

PROCESSED_COUNT=0

while IFS='|' read -r attach_id file_path hw_title hw_status; do
    if [ -z "$attach_id" ]; then
        continue
    fi
    
    FULL_PATH="$UPLOADS_DIR/homework/$file_path"
    
    if [ "$DRY_RUN" -eq 1 ]; then
        echo "[DRY RUN] Would delete attachment #$attach_id ($file_path) from homework '$hw_title' [status: $hw_status]"
    else
        # 2. Delete physical file
        if [ -f "$FULL_PATH" ]; then
            rm -f "$FULL_PATH"
            echo "Deleted physical file: $FULL_PATH"
        else
            echo "Warning: File not found on disk: $FULL_PATH (Cleaning DB row)"
        fi
        
        # 3. Delete database record
        docker compose exec -T db psql -U sms_user -d school_sms -c "DELETE FROM homework_attachments WHERE id = $attach_id;" >/dev/null
        echo "Deleted database row: homework_attachments #$attach_id"
    fi
    
    PROCESSED_COUNT=$((PROCESSED_COUNT + 1))
    
done < "$TMP_LIST"

if [ "$DRY_RUN" -eq 1 ]; then
    echo "[$TIMESTAMP] [DRY RUN] Complete. $PROCESSED_COUNT attachments identified for deletion."
else
    echo "[$TIMESTAMP] Cleanup complete. Deleted $PROCESSED_COUNT old attachments."
fi
