"""
app/routers/auth.py

SECURITY RISK 1 FIX: Login endpoint that issues JWT access tokens.
Previously the User model existed with password_hash and role columns
but there was no login route, no token issuance, and no middleware —
every single endpoint was open to the network with no authentication.

Endpoints:
  POST /api/v1/auth/login    → { access_token, token_type }
  POST /api/v1/auth/register → create a new admin user (guarded by REGISTRATION_ENABLED)
  POST /api/v1/auth/logout   → revoke the current token (jti added to blocklist)
  GET  /api/v1/auth/me       → return current user info (requires token)
"""

from typing import Optional
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta, timezone
import hashlib
import hmac
import secrets
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from pydantic import BaseModel, EmailStr, Field
from slowapi import Limiter
from slowapi.util import get_remote_address
from sqlalchemy import func, text, or_
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.redis_client import redis_client
from jose import JWTError

from app.core.security import (
    create_access_token,
    decode_access_token,
    get_password_hash,
    verify_password,
)
from app.models.base_models import AcademicYear, AdminLoginOTPChallenge, AuthRefreshSession, Branch, Class, Enrollment, PasswordResetToken, Student, TeacherClassAssignment, TokenBlocklist, User, YearStatusEnum
from app.services.notification_service import notification_service, enqueue_password_reset_email, enqueue_password_reset_sms, enqueue_password_reset_confirmation

router = APIRouter(prefix="/api/v1/auth", tags=["Auth"])

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login")
oauth2_scheme_optional = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login", auto_error=False)

# STEP 4.5 / SEC-09: Rate limiter — key login attempts by (ip, username) so
# brute-force attempts against one account behind a shared NAT do not lock out other users.
limiter = Limiter(key_func=get_remote_address)


def _login_rate_limit_key(request: Request) -> str:
    """Rate-limit key scoped by (client IP, normalized username)."""
    ip = get_remote_address(request)
    form_data = getattr(request, "_form", None)
    username = ""
    if form_data is not None:
        raw_username = form_data.get("username")
        if raw_username:
            username = str(raw_username).strip().lower()
    return f"{ip}:{username}" if username else ip


# ---------------------------------------------------------------------------
# Pydantic schemas (auth-specific, kept here to avoid circular imports)
# ---------------------------------------------------------------------------

class Token(BaseModel):
    requires_2fa: bool = False
    access_token: str
    token_type:   str = "bearer"
    user_id:      int
    user_name:    str
    role:         str
    assigned_class_ids: list[int] = []
    class_teacher_class_ids: list[int] = []
    subject_assignments: list[dict] = []
    linked_student_id: int | None = None
    linked_student_ids: list[int] = []


class UserRegister(BaseModel):
    name:     str
    email:    EmailStr
    password: str = Field(min_length=8)
    role:     str = "admin"
    school_name: str | None = None
    school_address: str | None = None
    school_phone: str | None = None
    academic_year_label: str | None = None
    academic_year_start_date: date | None = None
    academic_year_end_date: date | None = None
    standards: list[str] = []
    divisions: list[str] = []


class UserOut(BaseModel):
    id:       int
    name:     str
    email:    str
    role:     str
    is_active: bool
    assigned_class_ids: list[int] = []
    class_teacher_class_ids: list[int] = []
    subject_assignments: list[dict] = []
    linked_student_id: int | None = None
    linked_student_ids: list[int] = []
    two_factor_enabled: bool = False
    two_factor_channel: str | None = None
    two_factor_destination: str | None = None

    model_config = {"from_attributes": True}


class LoginChallengeResponse(BaseModel):
    requires_2fa: bool = True
    challenge_id: str
    expires_in_seconds: int
    channel: str


class LoginResponse(BaseModel):
    requires_2fa: bool = False
    access_token: str | None = None
    token_type: str = "bearer"
    user_id: int | None = None
    user_name: str | None = None
    role: str | None = None
    assigned_class_ids: list[int] = []
    class_teacher_class_ids: list[int] = []
    subject_assignments: list[dict] = []
    linked_student_id: int | None = None
    linked_student_ids: list[int] = []
    challenge_id: str | None = None
    expires_in_seconds: int | None = None
    channel: str | None = None


