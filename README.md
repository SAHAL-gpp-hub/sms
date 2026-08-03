# Iqra School Management System (SMS) 🏫

A comprehensive, production-ready School Management System built for **Iqra English Medium School (Palanpur, Gujarat)**.

Powered by **FastAPI** (Python), **React** (Vite + Tailwind CSS), **PostgreSQL 15**, and **Nginx**, orchestrated with **Docker Compose**.

---

## 🚀 Quick Start & Deployment Modes

### Prerequisites
- [Docker Desktop](https://www.docker.com/products/docker-desktop/) (Docker Engine ≥ 20.10, Docker Compose v2)
- `python3` (for local secret key generation)

---

### 1. Environment Setup

Copy `.env.example` to `.env`:

```bash
cp .env.example .env
```

Edit `.env` and configure your credentials:

| Variable | Description | Example / Required |
| :--- | :--- | :--- |
| `POSTGRES_PASSWORD` | Strong password for PostgreSQL database | `YourStrongDbPassword123!` |
| `DATABASE_URL` | SQLAlchemy database connection string | `postgresql://sms_user:<POSTGRES_PASSWORD>@db:5432/school_sms` |
| `SECRET_KEY` | 64-character random hex string for JWT signing | *(Generate below)* |
| `REGISTRATION_ENABLED` | Enables `/api/v1/auth/register` (set `true` for first run only) | `true` |
| `CORS_ORIGINS` | Allowed frontend origins (JSON array) | `["http://localhost"]` |

**Generate a secure secret key:**
```bash
python3 -c "import secrets; print(secrets.token_hex(32))"
```
Copy the output into `.env` under `SECRET_KEY`.

> ⚠️ **Security Warning:** Never commit `.env` to Git repository.

---

### 2. Choose Your Deployment Mode

#### 🏫 Mode A: Local School Pilot Testing (Windows Admin PC)
Use this mode when running the SMS locally inside the school's LAN for pilot testing:

```bash
# Clean build and start local stack with self-signed SSL/Local Nginx
docker compose \
  -f docker-compose.yml \
  -f docker-compose.dev.yml \
  -f docker-compose.local-ssl.yml \
  up -d --build
```
> 📖 **Complete Step-by-Step Windows Guide:** See [docs/WINDOWS_PILOT_SETUP.md](docs/WINDOWS_PILOT_SETUP.md) for network IP reservation, Windows Firewall rule setup, and local access.

---

#### 💻 Mode B: Local Development (Hot Reload)
Use this mode during active development. It mounts `./backend:/app` for instant FastAPI hot-reload (`uvicorn --reload`) and exposes PostgreSQL on port `5432`:

```bash
docker compose -f docker-compose.yml -f docker-compose.dev.yml up
```

---

#### ☁️ Mode C: Cloud Production (VPS + Let's Encrypt SSL)
Use this mode for internet-facing production hosting on a cloud VPS (e.g. DigitalOcean, AWS, Hetzner) with a domain name and Let's Encrypt SSL:

```bash
docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build
```

---

## 🔑 First-Run Admin Account Setup

1. **Start the containers** in your preferred mode with `REGISTRATION_ENABLED=true` in `.env`.
2. **Create the initial Super Admin account**:
   ```bash
   curl -X POST http://localhost:8000/api/v1/auth/register \
     -H "Content-Type: application/json" \
     -d '{"name":"Super Admin","email":"admin@school.in","password":"SecurePassword123!","role":"admin"}'
   ```
3. **Disable public registration** immediately in `.env`:
   ```ini
   REGISTRATION_ENABLED=false
   ```
4. **Restart backend container**:
   ```bash
   docker compose restart backend
   ```
5. **Seed initial structure (Classes, Subjects, Fee Heads)**:
   ```bash
   # Login to get token
   TOKEN=$(curl -s -X POST http://localhost:8000/api/v1/auth/login \
     -d "username=admin@school.in&password=SecurePassword123!" | jq -r .access_token)

   # Seed system setup
   curl -X POST http://localhost:8000/api/v1/setup/seed \
     -H "Authorization: Bearer $TOKEN"
   ```
6. Open **`http://localhost`** (or your server's IP address) and log in!

---

## 🏗️ System Architecture

```
[ Client Browsers / School Devices ]
                │ (HTTP / HTTPS Port 80/443)
                ▼
      ┌──────────────────┐
      │  Nginx Reverse   │ (Container: sms_frontend)
      │     Proxy        │
      └────────┬─────────┘
               ├──────────────────────────┐
               ▼                          ▼
   ┌──────────────────────┐    ┌──────────────────────┐
   │ React Frontend App   │    │ FastAPI Backend API  │ (Container: sms_backend)
   │ (Vite + Static HTML) │    │ (Port 8000 internal) │
   └──────────────────────┘    └──────────┬───────────┘
                                          ▼
                               ┌──────────────────────┐
                               │ PostgreSQL 15 DB     │ (Container: sms_db)
                               │ (Port 5432 internal) │
                               └──────────────────────┘
```

| Container | Image / Tech | Role |
| :--- | :--- | :--- |
| **`sms_frontend`** | Nginx Alpine + React 18 (Vite) | Serves static UI assets & reverse-proxies `/api/v1` |
| **`sms_backend`** | Python 3.11 + FastAPI + SQLAlchemy | RESTful API, Auth, Background Jobs, PDF Generation |
| **`sms_db`** | PostgreSQL 15 Alpine | Persistent relational database |

---

## 🌟 Key Features

* 👨‍🎓 **Student & Enrollment Management**: Full CRUD, roll number assignments, class transfers, CSV import pipeline with preview/commit/rollback.
* 💰 **Fees & Ledger System**: Fee heads, structures, payment recording, ledger history, defaulter tracking, discount rules.
* 📝 **Marks & Examination System**: Exam setup, bulk marks entry, GSEB grading engine, automatic rank calculation, PDF marksheet generation.
* 📅 **Attendance Tracking**: Daily student attendance marking, monthly attendance summaries, low attendance alerts.
* 👨‍👩‍👧 **Student & Parent Portals**: Self-service student/parent view for academic results, fee receipts, and attendance.
* 🔄 **Year-End Promotion Operations**: Academic year roll forward, automated class promotions, historical locks.
* 🔔 **Notification Worker**: Queued notifications for OTPs, reminders, and alerts.
* 🔐 **Security & RBAC**: JWT token authentication with httpOnly refresh cookies, role-based guards (`admin`, `teacher`, `student`, `parent`), and optional Admin 2FA.

---

## 🧪 Testing Suite

Automated backend unit, integration, and API test suites are located in [`sms_tests/`](sms_tests/).

```bash
cd sms_tests
cp .env.example .env
pip install -r requirements.txt
pytest tests/ -v
```

---

## 📚 Runbooks & Documentation

* 📖 **Windows Admin PC Pilot Setup**: [`docs/WINDOWS_PILOT_SETUP.md`](docs/WINDOWS_PILOT_SETUP.md)
* 📖 **System Architecture Overview**: [`PROJECT_OVERVIEW.md`](PROJECT_OVERVIEW.md)
* 📖 **Cloud VPS Deployment Guide**: [`docs/runbooks/cloud-deployment.md`](docs/runbooks/cloud-deployment.md)
* 📖 **Onboarding Runbook**: [`docs/runbooks/onboarding.md`](docs/runbooks/onboarding.md)
* 📖 **Backup & Restore Guide**: [`docs/runbooks/backup-restore.md`](docs/runbooks/backup-restore.md)
* 📖 **Security Hardening Checklist**: [`docs/security-hardening-checklist.md`](docs/security-hardening-checklist.md)
* 📖 **API Observability & Coverage**: [`docs/api-observability-and-coverage.md`](docs/api-observability-and-coverage.md)
