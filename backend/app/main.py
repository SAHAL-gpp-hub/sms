"""
app/main.py — Updated.

Changes vs original:
  - Registers the new enrollments router
  - yearend router now covers activation, undo, lock-marks, clone-fees,
    clone-subjects, calendar, audit-log (all added in yearend.py rewrite)
  - All other behaviour preserved
"""

import json
import logging
import asyncio
import secrets
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager, suppress
from datetime import datetime, timezone
from pathlib import Path
import uuid

from alembic import command
from alembic.config import Config

from fastapi import Depends, FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware

from app.core.database import Base, SessionLocal, check_db_connection, engine, get_db
from app.core.config import settings
from app.models.base_models import *  # noqa — registers all models with Base
from app.models.base_models import OperationJob, PasswordResetToken, TokenBlocklist, User
from app.core.security import decode_access_token
from app.core.redis_client import redis_client
from app.routers import (
    audit_logs,
    admin_users,
    analytics,
    attendance,
    auth,
    enrollments,   # NEW
    fees,
    homework,      # NEW
    imports,
    jobs,
    marks,
    notifications,
    pdf,
    payments,
    portal,
    report_cards,
    setup,
    student_auth,
    students,
    yearend,
)
from app.routers.auth import get_current_user, limiter, require_role
from app.services.notification_service import process_pending_notifications_once, run_notification_worker

logger = logging.getLogger("sms")


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for key in ("request_id", "method", "path", "status_code", "elapsed_ms"):
            value = getattr(record, key, None)
            if value is not None:
                payload[key] = value
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


def _configure_logging() -> None:
    if getattr(logger, "_sms_json_logging_configured", False):
        return
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    logger.handlers.clear()
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    logger.propagate = False
    logger._sms_json_logging_configured = True  # type: ignore[attr-defined]


_configure_logging()

BACKEND_ROOT = Path(__file__).resolve().parents[1]