class Verify2FARequest(BaseModel):
    challenge_id: str
    otp: str


class CompleteStaffRegistrationRequest(BaseModel):
    registration_token: str
    password: str = Field(min_length=8)

class ForgotPasswordRequest(BaseModel):
    username_or_email: str


class ResetPasswordRequest(BaseModel):
    token: str
    new_password: str = Field(min_length=8)


@dataclass
class CurrentUser:
    id: int
    name: str
    email: str
    role: str
    is_active: bool
    assigned_class_ids: list[int] = field(default_factory=list)
    class_teacher_class_ids: list[int] = field(default_factory=list)
    subject_assignments: list[dict] = field(default_factory=list)
    linked_student_id: int | None = None
    linked_student_ids: list[int] = field(default_factory=list)
    two_factor_enabled: bool = False
    two_factor_channel: str | None = None
    two_factor_destination: str | None = None
    auth_version: int = 1
    session_jti: Optional[str] = None


def build_current_user(db: Session, user: User) -> CurrentUser:
    assigned_class_ids: list[int] = []
    class_teacher_class_ids: list[int] = []
    subject_assignments: list[dict] = []
    linked_student_id = None
    linked_student_ids: list[int] = []

    if user.role == "teacher":
        assignments = (
            db.query(TeacherClassAssignment)
            .filter_by(teacher_id=user.id)
            .all()
        )
        assigned_class_ids = sorted({a.class_id for a in assignments})
        class_teacher_class_ids = sorted({a.class_id for a in assignments if a.subject_id is None})
        subject_assignments = [
            {
                "class_id": a.class_id,
                "academic_year_id": a.academic_year_id,
                "subject_id": a.subject_id,
            }
            for a in assignments
            if a.subject_id is not None
        ]
    elif user.role == "parent":
        students = db.query(Student).filter_by(parent_user_id=user.id).all()
        linked_student_ids = [s.id for s in students]

    return CurrentUser(
        id=user.id,
        name=user.name,
        email=user.email,
        role=user.role,
        is_active=user.is_active,
        assigned_class_ids=assigned_class_ids,
        class_teacher_class_ids=class_teacher_class_ids,
        subject_assignments=subject_assignments,
        linked_student_id=linked_student_id,
        linked_student_ids=linked_student_ids,
        two_factor_enabled=bool(user.two_factor_enabled),
        two_factor_channel=user.two_factor_channel,
        two_factor_destination=user.two_factor_destination,
        auth_version=int(getattr(user, "auth_version", 1) or 1),
    )


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _otp_hmac_key() -> bytes:
    """SEC-07: Return the dedicated OTP HMAC key, falling back to SECRET_KEY."""
    key = settings.OTP_HMAC_KEY or settings.SECRET_KEY
    return key.encode("utf-8")


def _hash_login_otp(challenge_id: str, otp: str) -> str:
    material = f"{challenge_id}:{otp}".encode("utf-8")
    return hmac.new(_otp_hmac_key(), material, hashlib.sha256).hexdigest()


def _hash_refresh_token(raw_token: str) -> str:
    return hmac.new(
        settings.SECRET_KEY.encode("utf-8"),
        raw_token.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def _set_refresh_cookie(response: Response, raw_token: str, expires_at: datetime) -> None:
    max_age = max(0, int((_as_utc(expires_at) - _utcnow()).total_seconds()))
    response.set_cookie(
        settings.REFRESH_COOKIE_NAME,
        raw_token,
        max_age=max_age,
        expires=max_age,
        httponly=True,
        secure=settings.REFRESH_COOKIE_SECURE,
        samesite="lax",
        path="/api/v1/auth",
    )


def clear_refresh_cookie(response: Response) -> None:
    response.delete_cookie(settings.REFRESH_COOKIE_NAME, path="/api/v1/auth")


def create_refresh_session(
    db: Session,
    response: Response,
    user_id: int,
    request: Request | None = None,
    family_id: str | None = None,
    replaced_session: AuthRefreshSession | None = None,
) -> AuthRefreshSession:
    raw_token = secrets.token_urlsafe(48)
    expires_at = _utcnow() + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)
    session = AuthRefreshSession(
        user_id=user_id,
        token_hash=_hash_refresh_token(raw_token),
        family_id=family_id or str(uuid.uuid4()),
        user_agent=((request.headers.get("user-agent") if request else None) or "")[:255] or None,
        ip_address=(request.client.host if request and request.client else None),
        expires_at=expires_at,
    )
    db.add(session)
    db.flush()
    if replaced_session:
        replaced_session.revoked_at = _utcnow()
        replaced_session.replaced_by_session_id = session.id
    _set_refresh_cookie(response, raw_token, expires_at)
    return session


