"""
student_service.py

BUG FIX — Enrollment auto-creation:
  create_student() now creates an Enrollment row immediately after inserting
  the Student. Without this, students added after the initial migration
  back-fill never get enrollment rows, which breaks:
    - promotion candidate lists (generate_candidate_list queries enrollments)
    - marks entry (get_marks uses Enrollment to scope student lists)
    - the roll list endpoint (/enrollments/class/{id}/roll-list)
    - backfill reporting (always shows 0 created because the back-fill only
      handles students that somehow have no enrollment — newly created
      students never had one since create_student didn't make one)

  The backfill endpoint remains useful for one-time fixes but should not be
  needed in normal operation after this fix is deployed.
"""

from datetime import date
import logging
from typing import Optional

from sqlalchemy import func, or_, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.base_models import (
    AuditLog, AuditOperationEnum,
    Enrollment, EnrollmentStatusEnum,
    DataAuditActionEnum,
    Student, StudentStatusEnum, User,
)
from app.core.cache import invalidate_reporting_caches
from app.core.config import settings
from app.schemas.student import StudentCreate, StudentUpdate
from fastapi import HTTPException
from app.services.audit_service import log_data_change, model_snapshot

logger = logging.getLogger("sms.students")


def ensure_enrollments_for_legacy_students(db: Session) -> None:
    students = (
        db.query(Student)
        .filter(Student.class_id.isnot(None), Student.academic_year_id.isnot(None))
        .all()
    )
    # H2 fix: previously fired one Enrollment existence query per student
    # (N queries for N students). Load all existing (student_id, academic_year_id)
    # pairs in one query and check membership in memory.
    existing_pairs: set[tuple[int, int]] = set()
    if students:
        existing_pairs = {
            (r[0], r[1])
            for r in db.query(Enrollment.student_id, Enrollment.academic_year_id)
            .filter(Enrollment.student_id.in_([s.id for s in students]))
            .all()
        }
    created = False
    for student in students:
        if (student.id, student.academic_year_id) not in existing_pairs:
            _create_enrollment_for_student(db, student)
            created = True
    if created:
        db.commit()


# ──────────────────────────────────────────────────────────────────────────────
# ID generation
# ──────────────────────────────────────────────────────────────────────────────

def generate_student_id(db: Session, year: int) -> str:
    """
    Returns the next sequential student ID for the given admission year,
    e.g. SMS-2026-007.

    Acquires a PostgreSQL advisory transaction lock keyed on the year so that
    concurrent callers are fully serialised — no two threads can read MAX()
    at the same time for the same year. The lock is released automatically
    when the surrounding transaction commits or rolls back.
    """
    if db.bind.dialect.name == "postgresql":
        try:
            db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": year})
        except Exception:
            logger.exception("Failed to acquire student ID advisory lock for year %s", year)
            raise

    rows = db.execute(
        text("SELECT student_id FROM students WHERE student_id LIKE :prefix"),
        {"prefix": f"SMS-{year}-%"},
    ).fetchall()
    nums = []
    for row in rows:
        parts = str(row[0]).split("-")
        if len(parts) >= 3 and parts[2].isdigit():
            nums.append(int(parts[2]))

    next_num = max(nums, default=0) + 1
    return f"SMS-{year}-{str(next_num).zfill(3)}"


# ──────────────────────────────────────────────────────────────────────────────
# CRUD
# ──────────────────────────────────────────────────────────────────────────────

