# Iqra School Management System - Backup & Disaster Recovery Runbook

This document details the backup architecture, policies, and disaster recovery procedures for the SMS, tailored for the constraints of our Hostinger VPS (2 vCPU, 8GB RAM, 100GB NVMe).

## 1. Architecture & 3-2-1 Compliance

We strictly adhere to the 3-2-1 backup strategy:
- **3 Copies of Data:** Production data, local staging backup, offsite remote backup.
- **2 Different Media:** The local NVMe disk and Backblaze B2 (cloud object storage).
- **1 Offsite Copy:** The `rclone` sync to Backblaze B2 ensures data survives a complete VPS loss.

> [!NOTE]
> **Local Backups are Staging Only:** Because they share the same 100GB NVMe disk as production, local backup archives are ephemeral (kept for only 2-3 days). They serve as a quick-recovery staging tier and upload buffer. The true "2nd media / offsite" copy is the B2 `rclone` sync.

## 2. Server Constraints & Lifecycle

### Disk Space Constraint (100GB NVMe)
Disk space is our tightest constraint, primarily driven by student homework uploads.
- **Pre-flight Checks:** The backup script (`ops/backup_all.sh`) includes a pre-flight disk check. If disk usage exceeds **85%**, the backup will abort with a loud error to prevent filling the disk to 100% and crashing production.
- **Alerting Threshold:** You should configure external monitoring (e.g., Datadog, Uptime Kuma, or a simple cron alert) to alert you if disk usage hits 80%. There is no headroom to silently fill up.

### Retention Policy & Cleanup
- **Local Archive Retention:** 2 days.
- **Offsite Tiered Retention:** 30/90/365-day tiered retention. This must be configured directly within your cloud provider (e.g., Backblaze B2 Object Lifecycle Rules) to keep older versions of synced files offsite without bloating the server.
- **Active Uploads Cleanup (`ops/cleanup_uploads.sh`):** Homework files are kept live in `./uploads` for 90 days. The cleanup script deletes files older than 90 days from both the physical disk and the database to prevent the server from running out of space over multiple terms. Supports `--dry-run` to preview deletions.

## 3. Security & Key Management

> [!CAUTION]
> **PERMANENT DATA LOSS RISK:** If the `age` private key is lost, **all offsite encrypted backups are permanently and irreversibly unrecoverable**. There is no backdoor or master recovery mechanism. Store multiple offline backups of the private key in secure, independent locations (e.g., 1Password, an encrypted USB drive in a physical safe).

- **Asymmetric Encryption:** The backup script uses only the `age` public key to encrypt.
- **Key Management:** The server *only* holds the public key (`AGE_RECIPIENT`). The private key needed to decrypt the backups must **never** be stored on the production server.
- **Key Rotation:**
  1. Generate a new key pair on a secure offline machine: `age-keygen -o age-key-new.txt`.
  2. Update `AGE_RECIPIENT` in `ops/backup_all.sh` (or via environment variable) on the server.
  3. Archive the old private key securely to ensure older historical backups can still be restored.

## 4. Setup Instructions

### Prerequisites
Install `age` and `rclone` on the host:
```bash
sudo apt update
sudo apt install age rclone
```

### File Permissions Migration (Hostinger Linux VPS)
The backend container runs as a non-root user (`appuser` with UID/GID 1000). Before starting the updated container on Linux, ensure the host `./uploads` directory and any existing files are owned by UID/GID 1000 with standard `755` directory and `644` file permissions:
```bash
sudo chown -R 1000:1000 ./uploads
sudo find ./uploads -type d -exec chmod 755 {} +
sudo find ./uploads -type f -exec chmod 644 {} +
```

### Configuration
1. Generate an age key pair on your LOCAL machine (not the server):
   ```bash
   age-keygen -o age-key.txt
   ```
2. Copy the **Public Key** (`age1...`) and set it in `ops/backup_all.sh` as `AGE_RECIPIENT`.
3. Save the **Private Key** securely offsite.
4. Configure `rclone` on the server:
   ```bash
   rclone config
   # Follow prompts to set up 'b2' remote named 'b2:iqra-school-backups'
   ```

### Scheduling & Monitoring (Cron)
Add these entries to the host's crontab (`crontab -e`) to run during off-hours:

```cron
# Run full backup nightly at 2:00 AM (Optionally integrate with Healthchecks.io / curl webhook)
0 2 * * * /Users/mohammad/school-sms/ops/backup_all.sh >> /var/log/sms_backup.log 2>&1

# Run uploads cleanup nightly at 3:00 AM
0 3 * * * /Users/mohammad/school-sms/ops/cleanup_uploads.sh >> /var/log/sms_cleanup.log 2>&1
```

> [!TIP]
> **Backup Health Monitoring:** To monitor backup success, add a heartbeat ping at the end of `ops/backup_all.sh` (e.g. `curl -fsS -m 10 --retry 5 https://hc-ping.com/YOUR-UUID`) or monitor `/var/log/sms_backup.log` exit statuses with your monitoring daemon.

## 5. Disaster Recovery Procedure

If the system experiences critical failure or data loss, follow these steps to restore from a backup:

> [!CAUTION]
> The restore process is DESTRUCTIVE. It will drop the current database and overwrite the current `./uploads` directory. However, `ops/restore_all.sh` automatically creates safety snapshots and will auto-rollback if any error occurs.

1. **Obtain Backup & Private Key:** 
   - Download the encrypted archive (`sms_backup_YYYYMMDD_HHMMSS.tar.gz.age`) from Backblaze B2.
   - Obtain your `age` private key file.
2. **Transfer to Server:** Upload both to the server (e.g., into `/tmp/restore/`).
3. **Execute Restore:**
   ```bash
   cd /Users/mohammad/school-sms
   ./ops/restore_all.sh /tmp/restore/sms_backup_YYYYMMDD_HHMMSS.tar.gz.age /tmp/restore/age-private-key.txt
   ```
4. **Follow Prompts:** 
   - The script will automatically verify the checksum.
   - It will take a safety snapshot of the current DB and active uploads.
   - You must type `school_sms` to confirm the destructive action.
   - Restores database atomically using `pg_restore -1`.
5. **Verify:** Check the frontend and verify that students, marks, and recent uploads are present.
6. **Cleanup:** Delete the private key from the server immediately after a successful restore!
   ```bash
   rm /tmp/restore/age-private-key.txt
   ```

---
*Note: The legacy `scripts/backup.sh` and `ops/backup_db.sh` have been deleted. Ensure no stale cron jobs are pointing to them.*