def issue_access_payload(db: Session, user: User) -> Token:
    invalidate_current_user_cache(user.id)
    current_user = build_current_user(db, user)
    token = create_access_token(
        subject=user.id,
        role=user.role,
        expires_delta=timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES),
        extra_claims={"av": int(getattr(user, "auth_version", 1) or 1)},
    )
    return Token(
        requires_2fa=False,
        access_token=token,
        user_id=user.id,
        user_name=user.name,
        role=user.role,
        assigned_class_ids=current_user.assigned_class_ids,
        class_teacher_class_ids=current_user.class_teacher_class_ids,
        subject_assignments=current_user.subject_assignments,
        linked_student_id=current_user.linked_student_id,
        linked_student_ids=current_user.linked_student_ids,
    )


def _create_admin_2fa_challenge(db: Session, user: User) -> LoginChallengeResponse:
    channel = (user.two_factor_channel or "whatsapp").lower()
    if channel not in {"whatsapp", "sms"}:
        raise HTTPException(status_code=422, detail="Invalid admin 2FA channel. Use whatsapp or sms.")
    destination = (user.two_factor_destination or "").strip()
    if not destination:
        raise HTTPException(status_code=422, detail="Admin 2FA destination is not configured.")

    challenge_id = str(uuid.uuid4())
    otp = f"{secrets.randbelow(1_000_000):06d}"
    challenge = AdminLoginOTPChallenge(
        challenge_id=challenge_id,
        user_id=user.id,
        channel=channel,
        destination=destination,
        otp_hash=_hash_login_otp(challenge_id, otp),
        expires_at=_utcnow() + timedelta(minutes=settings.LOGIN_2FA_OTP_EXPIRE_MINUTES),
        max_attempts=settings.LOGIN_2FA_MAX_ATTEMPTS,
    )
    db.add(challenge)
    notification_service.enqueue_otp(
        db,
        channel,
        destination,
        otp,
        {
            "template_name": "admin_login_otp",
            "params": [otp],
            "account_type": "admin",
            "name": user.name,
            "message_type": "template",
        },
    )
    db.commit()
    return LoginChallengeResponse(
        challenge_id=challenge_id,
        expires_in_seconds=settings.LOGIN_2FA_OTP_EXPIRE_MINUTES * 60,
        channel=channel,
    )


# ---------------------------------------------------------------------------
# Redis helpers for blocklist (PERF-04) and CurrentUser cache (PERF-05)
# ---------------------------------------------------------------------------

_BLOCKLIST_PREFIX = "blocklist:"
_CURRENT_USER_PREFIX = "cu:"


def _blocklist_key(jti: str) -> str:
    return f"{_BLOCKLIST_PREFIX}{jti}"


def _current_user_key(user_id: int) -> str:
    return f"{_CURRENT_USER_PREFIX}{user_id}"


def _cache_current_user(user_id: int, cu: "CurrentUser") -> None:
    """Serialize and cache CurrentUser in Redis for CURRENT_USER_CACHE_TTL seconds."""
    import json
    try:
        data = {
            "id": cu.id, "name": cu.name, "email": cu.email,
            "role": cu.role, "is_active": cu.is_active,
            "assigned_class_ids": cu.assigned_class_ids,
            "class_teacher_class_ids": cu.class_teacher_class_ids,
            "subject_assignments": cu.subject_assignments,
            "linked_student_id": cu.linked_student_id,
            "linked_student_ids": cu.linked_student_ids,
            "two_factor_enabled": cu.two_factor_enabled,
            "two_factor_channel": cu.two_factor_channel,
            "two_factor_destination": cu.two_factor_destination,
            "auth_version": cu.auth_version,
        }
        redis_client.set(
            _current_user_key(user_id),
            json.dumps(data),
            ex=settings.CURRENT_USER_CACHE_TTL,
        )
    except Exception:  # noqa: BLE001 — never break auth on cache failure
        pass