def _create_enrollment_for_student(db: Session, student: Student) -> None:
    """
    Creates an Enrollment row for the student if one doesn't already exist
    for their current academic_year_id.

    Called automatically by create_student() and can also be called
    from update_student() if class/year changes.

    Idempotent: silently skips if enrollment already exists
    (ON CONFLICT via unique constraint uq_enrollment_student_year).
    """
    if student.class_id is None or student.academic_year_id is None:
        return  # can't create enrollment without both FK values

    existing = db.query(Enrollment).filter_by(
        student_id=student.id,
        academic_year_id=student.academic_year_id,
    ).first()

    if existing:
        return  # already enrolled, nothing to do

    # Map student status → enrollment status
    status_map = {
        StudentStatusEnum.Active:      EnrollmentStatusEnum.active,
        StudentStatusEnum.TC_Issued:   EnrollmentStatusEnum.transferred,
        StudentStatusEnum.Left:        EnrollmentStatusEnum.dropped,
        StudentStatusEnum.Passed_Out:  EnrollmentStatusEnum.graduated,
        StudentStatusEnum.Alumni:      EnrollmentStatusEnum.graduated,
        StudentStatusEnum.Detained:    EnrollmentStatusEnum.retained,
        StudentStatusEnum.Provisional: EnrollmentStatusEnum.provisional,
        StudentStatusEnum.On_Hold:     EnrollmentStatusEnum.on_hold,
    }
    enroll_status = status_map.get(student.status, EnrollmentStatusEnum.active)

    enrollment = Enrollment(
        student_id       = student.id,
        academic_year_id = student.academic_year_id,
        class_id         = student.class_id,
        roll_number      = str(student.roll_number) if student.roll_number else None,
        status           = enroll_status,
        enrolled_on      = student.admission_date or date.today(),
        promotion_status = "not_started",
    )
    db.add(enrollment)
    # Note: caller is responsible for db.commit() — we only add to session here


def _persist_student(
    db: Session,
    payload: dict,
    *,
    student_id_override: Optional[str] = None,
    auto_commit: bool = True,
) -> Student:
    """
    Creates a student row and its enrollment, optionally preserving an imported
    legacy student_id. When auto_commit is False the caller owns the enclosing
    transaction and any error aborts the whole unit of work.
    """
    if not payload.get("student_phone"):
        payload["student_phone"] = payload.get("contact")
    if not payload.get("guardian_phone"):
        payload["guardian_phone"] = payload.get("contact")
    if payload.get("branch_id") is None:
        payload["branch_id"] = settings.DEFAULT_BRANCH_ID

    year = payload["admission_date"].year
    candidate_student_id = student_id_override or generate_student_id(db, year)

    def _insert(student_id: str) -> Student:
        student = Student(student_id=student_id, **payload)
        if payload.get("guardian_email"):
            guardian_email_clean = payload["guardian_email"].strip().lower()
            parent_user = db.query(User).filter(
                func.lower(User.email) == guardian_email_clean,
                User.role == "parent",
            ).first()
            if parent_user:
                student.parent_user_id = parent_user.id
                db.add(AuditLog(
                    operation=AuditOperationEnum.parent_auto_linked,
                    affected_count=1,
                    result="success",
                    payload=__import__("json").dumps({
                        "action": "parent_auto_linked",
                        "student_id": student.id,
                        "parent_user_id": parent_user.id,
                        "masked_guardian_email": f"{guardian_email_clean[0]}***@{guardian_email_clean.split('@')[-1]}" if "@" in guardian_email_clean else "***",
                    }),
                ))
        db.add(student)
        db.flush()
        _create_enrollment_for_student(db, student)
        if auto_commit:
            db.commit()
            invalidate_reporting_caches()
            db.refresh(student)
        if student.parent_user_id:
            from app.routers.auth import invalidate_current_user_cache

            invalidate_current_user_cache(student.parent_user_id)
        return student

    try:
        return _insert(candidate_student_id)
    except IntegrityError as exc:
        if auto_commit:
            db.rollback()
        err_str = str(exc.orig).lower()
        if not student_id_override and "student_id" in err_str and ("unique" in err_str or "duplicate" in err_str):
            retry_student_id = generate_student_id(db, year)
            try:
                return _insert(retry_student_id)
            except IntegrityError as exc2:
                if auto_commit:
                    db.rollback()
                raise HTTPException(
                    status_code=500,
                    detail=(
                        "Could not generate a unique student ID even with advisory "
                        f"locking. Last error: {exc2.orig}"
                    ),
                ) from exc2
        raise HTTPException(status_code=400, detail=str(exc.orig)) from exc


