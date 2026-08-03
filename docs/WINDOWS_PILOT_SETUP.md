# Windows Admin PC Pilot Testing Setup Guide
## Iqra School Management System (SMS)

This document provides complete, step-by-step instructions for deploying and running the **Iqra School Management System (SMS)** on a **Windows Admin PC** for local school pilot testing.

---

## 📋 Table of Contents
1. [Prerequisites](#1-prerequisites)
2. [Step 1: Set Static Local IP on Windows Admin PC](#step-1-set-static-local-ip-on-windows-admin-pc)
3. [Step 2: Configure Windows Firewall](#step-2-configure-windows-firewall)
4. [Step 3: Environment Configuration (.env)](#step-3-environment-configuration-env)
5. [Step 4: Launch the Local Pilot Stack](#step-4-launch-the-local-pilot-stack)
6. [Step 5: First-Time Admin Account & Database Seeding](#step-5-first-time-admin-account--database-seeding)
7. [Step 6: Network Access & Testing from School LAN](#step-6-network-access--testing-from-school-lan)
8. [Step 7: Optional Remote Developer Access (Cloudflare Tunnel)](#step-7-optional-remote-developer-access-cloudflare-tunnel)
9. [Troubleshooting & Useful Commands](#troubleshooting--useful-commands)

---

## 1. Prerequisites

Before starting, ensure the Windows Admin PC meets the following requirements:

* **OS**: Windows 10 (64-bit: Pro, Enterprise, or Home v2004+) or Windows 11.
* **RAM**: 8 GB minimum (16 GB recommended).
* **Software Installed**:
  * [Docker Desktop for Windows](https://www.docker.com/products/docker-desktop/) (WSL 2 backend enabled).
  * [Git for Windows](https://git-scm.com/download/win).
* **Network**: Connected to the school's local router via Wi-Fi or Ethernet cable.

---

## Step 1: Set Static Local IP on Windows Admin PC

To ensure other school devices (teachers' laptops, tablets) can always find the SMS server, the Admin PC needs a fixed local IP address (e.g., `192.168.1.100`).

### Method A: Router DHCP Reservation (Recommended)

1. Open PowerShell on the Admin PC and find its current network info:
   ```powershell
   ipconfig /all
   ```
   Note down:
   * **IPv4 Address** (e.g., `192.168.1.15`)
   * **Physical Address (MAC)** (e.g., `A4-B1-C1-23-45-67`)
   * **Default Gateway** (e.g., `192.168.1.1`)

2. Open a browser and navigate to the **Default Gateway IP** (e.g. `http://192.168.1.1`).
3. Log in to your school router admin portal.
4. Navigate to **DHCP Server → Address Reservation / IP-MAC Binding**.
5. Add a new entry mapping the Admin PC's **MAC Address** to a reserved IP (e.g. `192.168.1.100`).
6. Save and reconnect the Admin PC to Wi-Fi/Ethernet.

### Method B: Configure Static IP Directly in Windows Settings

If you don't have router admin credentials:

1. Press `Win + I` to open **Settings → Network & Internet → Wi-Fi / Ethernet**.
2. Click **Hardware properties** (or your active network connection).
3. Next to **IP assignment**, click **Edit**.
4. Change from **Automatic (DHCP)** to **Manual**.
5. Enable **IPv4** and set:
   * **IP address**: `192.168.1.100` *(must match your router's IP range)*
   * **Subnet mask**: `255.255.255.0`
   * **Gateway**: `192.168.1.1` *(your router IP)*
   * **Preferred DNS**: `8.8.8.8` (or `1.1.1.1`)
6. Click **Save**.

---

## Step 2: Configure Windows Firewall

Allow incoming web traffic on ports **80** (HTTP) and **443** (HTTPS) through Windows Firewall.

### Option 1: PowerShell Command (Fastest)

Open **PowerShell as Administrator** and execute:

```powershell
New-NetFirewallRule -DisplayName "School SMS HTTP (Port 80)" -Direction Inbound -LocalPort 80 -Protocol TCP -Action Allow
New-NetFirewallRule -DisplayName "School SMS HTTPS (Port 443)" -Direction Inbound -LocalPort 443 -Protocol TCP -Action Allow
```

### Option 2: Windows Graphical Interface (GUI)

1. Press `Win + R`, type **`wf.msc`**, and press **Enter**.
2. In the left sidebar, click **Inbound Rules**.
3. In the right panel, click **New Rule...**.
4. Select **Port** → click **Next**.
5. Select **TCP**, enter **`80, 443`** under *Specific local ports* → click **Next**.
6. Select **Allow the connection** → click **Next**.
7. Keep **Domain**, **Private**, and **Public** checked → click **Next**.
8. Set Name to **`School SMS Web Server`** → click **Finish**.

---

## Step 3: Environment Configuration (.env)

1. Open PowerShell or Git Bash in the `school-sms` project directory:
   ```powershell
   cd C:\path\to\school-sms
   ```
2. Copy `.env.example` to `.env`:
   ```powershell
   cp .env.example .env
   ```
3. Open `.env` in Notepad or VS Code and set secure credentials:
   ```ini
   POSTGRES_PASSWORD=YourStrongPasswordHere123!
   SECRET_KEY=YourSuperSecretJwtKeyMinimum32CharactersLong!
   DATABASE_URL=postgresql://sms_user:YourStrongPasswordHere123!@db:5432/school_sms
   REGISTRATION_ENABLED=true
   ```
   *(Note: Set `REGISTRATION_ENABLED=true` for initial admin account creation, then set to `false` afterwards).*

---

## Step 4: Launch the Local Pilot Stack

Run the stack using the **Local SSL / Dev configuration** (`docker-compose.local-ssl.yml`), which enables local certificate handling without requiring cloud Let's Encrypt certificates.

### Clean Rebuild & Launch Command

Execute in PowerShell or Git Bash:

```powershell
docker compose `
  -f docker-compose.yml `
  -f docker-compose.dev.yml `
  -f docker-compose.local-ssl.yml `
  down

docker compose `
  -f docker-compose.yml `
  -f docker-compose.dev.yml `
  -f docker-compose.local-ssl.yml `
  build --no-cache

docker compose `
  -f docker-compose.yml `
  -f docker-compose.dev.yml `
  -f docker-compose.local-ssl.yml `
  up -d
```

### Check Container Status & Logs

Check if all 3 containers (`sms_db`, `sms_backend`, `sms_frontend`) are running:

```powershell
docker compose ps
```

To tail live logs:
```powershell
docker compose `
  -f docker-compose.yml `
  -f docker-compose.dev.yml `
  -f docker-compose.local-ssl.yml `
  logs -f
```

---

## Step 5: First-Time Admin Account & Database Seeding

### 1. Register Initial Admin User
1. Open a browser on the Admin PC and go to: `http://localhost` (or `http://192.168.1.100`).
2. Register the initial Super Admin user account.
3. Edit `.env` and set `REGISTRATION_ENABLED=false` to prevent unauthorized admin registrations:
   ```ini
   REGISTRATION_ENABLED=false
   ```
4. Restart backend container to apply setting:
   ```powershell
   docker compose restart backend
   ```

### 2. Seed Initial Test Data (Optional)
To seed initial school structure (classes, subjects, fee heads):
```powershell
# Using Git Bash or WSL:
bash ./seed_test_data.sh
```

---

## Step 6: Network Access & Testing from School LAN

### 1. Local Self-Test on Admin PC
Open browser and navigate to:
* `http://localhost` or `http://192.168.1.100`

### 2. Access from Other School Devices
On any teacher PC, laptop, or tablet connected to the school Wi-Fi:
* Open web browser and type: `http://192.168.1.100`

### 3. Connection Test Command (from client PC)
In Command Prompt on any client device:
```cmd
ping 192.168.1.100
```

---

## Step 7: Optional Remote Developer Access (Cloudflare Tunnel)

If you need to access or monitor the school's local server remotely without configuring router port-forwarding:

1. Download `cloudflared` for Windows from [Cloudflare Downloads](https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/).
2. Run an instant public tunnel:
   ```powershell
   cloudflared tunnel --url http://localhost:80
   ```
3. `cloudflared` will generate a public URL (e.g. `https://xxxx.trycloudflare.com`) that you can use to access the local Admin PC remotely from anywhere.

---

## Troubleshooting & Useful Commands

### Common Issues

| Symptom | Cause | Solution |
| :--- | :--- | :--- |
| Cannot access `http://192.168.1.100` from client devices | Windows Firewall blocking port 80 | Re-run the PowerShell firewall script from Step 2 |
| `db` container failing to start | Invalid password or port conflict | Verify `POSTGRES_PASSWORD` in `.env` and stop local Postgres services |
| Nginx 502 Bad Gateway | Backend container still starting or crashed | Check backend logs: `docker logs sms_backend` |
| IP changed after PC reboot | Static IP / DHCP reservation not saved | Re-verify Step 1 MAC binding in router |

### Helpful Management Commands

```powershell
# Stop all services
docker compose -f docker-compose.yml -f docker-compose.dev.yml -f docker-compose.local-ssl.yml down

# Restart all services
docker compose -f docker-compose.yml -f docker-compose.dev.yml -f docker-compose.local-ssl.yml restart

# View backend API logs only
docker logs -f sms_backend

# Backup database
docker exec -t sms_db pg_dump -U sms_user school_sms > school_sms_backup.sql
```