def _load_current_user_from_cache(user_id: int) -> "CurrentUser | None":
    """Return a cached CurrentUser or None on cache miss / error."""
    import json
    try:
        raw = redis_client.get(_current_user_key(user_id))
        if raw is None:
            return None
        data = json.loads(raw)
        if "auth_version" not in data:
            return None
        return CurrentUser(
            id=data["id"], name=data["name"], email=data["email"],
            role=data["role"], is_active=data["is_active"],
            assigned_class_ids=data.get("assigned_class_ids", []),
            class_teacher_class_ids=data.get("class_teacher_class_ids", []),
            subject_assignments=data.get("subject_assignments", []),
            linked_student_id=data.get("linked_student_id"),
            linked_student_ids=data.get("linked_student_ids", []),
            two_factor_enabled=data.get("two_factor_enabled", False),
            two_factor_channel=data.get("two_factor_channel"),
            two_factor_destination=data.get("two_factor_destination"),
            auth_version=int(data["auth_version"]),
        )
    except Exception:  # noqa: BLE001 — cache miss is fine
        return None


def invalidate_current_user_cache(user_id: int) -> None:
    """Call this whenever user role/assignments are updated."""
    redis_client.delete(_current_user_key(user_id))


# ---------------------------------------------------------------------------
# Dependency: get the current authenticated user from the token
# ---------------------------------------------------------------------------

def is_jti_revoked(db: Session, jti: str | None, *, exp: float | int | None = None) -> bool:
    """Return True when a token jti is present in Redis or DB TokenBlocklist."""
    if not jti:
        return False
    if redis_client.exists(_blocklist_key(jti)):
        return True
    row = db.query(TokenBlocklist.id, TokenBlocklist.expires_at).filter_by(jti=jti).first()
    if not row:
        return False
    if exp is not None:
        ttl = max(1, int(exp - __import__("time").time()))
    else:
        row_exp = _as_utc(row.expires_at)
        ttl = (
            max(1, int((row_exp - _utcnow()).total_seconds()))
            if row_exp
            else settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60
        )
    redis_client.set(_blocklist_key(jti), "1", ex=ttl)
    return True


def _authenticate_token(
    token: str,
    db: Session,
    *,
    expected_typ: str | None = None,
    expected_resource: str | None = None,
) -> CurrentUser:
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload    = decode_access_token(token)
        if payload.get("purpose") not in (None, "access"):
            raise ValueError("Unsupported token purpose")
        token_typ  = payload.get("typ")
        token_res  = payload.get("resource")
        token_role = payload.get("role")
        token_av   = payload.get("av")
        user_id    = int(payload.get("sub"))
        jti        = payload.get("jti")
    except Exception:
        raise credentials_exception

    if expected_typ is None:
        if token_typ is not None:
            raise credentials_exception
    else:
        if token_typ != expected_typ:
            if token_typ is None:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Scoped download token is required; full access JWTs are not accepted in query parameters.",
                    headers={"WWW-Authenticate": "Bearer"},
                )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Download token does not match this endpoint.",
            )
        if expected_resource is not None and token_res != expected_resource:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Download token does not match this resource.",
            )

    if token_role == "student":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Student portal accounts are no longer supported.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # PERF-04 FIX: Check Redis + DB TokenBlocklist via shared helper.
    if jti and is_jti_revoked(db, jti, exp=payload.get("exp")):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token has been revoked. Please log in again.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        parsed_av = int(token_av) if token_av is not None else None
    except (TypeError, ValueError):
        parsed_av = None
    if parsed_av is None:
        raise credentials_exception

    # PERF-05 FIX: Try to load CurrentUser from Redis cache, verifying role and auth_version.
    cached = _load_current_user_from_cache(user_id)
    if cached is not None:
        if cached.role == "student":
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Student portal accounts are no longer supported.",
                headers={"WWW-Authenticate": "Bearer"},
            )
        if not token_role or cached.role != token_role:
            raise credentials_exception
        if parsed_av < cached.auth_version:
            raise credentials_exception
        if cached.is_active and parsed_av == cached.auth_version:
            return replace(cached, session_jti=jti)

    # Cache miss or newer auth_version: query DB and populate cache for next request.
    user = db.query(User).filter_by(id=user_id, is_active=True).first()
    if user is None or user.role == "student":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Student portal accounts are no longer supported." if user and user.role == "student" else "Could not validate credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not token_role or token_role != user.role:
        raise credentials_exception
    current_av = int(getattr(user, "auth_version", 1) or 1)
    if parsed_av != current_av:
        raise credentials_exception
    cu = build_current_user(db, user)
    _cache_current_user(user_id, cu)
    return replace(cu, session_jti=jti)


