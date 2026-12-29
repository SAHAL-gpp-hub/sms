from datetime import date, datetime, timedelta, timezone
import json
import secrets
from typing import Optional, Union

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from pydantic import BaseModel, EmailStr, Field, field_validator
from sqlalchemy.exc import IntegrityError
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.config import settings
from app.core.security import create_access_token, get_password_hash
from app.models.base_models import AcademicYear, AuditLog, AuditOperationEnum, AuthRefreshSession, Branch, Class, CorrectionRequestStatusEnum, DataAuditActionEnum, NotificationOutbox, ProfileCorrectionRequest, Student, StudentActivationRequest, StudentStatusEnum, Subject, TeacherClassAssignment, User
from app.routers.auth import CurrentUser, invalidate_current_user_cache, require_role
from app.services.audit_service import log_data_change, model_snapshot
from app.services import student_activation_service
from app.services.notification_service import process_pending_notifications, process_pending_notifications_once


router = APIRouter(prefix="/api/v1/admin", tags=["Admin Users"])

VALID_ROLES = {"admin", "teacher", "parent"}
CORRECTION_FIELDS = {
    "name_en", "name_gu", "dob", "contact", "address",
    "father_name", "mother_name", "guardian_email", "guardian_phone",
}


class AdminUserCreate(BaseModel):
    name: str
    email: EmailStr
    password: Optional[str] = Field(default=None, min_length=8)
    role: str
    is_active: bool = True
    branch_id: Optional[int] = None
    send_invite: bool = False

    @field_validator("role")
    @classmethod
    def validate_role(cls, value: str) -> str:
        if value not in VALID_ROLES:
            raise ValueError("Role must be admin, teacher, or parent")
        return value


class SecondaryAdminCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    email: EmailStr
    password: str = Field(..., min_length=8)
    branch_id: Optional[int] = None
    reason: Optional[str] = Field(default=None, max_length=255)


class AdminUserUpdate(BaseModel):
    name: Optional[str] = None
    email: Optional[EmailStr] = None
    is_active: Optional[bool] = None
    role: Optional[str] = None
    branch_id: Optional[int] = None

    @field_validator("role")
    @classmethod
    def validate_role(cls, value: Optional[str]) -> Optional[str]:
        if value is not None and value not in VALID_ROLES:
            raise ValueError("Role must be admin, teacher, or parent")
        return value


class AdminUserOut(BaseModel):
    id: int
    name: str
    email: str
    role: str
    is_active: bool
    branch_id: Optional[int] = None
    two_factor_enabled: bool = False
    two_factor_channel: Optional[str] = None
    two_factor_destination: Optional[str] = None
    invitation_url: Optional[str] = None
    invite_status: Optional[str] = None
    last_invite_sent_at: Optional[datetime] = None
    can_resend_invite: bool = False

    model_config = {"from_attributes": True}


class AdminUserPageOut(BaseModel):
    items: list[AdminUserOut]
    total: int
    total_pages: int
    page: int
    page_size: int
    role_counts: dict[str, int]


class StaffInviteResponse(BaseModel):
    user_id: int
    email: str
    invitation_url: str
    queued: bool = True
    expires_in_days: int = 7


class StaffInviteFailure(BaseModel):
    user_id: int
    email: str
    error: str


class BulkStaffInviteResponse(BaseModel):
    queued: int
    skipped_active: int
    failed: int
    failures: list[StaffInviteFailure]


def _public_base_url() -> str:
    return settings.PORTAL_PUBLIC_URL.rstrip("/")


def _build_staff_invite_url(user: User) -> str:
    token = create_access_token(
        subject=user.id,
        role=user.role,
        expires_delta=timedelta(days=7),
        extra_claims={
            "purpose": "staff_registration",
            "email": user.email,
        },
    )
    return f"{_public_base_url()}/complete-registration?token={token}"


def _queue_staff_invite_email(db: Session, user: User, invite_url: str) -> None:
    db.add(NotificationOutbox(
        provider="email",
        destination=user.email,
        subject="Complete your teacher account registration",
        body=(
            f"Hello {user.name},\n\n"
            "Your school teacher account has been created. Use this secure link to set your password:\n"
            f"{invite_url}\n\n"
            "This link expires in 7 days. If you did not expect this, contact the school office."
        ),
        payload={
            "purpose": "staff_registration",
            "user_id": user.id,
            "role": user.role,
            "invite_url": invite_url,
        },
    ))


def _latest_staff_invite(db: Session, user_id: int) -> NotificationOutbox | None:
    return (
        db.query(NotificationOutbox)
        .filter(NotificationOutbox.payload["purpose"].as_string() == "staff_registration")
        .filter(NotificationOutbox.payload["user_id"].as_integer() == user_id)
        .order_by(NotificationOutbox.created_at.desc(), NotificationOutbox.id.desc())
        .first()
    )


def _batch_latest_staff_invites(db: Session, users) -> dict[int, NotificationOutbox]:
    """
    C5 fix: fetch the latest staff_registration invite for every teacher in
    `users` in a single query, returning {user_id: NotificationOutbox}.

    Order by (user_id, created_at desc, id desc) then keep the first row per
    user_id — equivalent to _latest_staff_invite() per user, but in one query.
    """
    teacher_ids = [u.id for u in users if getattr(u, "role", None) == "teacher"]
    if not teacher_ids:
        return {}
    rows = (
        db.query(NotificationOutbox)
        .filter(
            NotificationOutbox.payload["purpose"].as_string() == "staff_registration",
            NotificationOutbox.payload["user_id"].as_integer().in_(teacher_ids),
        )
        .order_by(
            NotificationOutbox.payload["user_id"].as_integer(),
            NotificationOutbox.created_at.desc(),
            NotificationOutbox.id.desc(),
        )
        .all()
    )
    latest: dict[int, NotificationOutbox] = {}
    for row in rows:
        uid = row.payload.get("user_id")
        if uid is not None and uid not in latest:
            latest[uid] = row
    return latest


