"""
app/core/config.py

FIXES:
  - DATABASE_URL now falls back gracefully for both Docker ("db" hostname)
    and local development ("localhost"). The Docker compose file sets
    DATABASE_URL explicitly, so the default only matters for bare `uvicorn`
    or pytest runs outside Docker.
  - SECRET_KEY: must be provided via env; the app fails during settings load
    instead of falling back to an unsafe signing key.
  - Added DB_ECHO flag: set DB_ECHO=true in .env to see all SQL statements —
    essential for debugging "app not talking to DB" issues.
  - ACCESS_TOKEN_EXPIRE_MINUTES: 8 hours (480 min) is correct for a school
    day; teachers log in once in the morning.
"""

from pydantic import field_validator
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    # ── Database ──────────────────────────────────────────────────────────
    # Docker compose sets: DATABASE_URL=postgresql://sms_user:sms_pass@db:5432/school_sms
    # Local dev default:   postgresql://sms_user:sms_pass@localhost:5432/school_sms
    # To override for local: export DATABASE_URL=postgresql://...@localhost:5432/school_sms
    DATABASE_URL: str = "postgresql://sms_user:sms_pass@localhost:5432/school_sms"

    # Set to true to print all SQL to stdout — useful when debugging connection issues
    DB_ECHO: bool = False
    DB_POOL_SIZE: int = 5
    DB_MAX_OVERFLOW: int = 10
    SQL_TIMING_LOG_ENABLED: bool = True
    SQL_SLOW_QUERY_MS: int = 250
    RUN_STARTUP_MIGRATIONS: bool = True
    ENABLE_DOCS: bool = True
    BLOB_READ_WRITE_TOKEN: str | None = None
    CRON_SECRET: str | None = None

    # ── JWT / Security ────────────────────────────────────────────────────
    # MUST be overridden in production via .env or docker-compose environment:
    #   SECRET_KEY=<64 random hex chars>
    #   e.g.: python -c "import secrets; print(secrets.token_hex(32))"
    SECRET_KEY: str
    ALGORITHM:  str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 480  # 8 hours — one full school day
    REFRESH_TOKEN_EXPIRE_DAYS: int = 30
    REFRESH_COOKIE_NAME: str = "sms_refresh_token"
    # SEC-01 FIX: default True so the refresh token cookie is HTTPS-only in
    # production. Override to False in .env only for local HTTP development.
    REFRESH_COOKIE_SECURE: bool = True
    LOGIN_2FA_OTP_EXPIRE_MINUTES: int = 10
    LOGIN_2FA_MAX_ATTEMPTS: int = 5
    CORS_ORIGINS: list[str] = []
    # SEC-07 FIX: dedicated HMAC key for OTP hashing, separate from JWT
    # SECRET_KEY.  If not set, falls back to SECRET_KEY (backward-compatible).
    # Generate: python3 -c "import secrets; print(secrets.token_hex(32))"
    OTP_HMAC_KEY: str | None = None
    # SEC-06 / SEC-09: account-level login lockout (tracked via Redis/in-memory)
    LOGIN_MAX_FAILURES: int = 5         # max failures before lockout
    LOGIN_LOCKOUT_SECONDS: int = 900    # 15 minutes lockout window

    # ── Password Reset ────────────────────────────────────────────────────
    PASSWORD_RESET_CHANNEL_EMAIL: bool = True
    PASSWORD_RESET_CHANNEL_SMS: bool = False
    FRONTEND_URL: str = "http://localhost:3000"  # Override in production

    # ── Registration guard ────────────────────────────────────────────────
    # Set REGISTRATION_ENABLED=true only for first-run setup (creating the
    # first admin account). Disable immediately after.
    REGISTRATION_ENABLED: bool = False

    # ── Portal account auto-generation ───────────────────────────────────
    # Domain used when auto-generating portal account email addresses.
    # Email format: student.sms.2026.001@<PORTAL_EMAIL_DOMAIN>
    # This domain does not need to be resolvable — it is stored in the DB
    # only and used as a unique identifier.  Override in .env for production.
    PORTAL_EMAIL_DOMAIN: str = "portal.sms.local"
    DEFAULT_BRANCH_ID: int | None = None

    @field_validator("DEFAULT_BRANCH_ID", mode="before")
    @classmethod
    def _empty_branch_id_to_none(cls, value):
        if value is None or (isinstance(value, str) and not value.strip()):
            return None
        return value

    # ── Student / parent self-activation ─────────────────────────────────
    ACTIVATION_TOKEN_EXPIRE_MINUTES: int = 15
    ACTIVATION_OTP_EXPIRE_MINUTES: int = 10
    ACTIVATION_RESEND_COOLDOWN_SECONDS: int = 60
    ACTIVATION_REQUEST_EXPIRE_MINUTES: int = 30
    ACTIVATION_MAX_OTP_ATTEMPTS: int = 5
    ACTIVATION_MAX_RESENDS: int = 5

    SMTP_HOST: str | None = None
    SMTP_PORT: int = 587
    SMTP_USERNAME: str | None = None
    SMTP_PASSWORD: str | None = None
    SMTP_FROM_EMAIL: str = "no-reply@school.local"
    SMTP_FROM_NAME: str = "School Portal"
    SMTP_USE_TLS: bool = True
    SMTP_USE_SSL: bool = False
    SMTP_TIMEOUT_SECONDS: int = 10
    EMAIL_PROVIDER: str = "smtp"
    RESEND_API_KEY: str | None = None
    NOTIFICATION_WORKER_ENABLED: bool = True
    NOTIFICATION_WORKER_INTERVAL_SECONDS: int = 10
    RESPONSE_CACHE_TTL_SECONDS: int = 20
    PERF_LOG_REQUESTS: bool = True
    PERF_SLOW_REQUEST_MS: int = 500
    # PERF-04/05/06: optional Redis URL for blocklist cache, CurrentUser cache,
    # and response cache.  Falls back to in-memory if not set or unreachable.
    # Example: redis://localhost:6379/0
    REDIS_URL: str | None = None
    # TTL (seconds) for CurrentUser data cached in Redis (PERF-05)
    CURRENT_USER_CACHE_TTL: int = 60

    # ── Razorpay online fee payments ─────────────────────────────────────
    RAZORPAY_KEY_ID: str | None = None
    RAZORPAY_KEY_SECRET: str | None = None
    RAZORPAY_WEBHOOK_SECRET: str | None = None

    # ── Parent notifications: WhatsApp primary, SMS fallback ─────────────
    WHATSAPP_TOKEN: str | None = None
    WHATSAPP_PHONE_NUMBER_ID: str | None = None
    WHATSAPP_BUSINESS_ACCOUNT_ID: str | None = None
    WHATSAPP_API_VERSION: str = "v18.0"

    SMS_PROVIDER: str = "msg91"
    MSG91_AUTH_KEY: str | None = None
    MSG91_SENDER_ID: str | None = None
    MSG91_TEMPLATE_ID: str | None = None

    AUTO_SEND_PAYMENT_CONFIRMATION: bool = True
    AUTO_SEND_FEE_REMINDERS: bool = True
    AUTO_SEND_LOW_ATTENDANCE_ALERTS: bool = True
    LOW_ATTENDANCE_THRESHOLD_PERCENT: float = 75.0
    PORTAL_PUBLIC_URL: str = "https://iqraschool.in/portal"

    class Config:
        env_file = ".env"
        # Allow extra env vars (e.g. POSTGRES_DB set by docker) without failing
        extra = "ignore"


settings = Settings()