def get_current_user(
    token: str = Depends(oauth2_scheme),
    db:    Session = Depends(get_db),
) -> CurrentUser:
    return _authenticate_token(token, db)


def require_role(*allowed_roles: str):
    def dep(current_user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        if current_user.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    "Access denied. Required roles: "
                    f"{', '.join(allowed_roles)}. Your role: {current_user.role}"
                ),
            )
        return current_user

    return dep


def ensure_class_access(current_user: CurrentUser, class_id: int | None) -> None:
    if current_user.role == "teacher" and class_id is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="class_id is required for teacher role",
        )
    if current_user.role == "teacher" and class_id not in current_user.assigned_class_ids:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not assigned to this class",
        )


def ensure_class_teacher_access(current_user: CurrentUser, class_id: int | None) -> None:
    if current_user.role == "teacher" and class_id is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="class_id is required for teacher role",
        )
    if current_user.role == "teacher" and class_id not in current_user.class_teacher_class_ids:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the class teacher can manage attendance for this class",
        )


def ensure_subject_assignment_access(
    current_user: CurrentUser,
    class_id: int | None,
    subject_id: int | None,
) -> None:
    if current_user.role != "teacher":
        return
    has_specific_subjects = any(
        a.get("class_id") == class_id
        for a in current_user.subject_assignments
    )
    if class_id in current_user.class_teacher_class_ids and not has_specific_subjects:
        return
    if not any(
        a.get("class_id") == class_id and a.get("subject_id") == subject_id
        for a in current_user.subject_assignments
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not assigned to this subject for this class",
        )


def ensure_student_access(db: Session, current_user: CurrentUser, student_id: int) -> Student:
    student = db.query(Student).filter_by(id=student_id).first()
    if not student:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Student not found")

    if current_user.role == "admin":
        return student
    if current_user.role == "teacher":
        assigned_ids = current_user.assigned_class_ids or []
        has_access = (
            student.class_id in assigned_ids
            or db.query(Enrollment.id).filter(
                Enrollment.student_id == student.id,
                Enrollment.class_id.in_(assigned_ids or [-1]),
            ).first()
            is not None
        )
        if has_access:
            return student
    if current_user.role == "parent" and student_id in current_user.linked_student_ids:
        return student

    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="You do not have access to this student",
    )


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@router.post("/login", response_model=LoginResponse, summary="Login and receive a JWT token")
@limiter.limit("10/minute", key_func=_login_rate_limit_key)  # STEP 4.5 / SEC-09: Brute-force protection per (ip, username)
def login(
    request: Request,
    response: Response,
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db),
):
    """
    Accepts username (email) + password via standard OAuth2 password form.
    Returns a JWT Bearer token valid for ACCESS_TOKEN_EXPIRE_MINUTES.
    Rate-limited to 10 attempts per minute per (IP, username).
    Also enforces SEC-09 per-account lockout after LOGIN_MAX_FAILURES failures.
    """
    # --- SEC-09: per-account lockout check ---
    # Key is based on the normalized username (email) so rotating IPs can't bypass it.
    normalized_username = form_data.username.strip().lower()
    lockout_key = f"login_failures:{normalized_username}"
    failure_count_raw = redis_client.get(lockout_key)
    failure_count = int(failure_count_raw) if failure_count_raw else 0
    if failure_count >= settings.LOGIN_MAX_FAILURES:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Account temporarily locked due to too many failed login attempts. Try again later.",
        )

    user = db.query(User).filter(
        func.lower(User.email) == normalized_username,
        User.is_active.is_(True),
    ).first()

    if not user or not verify_password(form_data.password, user.password_hash):
        # Increment failure counter; reset TTL on each failure
        new_count = failure_count + 1
        redis_client.set(lockout_key, str(new_count), ex=settings.LOGIN_LOCKOUT_SECONDS)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # Successful authentication: clear failure counter
    redis_client.delete(lockout_key)

    if user.role == "admin" and user.two_factor_enabled:
        challenge = _create_admin_2fa_challenge(db, user)
        return LoginResponse(
            requires_2fa=True,
            challenge_id=challenge.challenge_id,
            expires_in_seconds=challenge.expires_in_seconds,
            channel=challenge.channel,
        )

    token_payload = issue_access_payload(db, user)
    create_refresh_session(db, response, user.id, request)
    db.commit()
    current_user = build_current_user(db, user)
    return LoginResponse(
        requires_2fa=False,
        access_token=token_payload.access_token,
        user_id=user.id,
        user_name=user.name,
        role=user.role,
        assigned_class_ids=current_user.assigned_class_ids,
        class_teacher_class_ids=current_user.class_teacher_class_ids,
        subject_assignments=current_user.subject_assignments,
        linked_student_id=current_user.linked_student_id,
        linked_student_ids=current_user.linked_student_ids,
    )