def _user_out(db: Session, user: User, invitation_url: str | None = None, latest_invite: NotificationOutbox | None = None) -> AdminUserOut:
    out = AdminUserOut.model_validate(user)
    out.invitation_url = invitation_url
    if user.role == "teacher":
        # C5 fix: callers may pass a pre-fetched latest_invite so listing N
        # teachers doesn't fire N individual _latest_staff_invite() queries.
        if latest_invite is None:
            latest_invite = _latest_staff_invite(db, user.id)
        out.invite_status = "active" if user.is_active else "pending"
        out.last_invite_sent_at = latest_invite.created_at if latest_invite else None
        out.can_resend_invite = not user.is_active
    return out


def _queue_staff_invite_for_user(db: Session, user: User) -> str:
    invite_url = _build_staff_invite_url(user)
    _queue_staff_invite_email(db, user, invite_url)
    return invite_url


class CorrectionResolveRequest(BaseModel):
    status: str
    admin_note: Optional[str] = None

    @field_validator("status")
    @classmethod
    def validate_status(cls, value: str) -> str:
        if value not in {"approved", "rejected"}:
            raise ValueError("Status must be approved or rejected")
        return value

    model_config = {"from_attributes": True}


class PasswordResetRequest(BaseModel):
    new_password: str = Field(min_length=8)


class AdminTwoFactorUpdate(BaseModel):
    enabled: bool
    channel: Optional[str] = None
    destination: Optional[str] = None

    @field_validator("channel")
    @classmethod
    def validate_channel(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return value
        value = value.lower().strip()
        if value not in {"whatsapp", "sms"}:
            raise ValueError("channel must be whatsapp or sms")
        return value


class TeacherAssignmentCreate(BaseModel):
    class_id: int
    academic_year_id: int
    subject_id: Optional[int] = None


class TeacherAssignmentOut(BaseModel):
    id: int
    teacher_id: int
    class_id: int
    academic_year_id: int
    subject_id: Optional[int]

    model_config = {"from_attributes": True}


class PortalLinkRequest(BaseModel):
    user_id: int
    student_id: int
    role: str

    @field_validator("role")
    @classmethod
    def validate_portal_role(cls, value: str) -> str:
        if value != "parent":
            raise ValueError("Role must be parent")
        return value


class BranchCreate(BaseModel):
    name: str
    address: Optional[str] = None
    phone: Optional[str] = None
    gseb_affiliation_no: Optional[str] = None
    is_active: bool = True


class BranchOut(BaseModel):
    id: int
    name: str
    address: Optional[str] = None
    phone: Optional[str] = None
    gseb_affiliation_no: Optional[str] = None
    is_active: bool

    model_config = {"from_attributes": True}


@router.post(
    "/users",
    response_model=AdminUserOut,
    status_code=status.HTTP_201_CREATED,
)
def create_user(
    data: AdminUserCreate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    _: CurrentUser = Depends(require_role("admin")),
):
    if data.role == "admin":
        raise HTTPException(status_code=403, detail="Use the bootstrap or a dedicated privilege workflow to create admins")
    if data.send_invite and data.role != "teacher":
        raise HTTPException(status_code=422, detail="Registration links are available for teacher accounts.")
    if not data.send_invite and not data.password:
        raise HTTPException(status_code=422, detail="Password is required unless a registration link is sent.")

    user = User(
        name=data.name,
        email=data.email,
        password_hash=get_password_hash(data.password or secrets.token_urlsafe(32)),
        role=data.role,
        is_active=False if data.send_invite else data.is_active,
        branch_id=data.branch_id if data.branch_id is not None else settings.DEFAULT_BRANCH_ID,
    )
    db.add(user)
    invite_url = None
    try:
        db.flush()
        if data.send_invite:
            invite_url = _build_staff_invite_url(user)
            _queue_staff_invite_email(db, user, invite_url)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="User email already exists") from exc
    if data.send_invite:
        background_tasks.add_task(process_pending_notifications_once)
    db.refresh(user)
    return _user_out(db, user, invite_url)


@router.post(
    "/secondary-admins",
    response_model=AdminUserOut,
    status_code=status.HTTP_201_CREATED,
)
def create_secondary_admin(
    data: SecondaryAdminCreate,
    db: Session = Depends(get_db),
    current_user: CurrentUser = Depends(require_role("admin")),
):
    """Dedicated admin-only workflow to provision a secondary admin with full audit logging."""
    clean_name = data.name.strip()
    if not clean_name:
        raise HTTPException(status_code=422, detail="Name is required")
    user = User(
        name=clean_name,
        email=str(data.email).strip().lower(),
        password_hash=get_password_hash(data.password),
        role="admin",
        is_active=True,
        branch_id=data.branch_id if data.branch_id is not None else settings.DEFAULT_BRANCH_ID,
    )
    db.add(user)
    try:
        db.flush()
        log_data_change(
            db,
            user_id=current_user.id,
            action=DataAuditActionEnum.create,
            table_name="users",
            record_id=user.id,
            old_value=None,
            new_value={
                "id": user.id,
                "name": user.name,
                "email": user.email,
                "role": user.role,
                "is_active": user.is_active,
                "branch_id": user.branch_id,
                "created_by_admin_id": current_user.id,
                "reason": data.reason.strip() if data.reason else None,
            },
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="User email already exists") from exc
    db.refresh(user)
    return _user_out(db, user)