def run_startup_migrations() -> None:
    alembic_cfg = Config(str(BACKEND_ROOT / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(BACKEND_ROOT / "migrations"))
    alembic_cfg.set_main_option("sqlalchemy.url", settings.DATABASE_URL)
    if engine.dialect.name == "postgresql":
        from sqlalchemy import text
        with engine.connect() as conn:
            conn.execute(text("SELECT pg_advisory_lock(41009)"))
            try:
                command.upgrade(alembic_cfg, "head")
            finally:
                conn.execute(text("SELECT pg_advisory_unlock(41009)"))
                conn.commit()
        return
    command.upgrade(alembic_cfg, "head")


def _cleanup_expired_tokens_once() -> tuple[int, int]:
    """Delete expired token blocklist and password reset rows in one DB session."""
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        deleted_blocklist = (
            db.query(TokenBlocklist)
            .filter(TokenBlocklist.expires_at < now)
            .delete()
        )
        deleted_resets = (
            db.query(PasswordResetToken)
            .filter(PasswordResetToken.expires_at < now)
            .delete()
        )
        db.commit()
    if deleted_blocklist:
        logger.info("Cleaned up %s expired token blocklist rows.", deleted_blocklist)
    if deleted_resets:
        logger.info("Cleaned up %s expired password reset tokens.", deleted_resets)
    return deleted_blocklist, deleted_resets


async def cleanup_expired_token_blocklist(stop_event: asyncio.Event) -> None:
    while not stop_event.is_set():
        try:
            _cleanup_expired_tokens_once()
        except Exception:
            logger.exception("Expired token cleanup failed.")

        with suppress(asyncio.TimeoutError):
            await asyncio.wait_for(stop_event.wait(), timeout=3600)


@asynccontextmanager
async def lifespan(app: FastAPI):
    secret = (settings.SECRET_KEY or "").strip()
    if (
        not secret
        or len(secret) < 32
        or "change-this" in secret.lower()
        or "change_me" in secret.lower()
    ):
        raise RuntimeError(
            "SECRET_KEY is missing, weak (< 32 chars), or still a placeholder; "
            "generate a strong 64-char hex value in .env."
        )

    # Connect Redis (PERF-04/05/06); falls back to in-memory if REDIS_URL absent.
    redis_client.connect(settings.REDIS_URL)

    should_run_db_initialization = app.dependency_overrides.get(get_db) is None
    if should_run_db_initialization:
        if settings.RUN_STARTUP_MIGRATIONS:
            try:
                run_startup_migrations()
                logger.info("Alembic migrations applied.")
            except Exception as exc:
                logger.exception("Failed to apply database migrations at startup.")
                raise RuntimeError(
                    f"Database migrations failed during startup ({exc.__class__.__name__}). "
                    "Check migration files and DATABASE_URL."
                ) from exc

        if check_db_connection():
            logger.info("✅ Database connection verified — %s is reachable.", engine.dialect.name)
        else:
            logger.error(
                "❌ DATABASE CONNECTION FAILED.\n"
                "   Check DATABASE_URL in .env or docker-compose.yml."
            )
    else:
        logger.info("Skipping startup database initialization because the database dependency is overridden.")

    # ── WeasyPrint warm-up ───────────────────────────────────────────────────
    # The first WeasyPrint call per process pays a 2–4s import + font/CSS init
    # cost. Prime it in a daemon thread at boot so no real request eats that.
    import threading

    def _warmup_weasyprint():
        try:
            from weasyprint import HTML
            HTML(string="<html><body>.</body></html>").write_pdf()
            logger.info("WeasyPrint warmed up.")
        except Exception:  # noqa: BLE001 — never block boot on warm-up failure
            logger.warning("WeasyPrint warm-up failed; first request will pay init cost.", exc_info=True)

    threading.Thread(target=_warmup_weasyprint, daemon=True).start()

    app.state.notification_stop_event = asyncio.Event()
    app.state.notification_worker_task = None
    app.state.token_cleanup_stop_event = asyncio.Event()
    app.state.token_cleanup_task = None
    if should_run_db_initialization:
        app.state.token_cleanup_task = asyncio.create_task(
            cleanup_expired_token_blocklist(app.state.token_cleanup_stop_event)
        )
    if settings.NOTIFICATION_WORKER_ENABLED:
        app.state.notification_worker_task = asyncio.create_task(
            run_notification_worker(app.state.notification_stop_event)
        )
    yield
    if getattr(app.state, "token_cleanup_stop_event", None):
        app.state.token_cleanup_stop_event.set()
    cleanup_task = getattr(app.state, "token_cleanup_task", None)
    if cleanup_task:
        cleanup_task.cancel()
        with suppress(asyncio.CancelledError):
            await cleanup_task
    if getattr(app.state, "notification_stop_event", None):
        app.state.notification_stop_event.set()
    task = getattr(app.state, "notification_worker_task", None)
    if task:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
    logger.info("SMS backend shutting down.")


from fastapi.openapi.utils import get_openapi

app = FastAPI(
    title="School Management System — GSEB",
    version="2.0.0",
    description="SMS for Iqra English Medium School — Palanpur, Gujarat",
    lifespan=lifespan,
    docs_url="/docs" if settings.ENABLE_DOCS else None,
    redoc_url="/redoc" if settings.ENABLE_DOCS else None,
    openapi_url="/openapi.json" if settings.ENABLE_DOCS else None,
    swagger_ui_parameters={"displayRequestDuration": True, "persistAuthorization": True},
)


def custom_openapi():
    if app.openapi_schema:
        return app.openapi_schema
    openapi_schema = get_openapi(
        title="School Management System — GSEB",
        version="2.0.0",
        description="SMS for Iqra English Medium School — Palanpur, Gujarat (Parent Portal Only)",
        routes=app.routes,
    )
    for path, path_item in openapi_schema.get("paths", {}).items():
        if "/student-auth" in path:
            for method, operation in path_item.items():
                if isinstance(operation, dict):
                    operation["deprecated"] = True
    app.openapi_schema = openapi_schema
    return app.openapi_schema


app.openapi = custom_openapi
app.state.latency_windows = defaultdict(lambda: deque(maxlen=200))

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    """Catch-all for unhandled exceptions — log with full context and return 500."""
    request_id = getattr(request.state, "request_id", None)
    logger.exception(
        "unhandled_exception",
        extra={
            "request_id": request_id,
            "method": request.method,
            "path": request.url.path,
            "status_code": 500,
        },
    )
    return JSONResponse(
        status_code=500,
        content={
            "detail": "An unexpected server error occurred. Please try again later.",
            "request_id": request_id,
        },
    )


app.add_middleware(SlowAPIMiddleware)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _percentile(values: list[float], pct: float) -> float:
    """Percentile on a pre-sorted list (pass sorted() result in)."""
    if not values:
        return 0.0
    idx = min(len(values) - 1, max(0, int(round((pct / 100) * (len(values) - 1)))))
    return round(values[idx], 2)


@app.middleware("http")
async def request_context_middleware(request: Request, call_next):
    request_id = request.headers.get("X-Request-ID") or request.headers.get("X-Trace-ID") or uuid.uuid4().hex
    request.state.request_id = request_id
    started = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        elapsed_ms = (time.perf_counter() - started) * 1000
        logger.exception(
            "request_failed",
            extra={
                "request_id": request_id,
                "method": request.method,
                "path": request.url.path,
                "elapsed_ms": round(elapsed_ms, 2),
            },
        )
        raise
    elapsed_ms = (time.perf_counter() - started) * 1000
    # PERF-01 FIX: key by the route *template* (e.g. /api/v1/students/{student_id})
    # instead of the raw URL, so path-param variants don't create unbounded entries.
    route = request.scope.get("route")
    route_key = getattr(route, "path", request.url.path)
    app.state.latency_windows[route_key].append(elapsed_ms)
    response.headers["X-Request-ID"] = request_id
    response.headers["X-Trace-ID"] = request_id
    response.headers["X-Request-Time-Ms"] = f"{elapsed_ms:.2f}"
    if settings.PERF_LOG_REQUESTS and elapsed_ms >= settings.PERF_SLOW_REQUEST_MS:
        logger.warning(
            "slow_request",
            extra={
                "request_id": request_id,
                "method": request.method,
                "path": route_key,
                "status_code": response.status_code,
                "elapsed_ms": round(elapsed_ms, 2),
            },
        )
    return response

# ── Public / Self-authenticating routes ──────────────────────────────────────
app.include_router(auth.router)
app.include_router(student_auth.router)
app.include_router(pdf.router)
app.include_router(yearend.public_router)
app.include_router(payments.public_router)
app.include_router(homework.router)

# ── Protected routes (JWT Bearer token required) ──────────────────────────────
_auth = [Depends(get_current_user)]

app.include_router(students.router,     dependencies=_auth)
app.include_router(setup.router,        dependencies=_auth)
app.include_router(fees.router,         dependencies=_auth)
app.include_router(imports.router,      dependencies=_auth)
app.include_router(jobs.router,         dependencies=_auth)
app.include_router(marks.router,        dependencies=_auth)
app.include_router(attendance.router,   dependencies=_auth)
app.include_router(analytics.router,    dependencies=_auth)
app.include_router(admin_users.router,  dependencies=_auth)
app.include_router(portal.router,       dependencies=_auth)
app.include_router(payments.router,     dependencies=_auth)
app.include_router(notifications.router, dependencies=_auth)
app.include_router(enrollments.router,  dependencies=_auth)   # NEW
app.include_router(report_cards.router, dependencies=_auth)
app.include_router(audit_logs.router, dependencies=_auth)
app.include_router(yearend.router,      dependencies=_auth)


@app.get("/")
def root():
    return {"status": "SMS Backend is running ✅", "version": "2.0.0"}


@app.get("/health")
def health():
    db_ok = check_db_connection()
    payload = {
        "status":       "ok" if db_ok else "degraded",
        "db_connected": db_ok,
        "message": (
            "All systems operational."
            if db_ok
            else "Database unreachable. Check DATABASE_URL."
        ),
    }
    return JSONResponse(status_code=200 if db_ok else 503, content=payload)


@app.get("/health/live")
def health_live():
    return {"status": "ok", "message": "Process is alive."}


@app.get("/health/ready")
def health_ready():
    db_ok = check_db_connection()
    payload = {
        "status": "ok" if db_ok else "degraded",
        "db_connected": db_ok,
        "message": (
            "All systems operational."
            if db_ok
            else "Database unreachable. Check DATABASE_URL."
        ),
    }
    return JSONResponse(status_code=200 if db_ok else 503, content=payload)


@app.api_route("/api/v1/internal/heartbeat", methods=["GET", "POST"])
def scheduled_heartbeat(request: Request):
    """Scheduled health check, expired token cleanup, and outbox drain (Vercel Schedules)."""
    expected_secret = settings.CRON_SECRET
    if not expected_secret:
        return JSONResponse(status_code=503, content={"detail": "CRON_SECRET is not configured."})

    auth_header = request.headers.get("authorization", "")
    expected_header = f"Bearer {expected_secret}"
    if not secrets.compare_digest(auth_header, expected_header):
        return JSONResponse(status_code=401, content={"detail": "Unauthorized"})

    db_ok = check_db_connection()
    if not db_ok:
        return JSONResponse(
            status_code=503,
            content={"status": "degraded", "db_connected": False, "detail": "Database unreachable."},
        )
    cleaned_blocklist, cleaned_resets = _cleanup_expired_tokens_once()
    process_pending_notifications_once(limit=20)
    return {
        "status": "ok",
        "db_connected": True,
        "cleaned_blocklist": cleaned_blocklist,
        "cleaned_resets": cleaned_resets,
    }


@app.get("/metrics/latency")
def latency_metrics(_: object = Depends(require_role("admin"))):
    payload = {}
    for path, samples in app.state.latency_windows.items():
        values = list(samples)
        if not values:
            continue
        # PERF-02 FIX: sort once and reuse for both p95 and p99
        sorted_values = sorted(values)
        payload[path] = {
            "count": len(sorted_values),
            "p95_ms": _percentile(sorted_values, 95),
            "p99_ms": _percentile(sorted_values, 99),
            "avg_ms": round(sum(sorted_values) / len(sorted_values), 2),
        }
    return payload


@app.websocket("/ws/jobs/{job_id}")
async def job_status_socket(websocket: WebSocket, job_id: int, token: str):
    # ── Token validation ─────────────────────────────────────────────────
    try:
        payload = decode_access_token(token)
        if payload.get("purpose") not in (None, "access"):
            raise ValueError("Invalid token purpose")
        if payload.get("typ") is not None:
            raise ValueError("Scoped download tokens are not valid for WebSocket auth")
        subject = payload.get("sub")
        if subject is None:
            raise ValueError("Missing token subject")
        user_id = int(subject)
        token_av = payload.get("av")
        if token_av is None:
            raise ValueError("Missing token auth version")
        parsed_av = int(token_av)
        jti = payload.get("jti")
    except Exception:
        await websocket.close(code=1008)
        return

    # SEC-02 FIX: Reject revoked tokens (check Redis first, then DB).
    if jti:
        from app.models.base_models import TokenBlocklist
        revoked = redis_client.exists(f"blocklist:{jti}")
        if not revoked:
            with SessionLocal() as db_check:
                revoked = db_check.query(TokenBlocklist.id).filter_by(jti=jti).first() is not None
        if revoked:
            await websocket.close(code=1008)
            return

    # SEC-03/SEC-08 FIX: Validate user, auth_version, and fetch role once (avoids per-tick query).
    with SessionLocal() as db_init:
        ws_user = db_init.query(User).filter_by(id=user_id, is_active=True).first()
        if (
            not ws_user
            or ws_user.role == "student"
            or parsed_av != int(getattr(ws_user, "auth_version", 1) or 1)
        ):
            await websocket.close(code=1008)
            return
        ws_user_role = ws_user.role

    await websocket.accept()
    try:
        while True:
            with SessionLocal() as db:
                job = db.query(OperationJob).filter_by(id=job_id).first()
                # SEC-03 FIX: enforce ownership — non-admin users can only watch their own jobs.
                if not job or (
                    job.actor_user_id is not None
                    and job.actor_user_id != user_id
                    and ws_user_role != "admin"
                ):
                    await websocket.send_json({"status": "not_found"})
                    await websocket.close(code=1008)
                    return
                await websocket.send_json({
                    "id": job.id,
                    "job_type": job.job_type,
                    "status": str(job.status.value if hasattr(job.status, "value") else job.status),
                    "progress": job.progress,
                    "result": job.result,
                    "error": job.error,
                    "updated_at": job.updated_at.isoformat() if job.updated_at else None,
                })
                if str(job.status.value if hasattr(job.status, "value") else job.status) in {"completed", "failed", "cancelled"}:
                    await websocket.close(code=1000)
                    return
            await asyncio.sleep(2)
    except WebSocketDisconnect:
        return