@router.post("/verify-2fa", response_model=Token, summary="Verify admin login OTP and issue JWT")
@limiter.limit("10/minute")
def verify_login_2fa(
    request: Request,
    response: Response,
    data: Verify2FARequest,
    db: Session = Depends(get_db),
):
    challenge = (
        db.query(AdminLoginOTPChallenge)
        .filter_by(challenge_id=data.challenge_id)
        .first()
    )
    now = _utcnow()
    if not challenge or challenge.verified_at is not None or _as_utc(challenge.expires_at) <= now:
        raise HTTPException(status_code=400, detail="2FA challenge expired. Please login again.")
    if challenge.attempt_count >= challenge.max_attempts:
        raise HTTPException(status_code=429, detail="Too many OTP attempts. Please login again.")

    challenge.attempt_count += 1
    expected = _hash_login_otp(challenge.challenge_id, data.otp.strip())
    if not hmac.compare_digest(challenge.otp_hash, expected):
        db.commit()
        raise HTTPException(status_code=400, detail="Invalid OTP")

    user = db.query(User).filter_by(id=challenge.user_id, is_active=True).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    challenge.verified_at = now
    token_payload = issue_access_payload(db, user)
    create_refresh_session(db, response, user.id, request)
    db.commit()
    return token_payload


@router.post(
    "/register",
    response_model=UserOut,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new admin user (first-run setup only)",
)
def register(data: UserRegister, db: Session = Depends(get_db)):
    """
    Create the first admin account.

    STEP 1.2 FIX: Guarded by the REGISTRATION_ENABLED setting (default false).
    Set REGISTRATION_ENABLED=true in .env only during first-run setup, then
    disable immediately after creating the initial admin account.
    """
    if not settings.REGISTRATION_ENABLED:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                "Registration is disabled. "
                "Set REGISTRATION_ENABLED=true in .env for first-run setup only."
            ),
        )

    if data.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only admin role can be created via this bootstrap endpoint.",
        )

    if db.bind.dialect.name == "postgresql":
        db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": 41001})

    if db.query(User.id).first() is not None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                "Registration bootstrap is allowed only when no users exist. "
                "Use admin user management endpoints after initial setup."
            ),
        )

    normalized_email = str(data.email).strip().lower()
    existing = db.query(User).filter(func.lower(User.email) == normalized_email).first()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"User with email '{normalized_email}' already exists",
        )

    user = User(
        name=data.name,
        email=normalized_email,
        password_hash=get_password_hash(data.password),
        role=data.role,
        is_active=True,
    )
    db.add(user)
    branch = None
    if data.school_name:
        branch = Branch(
            name=data.school_name.strip(),
            address=data.school_address,
            phone=data.school_phone,
            is_active=True,
        )
        db.add(branch)
        db.flush()
        user.branch_id = branch.id

    if data.academic_year_label and data.academic_year_start_date and data.academic_year_end_date:
        academic_year = AcademicYear(
            label=data.academic_year_label,
            start_date=data.academic_year_start_date,
            end_date=data.academic_year_end_date,
            is_current=True,
            status=YearStatusEnum.active,
            branch_id=branch.id if branch else None,
        )
        db.add(academic_year)
        db.flush()
        standards = [s.strip() for s in data.standards if s.strip()] or ["1"]
        divisions = [d.strip().upper() for d in data.divisions if d.strip()] or ["A"]
        for standard in standards:
            for division in divisions:
                db.add(Class(
                    name=standard,
                    division=division,
                    academic_year_id=academic_year.id,
                    branch_id=branch.id if branch else None,
                ))
    db.commit()
    db.refresh(user)
    return user