def create_student(db: Session, data: StudentCreate, actor_user_id: int | None = None) -> Student:
    """
    Creates a student record AND an enrollment record for the current year.

    ID generation is race-proof via advisory locking.
    """
    student = _persist_student(db, data.model_dump())
    log_data_change(
        db,
        user_id=actor_user_id,
        action=DataAuditActionEnum.create,
        table_name="students",
        record_id=student.id,
        old_value=None,
        new_value=model_snapshot(student),
    )
    db.commit()
    invalidate_reporting_caches()
    db.refresh(student)
    return student


def create_student_from_import(
    db: Session,
    data: StudentCreate,
    *,
    student_id_override: Optional[str] = None,
    previous_school: Optional[str] = None,
    auto_commit: bool = False,
) -> Student:
    payload = data.model_dump()
    payload["previous_school"] = previous_school
    return _persist_student(
        db,
        payload,
        student_id_override=student_id_override,
        auto_commit=auto_commit,
    )


def get_students(
    db: Session,
    class_id: Optional[int]           = None,
    class_ids: Optional[list[int]]    = None,
    student_ids: Optional[list[int]]  = None,
    search: Optional[str]             = None,
    academic_year_id: Optional[int]   = None,
    limit: int                         = 50,
    offset: int                        = 0,
    branch_id: Optional[int]           = None,
) -> list[Student]:
    query = get_students_query(db, branch_id=branch_id).filter(Student.status == StudentStatusEnum.Active)
    if class_id is not None or class_ids or academic_year_id is not None:
        query = query.join(Enrollment, Enrollment.student_id == Student.id)
    if class_id is None and class_ids is not None and len(class_ids) == 0:
        return []
    if class_id is not None:
        query = query.filter(Enrollment.class_id == class_id)
    elif class_ids:
        query = query.filter(Enrollment.class_id.in_(class_ids))
    if student_ids is not None:
        if len(student_ids) == 0:
            return []
        query = query.filter(Student.id.in_(student_ids))
    if academic_year_id is not None:
        query = query.filter(Enrollment.academic_year_id == academic_year_id)
    search = search.strip() if search else None
    if search:
        id_prefix = f"{search}%"
        query = query.filter(
            or_(
                Student.name_en.ilike(f"%{search}%"),
                Student.name_gu.ilike(f"%{search}%"),
                Student.gr_number.ilike(id_prefix),
                Student.student_id.ilike(id_prefix),
                Student.contact.ilike(id_prefix),
            )
        )

    query = query.distinct().order_by(Student.id.desc())
    return query.offset(offset).limit(limit).all()


def get_students_page(
    db: Session,
    class_id: Optional[int] = None,
    class_ids: Optional[list[int]] = None,
    student_ids: Optional[list[int]] = None,
    search: Optional[str] = None,
    academic_year_id: Optional[int] = None,
    limit: int = 50,
    offset: int = 0,
    branch_id: Optional[int] = None,
) -> tuple[list[Student], int]:
    query = get_students_query(db, branch_id=branch_id).filter(Student.status == StudentStatusEnum.Active)
    if class_id is not None or class_ids or academic_year_id is not None:
        query = query.join(Enrollment, Enrollment.student_id == Student.id)
    if class_id is None and class_ids is not None and len(class_ids) == 0:
        return [], 0
    if class_id is not None:
        query = query.filter(Enrollment.class_id == class_id)
    elif class_ids:
        query = query.filter(Enrollment.class_id.in_(class_ids))
    if student_ids is not None:
        if len(student_ids) == 0:
            return [], 0
        query = query.filter(Student.id.in_(student_ids))
    if academic_year_id is not None:
        query = query.filter(Enrollment.academic_year_id == academic_year_id)
    search = search.strip() if search else None
    if search:
        id_prefix = f"{search}%"
        query = query.filter(
            or_(
                Student.name_en.ilike(f"%{search}%"),
                Student.name_gu.ilike(f"%{search}%"),
                Student.gr_number.ilike(id_prefix),
                Student.student_id.ilike(id_prefix),
                Student.contact.ilike(id_prefix),
            )
        )
    query = query.distinct()
    total = query.count()
    items = query.order_by(Student.id.desc()).offset(offset).limit(limit).all()
    return items, total