@router.get("/users", response_model=Union[AdminUserPageOut, list[AdminUserOut]])
def list_users(
    role: Optional[str] = Query(None),
    is_active: Optional[bool] = Query(None),
    search: Optional[str] = Query(None),
    page: Optional[int] = Query(None, ge=1),
    page_size: Optional[int] = Query(None, ge=1),
    db: Session = Depends(get_db),
    _: CurrentUser = Depends(require_role("admin")),
):
    query = db.query(User)
    if role:
        query = query.filter(User.role == role)
    if is_active is not None:
        query = query.filter(User.is_active == is_active)
    if search:
        search_query = f"%{search.strip()}%"
        query = query.filter(
            (User.name.ilike(search_query)) | (User.email.ilike(search_query))
        )
    
    query = query.order_by(User.name)
    
    if page is not None or page_size is not None:
        p = page or 1
        ps = page_size or 20

        total = query.count()
        total_pages = (total + ps - 1) // ps if total > 0 else 0

        items = query.offset((p - 1) * ps).limit(ps).all()

        # L2 fix: apply the same role/active/search filters to role_counts
        # so the numbers match what's actually shown on the page.
        rc_query = db.query(User.role, func.count(User.id))
        if role:
            rc_query = rc_query.filter(User.role == role)
        if is_active is not None:
            rc_query = rc_query.filter(User.is_active == is_active)
        if search:
            rc_query = rc_query.filter(
                (User.name.ilike(search_query)) | (User.email.ilike(search_query))
            )
        role_counts = rc_query.group_by(User.role).all()

        # C5 fix: batch-load the latest staff-registration invite for the
        # teachers on this page in ONE query instead of one per teacher.
        latest_invites = _batch_latest_staff_invites(db, items)

        return {
            "items": [_user_out(db, user, latest_invite=latest_invites.get(user.id)) for user in items],
            "total": total,
            "total_pages": total_pages,
            "page": p,
            "page_size": ps,
            "role_counts": {role: count for role, count in role_counts},
        }

    # C5 fix: batch-load invites for the unpaginated path too.
    latest_invites = _batch_latest_staff_invites(db, query.all())
    return [_user_out(db, user, latest_invite=latest_invites.get(user.id)) for user in query.all()]