@router.post("/complete-registration", response_model=Token, summary="Complete staff registration from an invite link")
def complete_staff_registration(
    request: Request,
    response: Response,
    data: CompleteStaffRegistrationRequest,
    db: Session = Depends(get_db),
):
    try:
        payload = decode_access_token(data.registration_token)
    except JWTError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Registration link is invalid or expired.") from exc

    if payload.get("purpose") != "staff_registration":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Registration link is invalid.")

    try:
        user_id = int(payload.get("sub"))
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Registration link is invalid.") from exc

    user = db.query(User).filter_by(id=user_id).with_for_update().first()
    if not user or user.role != "teacher":
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Teacher account not found.")
    if payload.get("email") and payload.get("email") != user.email:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Registration link no longer matches this account.")
    if user.is_active:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="This account is already active. Please log in.")

    user.password_hash = get_password_hash(data.password)
    user.is_active = True
    token_payload = issue_access_payload(db, user)
    create_refresh_session(db, response, user.id, request)
    db.commit()
    return token_payload


@router.get("/register-status", summary="Registration UI status")
def register_status(db: Session = Depends(get_db)):
    return {
        "enabled": settings.REGISTRATION_ENABLED,
        "has_users": db.query(User.id).first() is not None,
    }


@router.post("/refresh", response_model=Token, summary="Rotate the HttpOnly refresh token and issue a new access token")
def refresh_session(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    raw_token = request.cookies.get(settings.REFRESH_COOKIE_NAME)
    if not raw_token:
        clear_refresh_cookie(response)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh session missing")

    now = _utcnow()
    token_hash = _hash_refresh_token(raw_token)
    session = (
        db.query(AuthRefreshSession)
        .filter_by(token_hash=token_hash)
        .with_for_update()
        .first()
    )
    if not session or session.revoked_at is not None or _as_utc(session.expires_at) <= now:
        if session:
            db.query(AuthRefreshSession).filter_by(family_id=session.family_id).update({"revoked_at": now})
            db.commit()
        clear_refresh_cookie(response)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh session expired")

    user = db.query(User).filter_by(id=session.user_id, is_active=True).first()
    if not user:
        session.revoked_at = now
        db.commit()
        clear_refresh_cookie(response)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User session no longer valid")

    session.last_used_at = now
    payload = issue_access_payload(db, user)
    create_refresh_session(db, response, user.id, request, family_id=session.family_id, replaced_session=session)
    db.commit()
    return payload


@router.post("/logout", summary="Revoke the current access token")
def logout(
    response: Response,
    request: Request,
    token: str = Depends(oauth2_scheme),
    db:    Session = Depends(get_db),
):
    """
    STEP 4.7: Add the token's jti to the blocklist so it can no longer be used,
    even if it hasn't expired yet. Clients should discard the token locally too.
    """
    try:
        payload = decode_access_token(token)
        jti = payload.get("jti")
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token",
        )

    if not jti:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Token does not contain a jti claim and cannot be revoked.",
        )

    exp = payload.get("exp")
    expires_at = (
        datetime.fromtimestamp(exp, tz=timezone.utc)
        if isinstance(exp, (int, float))
        else datetime.now(timezone.utc) + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    )

    if not db.query(TokenBlocklist).filter_by(jti=jti).first():
        db.add(TokenBlocklist(jti=jti, expires_at=expires_at))

    # PERF-04: Also cache in Redis so the next request hits Redis, not DB.
    ttl = max(1, int((expires_at - datetime.now(timezone.utc)).total_seconds()))
    redis_client.set(_blocklist_key(jti), "1", ex=ttl)

    # Invalidate CurrentUser cache (PERF-05) so stale data isn't served.
    try:
        user_id = int(payload.get("sub", 0))
        if user_id:
            invalidate_current_user_cache(user_id)
    except (TypeError, ValueError):
        pass

    raw_refresh = request.cookies.get(settings.REFRESH_COOKIE_NAME)
    if raw_refresh:
        refresh = db.query(AuthRefreshSession).filter_by(token_hash=_hash_refresh_token(raw_refresh)).first()
        if refresh and refresh.revoked_at is None:
            refresh.revoked_at = datetime.now(timezone.utc)
    db.commit()
    clear_refresh_cookie(response)

    return {"message": "Successfully logged out"}


