# Iqra SMS

Multi-role school management prototype built with FastAPI, SQLAlchemy, PostgreSQL 15, and React 19.

**Status:** `PROTOTYPE` (public demo SSO-gated) · **Licence:** All rights reserved

## Overview
Iqra SMS models role-scoped workflows across four school roles covering attendance, marks entry, fee records, PDF marksheet generation, bulk CSV student imports, year-end promotion, and optional admin 2FA. All seeded data in this repository consists of synthetic demonstration records (`19,800` attendance, `20,160` marks, `2,700` fee rows). Public deployment remains SSO-protected while authentication and CI checks are stabilized.

## Key Capabilities
- **Role-scoped API & Persistence:** [`backend/app/main.py`](https://github.com/SAHAL-gpp-hub/sms/blob/2ae116f/backend/app/main.py) and [`docker-compose.yml`](https://github.com/SAHAL-gpp-hub/sms/blob/2ae116f/docker-compose.yml) serve FastAPI, SQLAlchemy, and PostgreSQL 15.
- **Marksheets & CSV Imports:** [`pdf.py#L269-L278`](https://github.com/SAHAL-gpp-hub/sms/blob/2ae116f/backend/app/routers/pdf.py#L269-L278) and [`import_service.py`](https://github.com/SAHAL-gpp-hub/sms/blob/2ae116f/backend/app/services/import_service.py) handle server-side PDF marksheets and validated student CSV imports.
- **Admin Controls & Tests:** [`admin_users.py#L490-L502`](https://github.com/SAHAL-gpp-hub/sms/blob/2ae116f/backend/app/routers/admin_users.py#L490-L502) implements optional admin 2FA alongside `368` static pytest functions (`177` in `backend/tests` + `191` in `sms_tests`).

## Architecture
```mermaid
flowchart LR
  R["React 19 Client"] -->|"RBAC"| F["FastAPI + SQLAlchemy"]
  F --> P["PostgreSQL 15"]
  F --> PDF["PDF Marksheets & CSV Import"]
```

## Stack
- **Backend:** FastAPI, SQLAlchemy, PostgreSQL 15
- **Frontend:** React 19 (`^19.2.4`)
- **Testing:** Pytest (`368` static test functions)

## Visuals & Demo
- Public demo URL stays SSO-protected; demonstration seed data is synthetic only (no real student records).

## Run It
<details>
<summary>Local development and test commands</summary>

1. Export `DATABASE_URL` and `SECRET_KEY` (`<set-in-environment>`).
2. Backend API: `cd backend && pip install -r requirements.txt && uvicorn app.main:app --reload`
3. Frontend client: `cd frontend && npm ci && npm run dev`
4. Backend tests: `cd backend && pytest`

</details>

## Project Structure
- `backend/` — FastAPI routers, services, models, and `backend/tests/`
- `frontend/` — React 19 client
- `sms_tests/` — Extended API test suite

## Status and Known Limitations
- HEAD `2ae116f` CI (`41859051415`) currently fails `Lint frontend` and `2` backend tests (`users_role_check`).
- Frontend `auth.js` currently stores tokens in `sessionStorage` rather than memory/`HttpOnly` cookies.

## Licence
All rights reserved.

Last verified: 2026-12-11