@router.get("/users/{user_id}", response_model=AdminUserOut)
def get_user(
    user_id: int,
    db: Session = Depends(get_db),
    _: CurrentUser = Depends(require_role("admin")),
):
    user = db.query(User).filter_by(id=user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    return _user_out(db, user)


@router.put("/users/{user_id}", response_model=AdminUserOut)
def update_user(
    user_id: int,
    data: AdminUserUpdate,
    db: Session = Depends(get_db),
    current_user: CurrentUser = Depends(require_role("admin")),
):
    user = db.query(User).filter_by(id=user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    updates = data.model_dump(exclude_unset=True)
    role_changed = "role" in updates and updates["role"] != user.role
    deactivated = "is_active" in updates and updates["is_active"] is False and user.is_active
    if role_changed:
        if user.role == "admin":
            raise HTTPException(status_code=403, detail="Admin roles cannot be changed through this endpoint")
        if updates["role"] == "admin":
            raise HTTPException(status_code=403, detail="Use a dedicated privilege workflow to create admins")
        if user.id == current_user.id:
            raise HTTPException(status_code=403, detail="You cannot change your own role")

    for key, value in updates.items():
        setattr(user, key, value)
    if role_changed or deactivated:
        user.auth_version = int(getattr(user, "auth_version", 1) or 1) + 1
        db.query(AuthRefreshSession).filter(
            AuthRefreshSession.user_id == user.id,
            AuthRefreshSession.revoked_at.is_(None),
        ).update({"revoked_at": datetime.now(timezone.utc)}, synchronize_session=False)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="User email already exists") from exc
    invalidate_current_user_cache(user.id)
    db.refresh(user)
    return _user_out(db, user)


@router.post("/users/{user_id}/resend-invite", response_model=StaffInviteResponse)
def resend_staff_invite(
    user_id: int,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    _: CurrentUser = Depends(require_role("admin")),
):
    user = db.query(User).filter_by(id=user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    if user.role != "teacher":
        raise HTTPException(status_code=422, detail="Registration links can only be resent for teachers")
    if user.is_active:
        raise HTTPException(status_code=409, detail="Teacher account is already active")
    invite_url = _queue_staff_invite_for_user(db, user)
    db.commit()
    background_tasks.add_task(process_pending_notifications_once)
    return StaffInviteResponse(user_id=user.id, email=user.email, invitation_url=invite_url)


@router.post("/teachers/resend-pending-invites", response_model=BulkStaffInviteResponse)
def resend_pending_staff_invites(
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    _: CurrentUser = Depends(require_role("admin")),
):
    teachers = db.query(User).filter_by(role="teacher").order_by(User.name).all()
    queued = 0
    skipped_active = 0
    failures: list[StaffInviteFailure] = []
    for teacher in teachers:
        if teacher.is_active:
            skipped_active += 1
            continue
        try:
            _queue_staff_invite_for_user(db, teacher)
            queued += 1
        except Exception as exc:  # noqa: BLE001 - collect per-teacher failures for the admin response
            failures.append(StaffInviteFailure(user_id=teacher.id, email=teacher.email, error=str(exc)))
    if queued:
        db.commit()
        background_tasks.add_task(process_pending_notifications_once)
    return BulkStaffInviteResponse(
        queued=queued,
        skipped_active=skipped_active,
        failed=len(failures),
        failures=failures,
    )


@router.put("/users/{user_id}/2fa", response_model=AdminUserOut)
def update_user_2fa(
    user_id: int,
    data: AdminTwoFactorUpdate,
    db: Session = Depends(get_db),
    _: CurrentUser = Depends(require_role("admin")),
):
    user = db.query(User).filter_by(id=user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    if user.role != "admin":
        raise HTTPException(status_code=422, detail="2FA settings are only available for admin users")

    user.two_factor_enabled = data.enabled
    if data.enabled:
        if not data.channel or not data.destination:
            raise HTTPException(status_code=422, detail="channel and destination are required when enabling 2FA")
        user.two_factor_channel = data.channel
        user.two_factor_destination = data.destination.strip()
    else:
        user.two_factor_channel = None
        user.two_factor_destination = None
    db.commit()
    invalidate_current_user_cache(user.id)
    db.refresh(user)
    return user


@router.post("/users/{user_id}/reset-password")
def reset_password(
    user_id: int,
    data: PasswordResetRequest,
    db: Session = Depends(get_db),
    _: CurrentUser = Depends(require_role("admin")),
):
    user = db.query(User).filter_by(id=user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    user.password_hash = get_password_hash(data.new_password)
    user.auth_version = int(getattr(user, "auth_version", 1) or 1) + 1
    db.query(AuthRefreshSession).filter(
        AuthRefreshSession.user_id == user.id,
        AuthRefreshSession.revoked_at.is_(None),
    ).update({"revoked_at": datetime.now(timezone.utc)}, synchronize_session=False)
    db.commit()
    invalidate_current_user_cache(user.id)
    return {"message": "Password reset successfully"}


@router.delete("/users/{user_id}")
def delete_user(
    user_id: int,
    db: Session = Depends(get_db),
    _: CurrentUser = Depends(require_role("admin")),
):
    user = db.query(User).filter_by(id=user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    user.is_active = False
    user.auth_version = int(getattr(user, "auth_version", 1) or 1) + 1
    db.query(AuthRefreshSession).filter(
        AuthRefreshSession.user_id == user.id,
        AuthRefreshSession.revoked_at.is_(None),
    ).update({"revoked_at": datetime.now(timezone.utc)}, synchronize_session=False)
    db.commit()
    invalidate_current_user_cache(user.id)
    return {"message": "User deactivated successfully"}


@router.delete("/users/{user_id}/invite")
def delete_pending_invite(
    user_id: int,
    db: Session = Depends(get_db),
    _: CurrentUser = Depends(require_role("admin")),
):
    """Permanently delete a pending/inactive invited account that has no school records."""
    from app.models.base_models import (
        DataAuditLog,
        Homework,
        HomeworkActivityLog,
        HomeworkCompletion,
        NotificationLog,
        OperationJob,
        PortalActivationInvite,
        ImportBatch,
    )

    user = db.query(User).filter_by(id=user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    if user.is_active:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Active users cannot be permanently deleted. Deactivate them instead.",
        )

    # Guard against deleting an account that already owns real records
    has_assignments = db.query(TeacherClassAssignment).filter_by(teacher_id=user.id).first() is not None
    has_homework = db.query(Homework).filter_by(teacher_id=user.id).first() is not None
    has_hw_completion = db.query(HomeworkCompletion).filter_by(completed_by_user_id=user.id).first() is not None
    has_hw_activity = db.query(HomeworkActivityLog).filter_by(user_id=user.id).first() is not None
    has_correction = db.query(ProfileCorrectionRequest).filter_by(requested_by_user_id=user.id).first() is not None
    if has_assignments or has_homework or has_hw_completion or has_hw_activity or has_correction:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This account has linked school records and cannot be permanently deleted.",
        )

    # Clear nullable references before deleting the user row
    db.query(Student).filter_by(parent_user_id=user.id).update({"parent_user_id": None}, synchronize_session=False)
    db.query(ImportBatch).filter_by(created_by_user_id=user.id).update({"created_by_user_id": None}, synchronize_session=False)
    db.query(Homework).filter_by(deleted_by=user.id).update({"deleted_by": None}, synchronize_session=False)
    db.query(AuditLog).filter_by(performed_by=user.id).update({"performed_by": None}, synchronize_session=False)
    db.query(PortalActivationInvite).filter_by(created_by_user_id=user.id).update({"created_by_user_id": None}, synchronize_session=False)
    db.query(NotificationLog).filter_by(sender_user_id=user.id).update({"sender_user_id": None}, synchronize_session=False)
    db.query(DataAuditLog).filter_by(user_id=user.id).update({"user_id": None}, synchronize_session=False)
    db.query(OperationJob).filter_by(actor_user_id=user.id).update({"actor_user_id": None}, synchronize_session=False)
    db.query(ProfileCorrectionRequest).filter_by(resolved_by_user_id=user.id).update({"resolved_by_user_id": None}, synchronize_session=False)

    email = user.email
    db.delete(user)
    db.commit()
    invalidate_current_user_cache(user_id)
    return {"message": f"Deleted pending invite for {email}"}


@router.post(
    "/teachers/{teacher_id}/assign-class",
    response_model=TeacherAssignmentOut,
    status_code=status.HTTP_201_CREATED,
)
def assign_teacher_class(
    teacher_id: int,
    data: TeacherAssignmentCreate,
    db: Session = Depends(get_db),
    _: CurrentUser = Depends(require_role("admin")),
):
    teacher = db.query(User).filter_by(id=teacher_id, role="teacher").first()
    if not teacher:
        raise HTTPException(status_code=404, detail="Teacher user not found")
    cls = db.query(Class).filter_by(id=data.class_id).first()
    if not cls:
        raise HTTPException(status_code=404, detail="Class not found")
    year = db.query(AcademicYear).filter_by(id=data.academic_year_id).first()
    if not year:
        raise HTTPException(status_code=404, detail="Academic year not found")
    if cls.academic_year_id and cls.academic_year_id != data.academic_year_id:
        raise HTTPException(
            status_code=422,
            detail="Assignment academic year must match the selected class",
        )
    if data.subject_id is not None:
        subject = db.query(Subject).filter_by(id=data.subject_id).first()
        if not subject:
            raise HTTPException(status_code=404, detail="Subject not found")
        if subject.class_id != data.class_id:
            raise HTTPException(
                status_code=422,
                detail="Subject must belong to the selected class",
            )
    duplicate_query = db.query(TeacherClassAssignment).filter_by(
        teacher_id=teacher_id,
        class_id=data.class_id,
        academic_year_id=data.academic_year_id,
    )
    if data.subject_id is None:
        duplicate_query = duplicate_query.filter(TeacherClassAssignment.subject_id.is_(None))
    else:
        duplicate_query = duplicate_query.filter(TeacherClassAssignment.subject_id == data.subject_id)
    if duplicate_query.first():
        raise HTTPException(status_code=409, detail="Teacher assignment already exists")
    assignment = TeacherClassAssignment(
        teacher_id=teacher_id,
        class_id=data.class_id,
        academic_year_id=data.academic_year_id,
        subject_id=data.subject_id,
    )
    db.add(assignment)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Teacher assignment already exists") from exc
    invalidate_current_user_cache(teacher_id)
    db.refresh(assignment)
    return assignment


@router.delete("/teachers/{teacher_id}/assign-class/{class_id}")
def remove_teacher_assignment(
    teacher_id: int,
    class_id: int,
    subject_id: Optional[int] = Query(None),
    db: Session = Depends(get_db),
    _: CurrentUser = Depends(require_role("admin")),
):
    query = db.query(TeacherClassAssignment).filter_by(
        teacher_id=teacher_id,
        class_id=class_id,
    )
    if subject_id is None:
        query = query.filter(TeacherClassAssignment.subject_id.is_(None))
    else:
        query = query.filter(TeacherClassAssignment.subject_id == subject_id)
    deleted = query.delete(synchronize_session=False)
    db.commit()
    if deleted == 0:
        raise HTTPException(status_code=404, detail="Teacher assignment not found")
    invalidate_current_user_cache(teacher_id)
    return {"message": "Assignment removed successfully"}


@router.get(
    "/teachers/{teacher_id}/assignments",
    response_model=list[TeacherAssignmentOut],
)
def list_teacher_assignments(
    teacher_id: int,
    db: Session = Depends(get_db),
    _: CurrentUser = Depends(require_role("admin")),
):
    return (
        db.query(TeacherClassAssignment)
        .filter_by(teacher_id=teacher_id)
        .order_by(TeacherClassAssignment.class_id)
        .all()
    )


@router.post("/portal/link-student")
def link_portal_user(
    data: PortalLinkRequest,
    db: Session = Depends(get_db),
    _: CurrentUser = Depends(require_role("admin")),
):
    user = db.query(User).filter_by(id=data.user_id, role=data.role).first()
    if not user:
        raise HTTPException(status_code=404, detail=f"{data.role.title()} user not found")
    student = db.query(Student).filter_by(id=data.student_id).first()
    if not student:
        raise HTTPException(status_code=404, detail="Student not found")
    old_parent_user_id = student.parent_user_id
    student.parent_user_id = user.id
    db.commit()
    invalidate_current_user_cache(user.id)
    if old_parent_user_id and old_parent_user_id != user.id:
        invalidate_current_user_cache(old_parent_user_id)
    return {"message": "Portal account linked successfully"}


@router.get("/portal/accounts", response_model=list[AdminUserOut])
def list_portal_accounts(
    db: Session = Depends(get_db),
    _: CurrentUser = Depends(require_role("admin")),
):
    return (
        db.query(User)
        .filter(User.role == "parent")
        .order_by(User.name)
        .all()
    )


# ─────────────────────────────────────────────────────────────────────────────
# Portal account auto-generation helpers
# ─────────────────────────────────────────────────────────────────────────────

class UnlinkedParentActivationItem(BaseModel):
    id: int
    student_id: str
    name_en: str
    class_id: Optional[int]
    has_parent_account: bool
    has_guardian_email: bool = False
    parent_activation_status: Optional[str] = None
    failed_activation_attempts: int = 0
    last_activation_sent_at: Optional[str] = None

    model_config = {"from_attributes": True}


# Alias for backward compatibility
UnlinkedStudentItem = UnlinkedParentActivationItem


class LinkStatusResponse(BaseModel):
    total_active_students: int
    students_with_portal_account: int
    students_without_portal_account: int
    students_with_parent_account: int
    students_without_parent_account: int
    unlinked_students: list[UnlinkedParentActivationItem]


class BulkGenerateRequest(BaseModel):
    academic_year_id: Optional[int] = None
    include_students: bool = False
    include_parents: bool = True


class BulkGenerateResult(BaseModel):
    student_accounts_created: int
    parent_accounts_created: int
    already_linked_students: int
    already_linked_parents: int
    errors: list[str]


class SingleGenerateResult(BaseModel):
    student_account_created: bool
    parent_account_created: bool
    student_email: Optional[str]
    parent_email: Optional[str]
    message: str


class AdminActivationResendRequest(BaseModel):
    account_type: str = "parent"

    @field_validator("account_type")
    @classmethod
    def validate_account_type(cls, value: str) -> str:
        if value not in {"parent"}:
            raise ValueError("Account type must be parent")
        return value


class AdminActivationInviteResponse(BaseModel):
    invite_id: str
    account_type: str
    destination: str
    expires_at: datetime
    invite_url: str
    qr_payload: str


class BulkPortalInviteRequest(BaseModel):
    target: str = "all_pending"
    mode: str = "preview"
    student_ids: list[int] = []
    class_name: Optional[str] = None
    section: Optional[str] = None
    account_types: list[str] = ["parent"]

    @field_validator("target")
    @classmethod
    def validate_target(cls, value: str) -> str:
        if value not in {"selected_students", "class", "section", "all_pending", "expired"}:
            raise ValueError("Invalid invite target")
        return value

    @field_validator("mode")
    @classmethod
    def validate_mode(cls, value: str) -> str:
        if value not in {"preview", "send"}:
            raise ValueError("Mode must be preview or send")
        return value

    @field_validator("account_types")
    @classmethod
    def validate_account_types(cls, value: list[str]) -> list[str]:
        invalid = [item for item in value if item not in {"parent"}]
        if invalid:
            raise ValueError("Account type must be parent")
        return value or ["parent"]


class BulkPortalInviteResponse(BaseModel):
    total_students: int
    invitations_to_send_count: int
    already_linked_count: int
    skipped_no_email: int
    skippedNoEmail: int
    sent: int = 0
    failed: int = 0
    errors: list[str] = []


class UnlinkParentRequest(BaseModel):
    reason: Optional[str] = Field(default=None, max_length=500)


# ─────────────────────────────────────────────────────────────────────────────
# New endpoints
# ─────────────────────────────────────────────────────────────────────────────

@router.get(
    "/portal/link-status",
    response_model=LinkStatusResponse,
    summary="Get portal account linking statistics",
)
def get_link_status(
    academic_year_id: Optional[int] = Query(None),
    db: Session = Depends(get_db),
    _: CurrentUser = Depends(require_role("admin")),
):
    """
    Returns counts of active students with/without portal accounts, plus a
    list of unlinked students so the admin can act on them.
    """
    query = db.query(Student).filter(Student.status == StudentStatusEnum.Active)
    if academic_year_id:
        query = query.filter(Student.academic_year_id == academic_year_id)
    students = query.order_by(Student.name_en).all()

    total = len(students)
    with_parent = sum(1 for s in students if s.parent_user_id is not None)
    activation_rows = (
        db.query(StudentActivationRequest)
        .filter(StudentActivationRequest.student_id.in_([s.id for s in students]))
        .order_by(StudentActivationRequest.created_at.desc())
        .all()
        if students
        else []
    )
    latest_by_student_type: dict[tuple[int, str], StudentActivationRequest] = {}
    failed_by_student: dict[int, int] = {}
    for row in activation_rows:
        latest_by_student_type.setdefault((row.student_id, row.account_type), row)
        if row.status in {"failed", "locked"}:
            failed_by_student[row.student_id] = failed_by_student.get(row.student_id, 0) + 1
    def latest_sent_at(student_id: int) -> Optional[str]:
        values = [
            row.created_at
            for row in (
                latest_by_student_type.get((student_id, "parent")),
            )
            if row is not None and row.created_at is not None
        ]
        latest = max(values) if values else None
        return latest.isoformat() if latest else None

    unlinked = [
        UnlinkedParentActivationItem(
            id=s.id,
            student_id=s.student_id,
            name_en=s.name_en,
            class_id=s.class_id,
            has_parent_account=s.parent_user_id is not None,
            has_guardian_email=bool(s.guardian_email),
            parent_activation_status=(
                latest_by_student_type.get((s.id, "parent")).status
                if latest_by_student_type.get((s.id, "parent"))
                else None
            ),
            failed_activation_attempts=failed_by_student.get(s.id, 0),
            last_activation_sent_at=latest_sent_at(s.id),
        )
        for s in students
        if s.parent_user_id is None
    ]

    return LinkStatusResponse(
        total_active_students=total,
        students_with_portal_account=with_parent,
        students_without_portal_account=total - with_parent,
        students_with_parent_account=with_parent,
        students_without_parent_account=total - with_parent,
        unlinked_students=unlinked,
    )


@router.post(
    "/portal/bulk-generate",
    response_model=BulkGenerateResult,
    summary="Bulk-generate missing portal accounts for all active students",
)
def bulk_generate_portal_accounts(
    data: BulkGenerateRequest,
    db: Session = Depends(get_db),
    _: CurrentUser = Depends(require_role("admin")),
):
    raise HTTPException(
        status_code=status.HTTP_410_GONE,
        detail="Portal account auto-generation is deprecated. Use activation emails instead.",
    )


@router.post(
    "/portal/generate/{student_id}",
    response_model=SingleGenerateResult,
    summary="Generate missing portal accounts for one student",
)
def generate_portal_accounts_for_student(
    student_id: int,
    include_students: bool = Query(False),
    include_parents: bool = Query(True),
    db: Session = Depends(get_db),
    _: CurrentUser = Depends(require_role("admin")),
):
    raise HTTPException(
        status_code=status.HTTP_410_GONE,
        detail="Portal account auto-generation is deprecated. Send an activation email instead.",
    )


@router.post(
    "/students/{student_id}/unlink-parent",
    summary="Unlink a parent portal account from a student",
)
def unlink_parent_from_student(
    student_id: int,
    data: UnlinkParentRequest | None = None,
    db: Session = Depends(get_db),
    current_user: CurrentUser = Depends(require_role("admin")),
):
    student = db.query(Student).filter_by(id=student_id).with_for_update().first()
    if not student:
        raise HTTPException(status_code=404, detail="Student not found")
    if student.parent_user_id is None:
        raise HTTPException(status_code=409, detail="No parent account is linked for this student.")

    old_parent_user_id = student.parent_user_id
    student.parent_user_id = None
    db.add(AuditLog(
        operation=AuditOperationEnum.student_activation_failed,
        performed_by=current_user.id,
        affected_count=1,
        result="success",
        error_detail="parent account unlinked by admin",
        payload=json.dumps({
            "action": "unlink_parent",
            "student_id": student.id,
            "student_code": student.student_id,
            "old_parent_user_id": old_parent_user_id,
            "reason": (data.reason.strip() if data and data.reason else None),
        }),
    ))
    db.commit()
    invalidate_current_user_cache(old_parent_user_id)
    return {
        "message": "Parent account unlinked successfully",
        "student_id": student.id,
        "old_parent_user_id": old_parent_user_id,
    }


@router.post(
    "/portal/resend-activation/{student_id}",
    summary="Send an activation OTP to a parent contact",
)
def resend_activation_for_guardian(
    student_id: int,
    data: AdminActivationResendRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    _: CurrentUser = Depends(require_role("admin")),
):
    student = db.query(Student).filter_by(id=student_id).first()
    if not student:
        raise HTTPException(status_code=404, detail="Student not found")
    email = student.guardian_email
    if not email:
        raise HTTPException(status_code=422, detail="Guardian email is missing for this student")
    result = student_activation_service.start_activation(
        db,
        student.student_id,
        email,
        "parent",
        None,
        "admin-resend",
    )
    background_tasks.add_task(process_pending_notifications_once)
    return result


# Backward-compatible function alias
resend_activation_for_student = resend_activation_for_guardian


@router.post(
    "/portal/invite-bulk",
    response_model=BulkPortalInviteResponse,
    summary="Preview or send portal activation invites in bulk",
)
def bulk_invite_portal_accounts(
    data: BulkPortalInviteRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: CurrentUser = Depends(require_role("admin")),
):
    query = db.query(Student).filter(Student.status == StudentStatusEnum.Active)
    if data.target == "selected_students":
        query = query.filter(Student.id.in_(data.student_ids or []))
    elif data.target in {"class", "section"}:
        if not data.class_name:
            raise HTTPException(status_code=422, detail="Class is required for this invite target")
        query = query.join(Class, Class.id == Student.class_id).filter(Class.name == data.class_name)
        if data.target == "section":
            if not data.section:
                raise HTTPException(status_code=422, detail="Section is required for this invite target")
            query = query.filter(Class.division == data.section)
    elif data.target == "expired":
        expired_student_ids = [
            row.student_id
            for row in db.query(StudentActivationRequest)
            .filter(StudentActivationRequest.status.in_(["locked", "failed"]))
            .all()
        ]
        query = query.filter(Student.id.in_(expired_student_ids or []))

    students = query.order_by(Student.name_en).all()
    already_linked_count = 0
    skipped_no_email = 0
    candidates: list[tuple[Student, str]] = []
    for student in students:
        has_account = student.parent_user_id is not None
        email = student.guardian_email
        if has_account:
            already_linked_count += 1
            continue
        if not email:
            skipped_no_email += 1
            continue
        candidates.append((student, "parent"))

    sent = 0
    failed = 0
    errors: list[str] = []
    seen_emails: set[str] = set()
    if data.mode == "send":
        for student, account_type in candidates:
            normalized_email = (student.guardian_email or "").strip().lower()
            existing_parent = (
                db.query(User)
                .filter(func.lower(User.email) == normalized_email, User.role == "parent")
                .first()
            )
            if existing_parent is not None:
                # Sibling shares a parent email whose account already exists — auto-link without sending a duplicate email
                student.parent_user_id = existing_parent.id
                db.add(AuditLog(
                    operation=AuditOperationEnum.parent_auto_linked,
                    performed_by=current_user.id,
                    affected_count=1,
                    result="success",
                    payload=json.dumps({
                        "action": "parent_auto_linked",
                        "source": "bulk_invite",
                        "student_id": student.id,
                        "parent_user_id": existing_parent.id,
                    }),
                ))
                db.commit()
                invalidate_current_user_cache(existing_parent.id)
                already_linked_count += 1
                continue
            if normalized_email in seen_emails:
                # Avoid spamming duplicate emails to the same family in one bulk run
                continue
            try:
                student_activation_service.create_activation_invite(
                    db,
                    student,
                    account_type,
                    current_user.id,
                )
                seen_emails.add(normalized_email)
                sent += 1
            except HTTPException as exc:
                failed += 1
                errors.append(f"{student.student_id} {account_type}: {exc.detail}")
        background_tasks.add_task(process_pending_notifications_once)

    return BulkPortalInviteResponse(
        total_students=len(students),
        invitations_to_send_count=len(candidates),
        already_linked_count=already_linked_count,
        skipped_no_email=skipped_no_email,
        skippedNoEmail=skipped_no_email,
        sent=sent,
        failed=failed,
        errors=errors,
    )


@router.post(
    "/portal/invite/{student_id}",
    response_model=AdminActivationInviteResponse,
    summary="Create and send an invite-link activation for one student or parent",
)
def create_activation_invite_for_student(
    student_id: int,
    data: AdminActivationResendRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: CurrentUser = Depends(require_role("admin")),
):
    student = db.query(Student).filter_by(id=student_id).first()
    if not student:
        raise HTTPException(status_code=404, detail="Student not found")
    result = student_activation_service.create_activation_invite(
        db,
        student,
        data.account_type,
        current_user.id,
    )
    background_tasks.add_task(process_pending_notifications_once)
    return result


# ─────────────────────────────────────────────────────────────────────────────
# OTP / Notification outbox debug
# ─────────────────────────────────────────────────────────────────────────────

class OtpOutboxItem(BaseModel):
    id: int
    provider: str
    destination: str
    status: str
    attempts: int
    max_attempts: int
    last_error: Optional[str]
    payload: Optional[dict]
    created_at: Optional[str]
    next_attempt_at: Optional[str]
    sent_at: Optional[str]

    model_config = {"from_attributes": True}


class OtpOutboxResponse(BaseModel):
    total: int
    items: list[OtpOutboxItem]


@router.get(
    "/notifications/otp-failures",
    response_model=OtpOutboxResponse,
    summary="List recent OTP notification failures for SMTP debugging",
)
def list_otp_failures(
    status_filter: Optional[str] = Query(
        None,
        alias="status",
        description="Filter by outbox status: failed, retry, pending, sent. Defaults to failed and retry.",
    ),
    limit: int = Query(50, ge=1, le=200, description="Max number of records to return"),
    db: Session = Depends(get_db),
    _: CurrentUser = Depends(require_role("admin")),
):
    """
    Returns recent OTP notification outbox entries for diagnosing delivery
    failures.  By default returns items with status ``failed`` or ``retry``;
    pass ``?status=sent`` to verify successful deliveries, or ``?status=pending``
    to see items still queued.
    """
    if status_filter:
        valid_statuses = {"failed", "retry", "pending", "sent", "sending"}
        if status_filter not in valid_statuses:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"status must be one of: {', '.join(sorted(valid_statuses))}",
            )
        statuses = [status_filter]
    else:
        statuses = ["failed", "retry"]

    rows = (
        db.query(NotificationOutbox)
        .filter(NotificationOutbox.status.in_(statuses))
        .order_by(NotificationOutbox.created_at.desc())
        .limit(limit)
        .all()
    )
    items = [
        OtpOutboxItem(
            id=row.id,
            provider=row.provider,
            destination=row.destination,
            status=row.status,
            attempts=row.attempts,
            max_attempts=row.max_attempts,
            last_error=row.last_error,
            payload=row.payload,
            created_at=row.created_at.isoformat() if row.created_at else None,
            next_attempt_at=row.next_attempt_at.isoformat() if row.next_attempt_at else None,
            sent_at=row.sent_at.isoformat() if row.sent_at else None,
        )
        for row in rows
    ]
    return OtpOutboxResponse(total=len(items), items=items)


@router.post(
    "/notifications/process-pending",
    summary="Process pending notification outbox entries immediately",
)
def process_pending_notification_outbox(
    limit: int = Query(20, ge=1, le=200, description="Max number of pending records to process"),
    db: Session = Depends(get_db),
    _: CurrentUser = Depends(require_role("admin")),
):
    sent = process_pending_notifications(db, limit=limit)
    return {"processed": True, "sent": sent}


@router.get("/branches", response_model=list[BranchOut])
def list_branches(
    include_inactive: bool = Query(False),
    db: Session = Depends(get_db),
    _: CurrentUser = Depends(require_role("admin")),
):
    query = db.query(Branch)
    if not include_inactive:
        query = query.filter(Branch.is_active == True)  # noqa: E712
    return query.order_by(Branch.id).all()


@router.post("/branches", response_model=BranchOut, status_code=status.HTTP_201_CREATED)
def create_branch(
    data: BranchCreate,
    db: Session = Depends(get_db),
    _: CurrentUser = Depends(require_role("admin")),
):
    existing = db.query(Branch).filter(Branch.name.ilike(data.name.strip())).first()
    if existing:
        raise HTTPException(status_code=409, detail="Branch with this name already exists")
    branch = Branch(**data.model_dump())
    db.add(branch)
    db.commit()
    db.refresh(branch)
    return branch


@router.get("/correction-requests")
def list_correction_requests(
    status_filter: Optional[str] = Query("pending", alias="status"),
    db: Session = Depends(get_db),
    _: CurrentUser = Depends(require_role("admin")),
):
    query = db.query(ProfileCorrectionRequest, Student).join(Student, Student.id == ProfileCorrectionRequest.student_id)
    if status_filter:
        query = query.filter(ProfileCorrectionRequest.status == status_filter)
    rows = query.order_by(ProfileCorrectionRequest.created_at.desc()).limit(200).all()
    return [
        {
            "id": req.id,
            "student_id": req.student_id,
            "student_name": student.name_en,
            "field_name": req.field_name,
            "current_value": req.current_value,
            "requested_value": req.requested_value,
            "reason": req.reason,
            "status": req.status,
            "admin_note": req.admin_note,
            "created_at": req.created_at,
            "resolved_at": req.resolved_at,
        }
        for req, student in rows
    ]


@router.patch("/correction-requests/{request_id}")
def resolve_correction_request(
    request_id: int,
    data: CorrectionResolveRequest,
    db: Session = Depends(get_db),
    current_user: CurrentUser = Depends(require_role("admin")),
):
    req = db.query(ProfileCorrectionRequest).filter_by(id=request_id).first()
    if not req:
        raise HTTPException(status_code=404, detail="Correction request not found")
    if req.status != CorrectionRequestStatusEnum.pending:
        raise HTTPException(status_code=409, detail="Correction request is already resolved")
    student = db.query(Student).filter_by(id=req.student_id).first()
    if not student:
        raise HTTPException(status_code=404, detail="Student not found")

    old_req = {
        "status": req.status,
        "field_name": req.field_name,
        "current_value": req.current_value,
        "requested_value": req.requested_value,
    }
    if data.status == "approved":
        if req.field_name not in CORRECTION_FIELDS:
            raise HTTPException(status_code=422, detail="This field cannot be applied")
        old_student = model_snapshot(student)
        value = req.requested_value
        if req.field_name == "dob":
            try:
                value = date.fromisoformat(req.requested_value)
            except ValueError as exc:
                raise HTTPException(status_code=422, detail="Date of birth must use YYYY-MM-DD") from exc
        setattr(student, req.field_name, value)
        log_data_change(
            db,
            user_id=current_user.id,
            action=DataAuditActionEnum.update,
            table_name="students",
            record_id=student.id,
            old_value=old_student,
            new_value=model_snapshot(student),
        )
        req.status = CorrectionRequestStatusEnum.approved
    else:
        req.status = CorrectionRequestStatusEnum.rejected

    req.admin_note = data.admin_note
    req.resolved_by_user_id = current_user.id
    req.resolved_at = datetime.now(timezone.utc)
    log_data_change(
        db,
        user_id=current_user.id,
        action=DataAuditActionEnum.update,
        table_name="profile_correction_requests",
        record_id=req.id,
        old_value=old_req,
        new_value={
            "status": req.status,
            "admin_note": req.admin_note,
            "resolved_by_user_id": req.resolved_by_user_id,
        },
    )
    db.commit()
    db.refresh(req)
    return {"id": req.id, "status": req.status, "resolved_at": req.resolved_at}