@router.get("/me", response_model=UserOut, summary="Get current user info")
def get_me(current_user: CurrentUser = Depends(get_current_user)):
    """Return the profile of the currently authenticated user."""
    return current_user


@router.post("/forgot-password", status_code=status.HTTP_202_ACCEPTED)
@limiter.limit("5/minute")
def forgot_password(
    request: Request,
    payload: ForgotPasswordRequest,
    db: Session = Depends(get_db)
):
    # Lookup user by email (case-insensitive)
    normalized_email = payload.username_or_email.strip().lower()
    user = db.query(User).filter(
        func.lower(User.email) == normalized_email
    ).first()

    # We return 202 immediately to prevent user enumeration
    if not user or not user.is_active:
        return {"message": "If that account exists, a reset link has been sent."}

    # Invalidate existing unexpired tokens
    now = datetime.now(timezone.utc)
    db.query(PasswordResetToken).filter(
        PasswordResetToken.user_id == user.id,
        PasswordResetToken.used_at == None,
        PasswordResetToken.expires_at > now
    ).update({"used_at": now}, synchronize_session=False)
    
    # Generate new token
    raw_token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(raw_token.encode()).hexdigest()
    
    expires_at = now + timedelta(minutes=15)
    
    reset_token = PasswordResetToken(
        user_id=user.id,
        token_hash=token_hash,
        expires_at=expires_at,
        ip_address=request.client.host if request.client else None
    )
    db.add(reset_token)
    db.flush()

    frontend_url = settings.FRONTEND_URL.rstrip("/")
    reset_link = f"{frontend_url}/reset-password?token={raw_token}"

    if user.email and settings.PASSWORD_RESET_CHANNEL_EMAIL:
        enqueue_password_reset_email(db, user.email, reset_link)
    elif getattr(user, 'phone', None) and settings.PASSWORD_RESET_CHANNEL_SMS:
        enqueue_password_reset_sms(db, getattr(user, 'phone', None), reset_link)

    db.commit()
    return {"message": "If that account exists, a reset link has been sent."}


@router.post("/reset-password", status_code=status.HTTP_200_OK)
@limiter.limit("5/minute")
def reset_password(
    request: Request,
    payload: ResetPasswordRequest,
    db: Session = Depends(get_db)
):
    token_hash = hashlib.sha256(payload.token.encode()).hexdigest()
    now = datetime.now(timezone.utc)
    
    reset_token = db.query(PasswordResetToken).filter(
        PasswordResetToken.token_hash == token_hash
    ).first()

    if not reset_token or reset_token.used_at is not None or _as_utc(reset_token.expires_at) < now:
        raise HTTPException(status_code=400, detail="Invalid or expired reset token")

    user = db.query(User).filter(User.id == reset_token.user_id).first()
    if not user or not user.is_active:
        raise HTTPException(status_code=400, detail="Invalid or expired reset token")

    # Update password and rotate auth_version so all pre-reset JWTs are rejected
    user.password_hash = get_password_hash(payload.new_password)
    user.auth_version = int(getattr(user, "auth_version", 1) or 1) + 1
    invalidate_current_user_cache(user.id)
    
    # Mark token as used
    reset_token.used_at = now

    # Also invalidate all active refresh sessions to force re-login everywhere
    db.query(AuthRefreshSession).filter(
        AuthRefreshSession.user_id == user.id,
        AuthRefreshSession.revoked_at == None
    ).update({"revoked_at": now}, synchronize_session=False)

    enqueue_password_reset_confirmation(db, user.email, getattr(user, 'phone', None))
    db.commit()

    return {"message": "Password successfully reset"}