def get_students_query(db: Session, branch_id: Optional[int] = None):
    query = db.query(Student)
    if branch_id is not None:
        query = query.filter(Student.branch_id == branch_id)
    return query


def get_student(
    db: Session, student_id: int, include_inactive: bool = False
) -> Optional[Student]:
    query = db.query(Student).filter(Student.id == student_id)
    if not include_inactive:
        query = query.filter(Student.status == StudentStatusEnum.Active)
    return query.first()


def update_student(
    db: Session, student_id: int, data: StudentUpdate, actor_user_id: int | None = None
) -> Optional[Student]:
    student = get_student(db, student_id, include_inactive=True)
    if not student:
        return None

    old_snapshot = model_snapshot(student)

    updates = data.model_dump(exclude_unset=True)
    enrollment_updates = {
        key: updates.pop(key)
        for key in list(updates.keys())
        if key in {"class_id", "academic_year_id", "roll_number"}
    }

    resolved_contact = updates.get("contact", student.contact)
    if "student_phone" in updates and not updates.get("student_phone") and resolved_contact:
        updates["student_phone"] = resolved_contact
    if "guardian_phone" in updates and not updates.get("guardian_phone") and resolved_contact:
        updates["guardian_phone"] = resolved_contact

    for key, value in updates.items():
        setattr(student, key, value)

    if enrollment_updates:
        target_year_id = enrollment_updates.get("academic_year_id", student.academic_year_id)
        target_class_id = enrollment_updates.get("class_id", student.class_id)
        enrollment = db.query(Enrollment).filter_by(
            student_id=student.id,
            academic_year_id=target_year_id,
        ).first()
        if enrollment:
            if "class_id" in enrollment_updates:
                enrollment.class_id = target_class_id
            if "roll_number" in enrollment_updates:
                enrollment.roll_number = str(enrollment_updates["roll_number"]) if enrollment_updates["roll_number"] is not None else None
        else:
            student.class_id = target_class_id
            student.academic_year_id = target_year_id
            student.roll_number = enrollment_updates.get("roll_number", student.roll_number)
            _create_enrollment_for_student(db, student)
        # Keep legacy mirrors aligned for old UI paths while services move to Enrollment.
        student.class_id = target_class_id
        student.academic_year_id = target_year_id
        student.roll_number = enrollment_updates.get("roll_number", student.roll_number)

    db.commit()
    db.refresh(student)
    log_data_change(
        db,
        user_id=actor_user_id,
        action=DataAuditActionEnum.update,
        table_name="students",
        record_id=student.id,
        old_value=old_snapshot,
        new_value=model_snapshot(student),
    )
    db.commit()
    invalidate_reporting_caches()
    db.refresh(student)
    return student


def delete_student(db: Session, student_id: int, actor_user_id: int | None = None) -> bool:
    """Soft-delete: marks student as 'Left' rather than removing the row."""
    student = get_student(db, student_id, include_inactive=True)
    if not student or student.status == StudentStatusEnum.Left:
        return False
    old_snapshot = model_snapshot(student)
    parent_user_id = student.parent_user_id
    student.status = StudentStatusEnum.Left
    from app.services.enrollment_service import close_open_enrollments

    close_open_enrollments(db, student_id, EnrollmentStatusEnum.dropped)
    db.commit()
    db.refresh(student)
    if parent_user_id:
        from app.routers.auth import invalidate_current_user_cache

        invalidate_current_user_cache(parent_user_id)
    log_data_change(
        db,
        user_id=actor_user_id,
        action=DataAuditActionEnum.delete,
        table_name="students",
        record_id=student.id,
        old_value=old_snapshot,
        new_value=model_snapshot(student),
    )
    db.commit()
    invalidate_reporting_caches()
    return True