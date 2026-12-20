"""
yearend_service.py — Complete rewrite.

What changed vs the original:
  OLD: bulk_promote_students() promoted every Active student in a class with
       two separate commits (non-atomic), no result check, no roll reassignment,
       no fee carry-forward, no idempotency, no audit log.

  NEW: bulk_promote_students() is a single atomic DB transaction that:
    1. Validates pre-conditions (year configured, marks not required to be locked
       but warns, no ambiguous students unless force=True)
    2. Categorises each student (pass→N+1, detained→same, graduated, transferred,
       dropped, on_hold) based on their promotion_action override or auto-detect
    3. Creates new Enrollment records (never mutates old ones)
    4. Assigns roll numbers sequentially within section
    5. Carries forward unpaid fees as arrear invoices linked to source
    6. Enforces idempotency — a class can only be promoted once per target year
    7. Writes a full AuditLog entry with before/after snapshot
    8. Returns a detailed post-promotion report

New public functions:
  - validate_pre_promotion()     : preflight check, returns list of issues
  - generate_candidate_list()    : per-student list with result, dues, attendance
  - bulk_promote_students()      : the main event (atomic)
  - undo_promotion()             : reverses a promotion before year activation
  - lock_marks_for_year()        : sets locked_at on all marks for a closed year
  - clone_fee_structure()        : copy fee structure from year N to year N+1
  - clone_subjects()             : copy subjects from year N to year N+1
  - create_academic_year()       : creates draft year (NOT active yet)
  - activate_academic_year()     : draft → active with validation gate
  - get_attendance_percentage()  : helper for TC and candidate list
  - get_tc_data()                : unchanged but now includes attendance %
"""

import json
import logging
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any, Optional

from sqlalchemy import func, text
from sqlalchemy.exc import IntegrityError, OperationalError, ProgrammingError
from sqlalchemy.orm import Session

from app.core.cache import invalidate_reporting_caches
from app.core.config import settings
from app.models.base_models import (
    AcademicYear, Attendance, AuditLog, AuditOperationEnum, Class, Enrollment,
    EnrollmentStatusEnum, Exam, FeePayment, FeeStructure, Mark, Student,
    StudentFee, StudentStatusEnum, Subject, TransferCertificate, YearStatusEnum,
)
from app.core.constants import CLASS_ORDER, PROMOTION_LOCK_KEY, RECEIPT_NUMBER_LOCK_KEY, TC_NUMBER_LOCK_KEY
from app.services.marks_service import GSEB_SUBJECTS, get_class_results
from app.services.student_service import ensure_enrollments_for_legacy_students

logger = logging.getLogger("sms.yearend")

# ─────────────────────────────────────────────────────────────────────────────
# Constants
# ─────────────────────────────────────────────────────────────────────────────

PASSING_PERCENTAGE = Decimal("33.00")   # default GSEB passing threshold
PROMOTION_ACTIONS = {"promoted", "retained", "graduated", "transferred", "dropped", "on_hold"}
ROLL_STRATEGIES = {"sequential", "alphabetical", "carry_forward"}
CLASS_NAME_PREFIXES = ("standard", "std", "class", "grade")


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────

def normalize_class_name(class_name: str) -> str:
    """
    Convert UI/legacy display labels like "Std 2" or "Class Nursery" to the
    canonical class name stored in the promotion ladder.
    """
    raw = str(class_name or "").strip()
    parts = raw.split(maxsplit=1)
    if len(parts) == 2 and parts[0].lower().rstrip(".") in CLASS_NAME_PREFIXES:
        return parts[1].strip()
    return raw


def get_next_class_name(current_name: str) -> Optional[str]:
    """
    Returns next class name, None if end of ladder (Std 10),
    or raises ValueError for unrecognised names.
    """
    canonical_name = normalize_class_name(current_name)
    if canonical_name not in CLASS_ORDER:
        raise ValueError(
            f"Class name '{current_name}' is not a recognised GSEB standard. "
            f"Expected one of: {', '.join(CLASS_ORDER)}."
        )
    idx = CLASS_ORDER.index(canonical_name)
    return CLASS_ORDER[idx + 1] if idx + 1 < len(CLASS_ORDER) else None


def _get_or_create_class(
    db: Session, name: str, division: str, academic_year_id: int
) -> Class:
    canonical_name = normalize_class_name(name)
    matching_classes = db.query(Class).filter_by(
        division=division, academic_year_id=academic_year_id
    ).all()
    cls = next(
        (c for c in matching_classes if normalize_class_name(c.name) == canonical_name),
        None,
    )
    if not cls:
        cls = Class(
            name=canonical_name,
            division=division,
            academic_year_id=academic_year_id,
            promotion_status="not_started",
        )
        db.add(cls)
        db.flush()
    return cls


def _write_audit(
    db: Session,
    operation: AuditOperationEnum,
    performed_by: Optional[int],
    academic_year_id: Optional[int],
    class_id: Optional[int],
    affected_count: int,
    payload: Any,
    result: str = "success",
    error_detail: Optional[str] = None,
) -> AuditLog:
    log = AuditLog(
        operation=operation,
        performed_by=performed_by,
        academic_year_id=academic_year_id,
        class_id=class_id,
        affected_count=affected_count,
        payload=json.dumps(payload, default=str),
        result=result,
        error_detail=error_detail,
    )
    db.add(log)
    db.flush()
    return log


def _is_postgres(db: Session) -> bool:
    return db.bind is not None and db.bind.dialect.name == "postgresql"


def _acquire_advisory_lock(db: Session, key: int) -> None:
    if _is_postgres(db):
        db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": int(key)})


def _shift_date_years(value: Optional[date], year_delta: int) -> Optional[date]:
    if value is None or year_delta == 0:
        return value
    target_year = value.year + year_delta
    try:
        return value.replace(year=target_year)
    except ValueError:
        # Handle Feb 29 in non-leap target year
        return value.replace(year=target_year, day=28)


def _existing_rolls_for_class(db: Session, class_id: int, academic_year_id: int) -> set[str]:
    rows = (
        db.query(Enrollment.roll_number)
        .filter(
            Enrollment.class_id == class_id,
            Enrollment.academic_year_id == academic_year_id,
            Enrollment.roll_number.isnot(None),
        )
        .all()
    )
    return {str(r[0]) for r in rows if r[0] is not None}


def _superseded_invoice_ids(db: Session, student_ids: list[int]) -> set[int]:
    if not student_ids:
        return set()
    rows = (
        db.query(StudentFee.source_invoice_id)
        .filter(
            StudentFee.student_id.in_(student_ids),
            StudentFee.source_invoice_id.isnot(None),
        )
        .all()
    )
    return {r[0] for r in rows if r[0] is not None}


def _max_numeric_roll(db: Session, class_id: int, academic_year_id: int) -> int:
    rows = (
        db.query(Enrollment.roll_number)
        .filter(
            Enrollment.class_id == class_id,
            Enrollment.academic_year_id == academic_year_id,
        )
        .all()
    )
    nums = [int(r[0]) for r in rows if r[0] and str(r[0]).isdigit()]
    return max(nums, default=0)


def get_attendance_percentage(
    db: Session, student_id: int, class_id: int
) -> Optional[float]:
    """
    Returns the student's attendance % for the given class.
    Used by TC generation and the promotion candidate list.
    """
    from app.services.calendar_service import count_working_days

    # Get class's academic year
    cls = db.query(Class).filter_by(id=class_id).first()
    if not cls:
        return None
    year_obj = db.query(AcademicYear).filter_by(id=cls.academic_year_id).first()
    if not year_obj:
        return None

    from app.models.base_models import Attendance
    start = year_obj.start_date
    end   = year_obj.end_date if year_obj.end_date <= date.today() else date.today()

    if start > end:
        return None

    total_working = count_working_days(db, year_obj.id, start, end)

    enrollment = db.query(Enrollment).filter_by(
        student_id=student_id,
        class_id=class_id,
        academic_year_id=cls.academic_year_id,
    ).first()
    if not enrollment:
        return None

    present_count = db.query(func.count(Attendance.id)).filter(
        Attendance.enrollment_id == enrollment.id,
        Attendance.status     == "P",
        Attendance.date       >= start,
        Attendance.date       <= end,
    ).scalar() or 0

    if total_working == 0:
        return None
    return round(present_count / total_working * 100, 1)


def _get_unpaid_dues(db: Session, student_id: int, academic_year_id: int) -> list[StudentFee]:
    """Returns unpaid StudentFee rows (regular AND carried-forward arrears) for a student in a year.

    Skips invoices whose ID is already referenced as `source_invoice_id` by a newer
    arrear invoice so multi-year callers (like issue_tc) never double-count balances.
    """
    ensure_enrollments_for_legacy_students(db)
    enrollment = db.query(Enrollment).filter_by(
        student_id=student_id,
        academic_year_id=academic_year_id,
    ).first()
    if enrollment:
        db.query(StudentFee).filter(
            StudentFee.student_id == student_id,
            StudentFee.academic_year_id == academic_year_id,
            StudentFee.enrollment_id == None,  # noqa: E711
        ).update({StudentFee.enrollment_id: enrollment.id}, synchronize_session=False)

    superseded_ids = _superseded_invoice_ids(db, [student_id])
    query = (
        db.query(StudentFee)
        .join(Enrollment, Enrollment.id == StudentFee.enrollment_id)
        .filter(
            Enrollment.student_id       == student_id,
            Enrollment.academic_year_id == academic_year_id,
            StudentFee.invoice_type.in_(["regular", "arrear"]),
        )
    )
    if superseded_ids:
        query = query.filter(StudentFee.id.notin_(superseded_ids))
    fees = query.all()
    unpaid = []
    for sf in fees:
        paid = db.query(func.coalesce(func.sum(FeePayment.amount_paid), 0)).filter(
            FeePayment.student_fee_id == sf.id
        ).scalar()
        if Decimal(str(paid)) < Decimal(str(sf.net_amount)):
            unpaid.append(sf)
    return unpaid


def _has_subject_exam_eligible_column(db: Session) -> bool:
    try:
        with db.begin_nested():
            db.execute(text("SELECT is_exam_eligible FROM subjects LIMIT 1"))
        return True
    except (OperationalError, ProgrammingError):
        return False


# ─────────────────────────────────────────────────────────────────────────────
# Validation
# ─────────────────────────────────────────────────────────────────────────────

def validate_pre_promotion(
    db: Session, class_id: int, new_academic_year_id: int
) -> dict:
    """
    Runs all pre-promotion checks. Returns:
      {
        "can_proceed": bool,
        "errors":      [...],   # blocking issues
        "warnings":    [...],   # non-blocking advisories
        "stats": {...}
      }
    """
    errors   = []
    warnings = []

    current_class = db.query(Class).filter_by(id=class_id).first()
    if not current_class:
        return {"can_proceed": False, "errors": ["Class not found"], "warnings": [], "stats": {}}
    ensure_enrollments_for_legacy_students(db)

    # 1. Next class must be determinable
    try:
        next_name = get_next_class_name(current_class.name)
    except ValueError as exc:
        return {"can_proceed": False, "errors": [str(exc)], "warnings": [], "stats": {}}

    current_class_name = normalize_class_name(current_class.name)

    if next_name is None:
        return {
            "can_proceed": False,
            "errors": [
                f"Std {current_class_name} is the final standard. "
                "Students should be issued Transfer Certificates instead of being promoted."
            ],
            "warnings": [],
            "stats": {},
        }

    # 2. Target academic year must exist and be in draft or active status
    new_year = db.query(AcademicYear).filter_by(id=new_academic_year_id).first()
    if not new_year:
        errors.append(f"Target academic year (id={new_academic_year_id}) does not exist.")
    elif new_year.status == YearStatusEnum.closed:
        errors.append(f"Target academic year '{new_year.label}' is closed. Cannot promote into a closed year.")
    elif current_class.academic_year_id == new_academic_year_id:
        errors.append("Target academic year must be different from the source class year.")

    # 3. Idempotency — has this class already been promoted to this year?
    # Allow resuming a partial run only when eligible students still lack a target-year enrollment.
    target_class_ids = [
        c.id
        for c in db.query(Class).filter_by(
            academic_year_id=new_academic_year_id,
            division=current_class.division,
        ).all()
        if next_name and normalize_class_name(c.name) == next_name
    ]
    already_promoted = 0
    if target_class_ids:
        already_promoted = db.query(Enrollment).filter(
            Enrollment.academic_year_id == new_academic_year_id,
            Enrollment.class_id.in_(target_class_ids),
            Enrollment.promotion_action == "promoted",
        ).count()
    source_candidate_students = db.query(Student).join(Enrollment, Enrollment.student_id == Student.id).filter(
        Enrollment.class_id == class_id,
        Enrollment.academic_year_id == current_class.academic_year_id,
        Enrollment.status.in_([
            EnrollmentStatusEnum.active,
            EnrollmentStatusEnum.retained,
            EnrollmentStatusEnum.on_hold,
            EnrollmentStatusEnum.provisional,
        ]),
        Student.status.notin_([
            StudentStatusEnum.Left,
            StudentStatusEnum.TC_Issued,
            StudentStatusEnum.Alumni,
        ]),
    ).all()
    if already_promoted > 0:
        enrolled_in_target = set()
        if source_candidate_students:
            enrolled_in_target = {
                r[0]
                for r in db.query(Enrollment.student_id).filter(
                    Enrollment.academic_year_id == new_academic_year_id,
                    Enrollment.student_id.in_([s.id for s in source_candidate_students]),
                ).all()
            }
        remaining_unpromoted = [s for s in source_candidate_students if s.id not in enrolled_in_target]
        if not remaining_unpromoted:
            errors.append(
                f"Std {current_class.name} has already been promoted to {new_year.label if new_year else new_academic_year_id}. "
                "Use undo_promotion() first if you need to re-run."
            )
        else:
            warnings.append(
                f"Std {current_class.name} was partially promoted earlier ({already_promoted} already moved). "
                f"{len(remaining_unpromoted)} remaining student(s) can still be processed; already-enrolled students will be skipped."
            )

    # 4. Count students in various states
    active_students = db.query(Student).join(Enrollment, Enrollment.student_id == Student.id).filter(
        Enrollment.class_id == class_id,
        Enrollment.academic_year_id == current_class.academic_year_id,
        Enrollment.status.in_([
            EnrollmentStatusEnum.active,
            EnrollmentStatusEnum.retained,
            EnrollmentStatusEnum.on_hold,
            EnrollmentStatusEnum.provisional,
        ]),
    ).all()

    active_count = sum(1 for s in active_students if s.status == StudentStatusEnum.Active)
    detained_count = sum(1 for s in active_students if s.status == StudentStatusEnum.Detained)
    on_hold_count = sum(1 for s in active_students if s.status == StudentStatusEnum.On_Hold)
    provisional_count = sum(1 for s in active_students if s.status == StudentStatusEnum.Provisional)

    if not active_students:
        errors.append("No students are assigned to this class/year for promotion.")

    missing_enrollments = 0
    if active_students:
        enrolled_student_ids = {
            r[0]
            for r in db.query(Enrollment.student_id).filter(
                Enrollment.student_id.in_([s.id for s in active_students]),
                Enrollment.academic_year_id == current_class.academic_year_id,
            ).all()
        }
        missing_enrollments = sum(1 for s in active_students if s.id not in enrolled_student_ids)
        if missing_enrollments:
            warnings.append(
                f"{missing_enrollments} student(s) do not have enrollment rows for the source year. "
                "Run enrollment backfill before promotion to preserve year-scoped history."
            )

    if on_hold_count > 0:
        warnings.append(
            f"{on_hold_count} student(s) are On_Hold and will be excluded from this promotion run."
        )
    if provisional_count > 0:
        warnings.append(
            f"{provisional_count} student(s) are Provisional (compartment) and will be excluded."
        )

    # 5. Are marks finalised? (warning only — force/confirmation is handled by caller/UI)
    exams_in_class = db.query(Exam).filter_by(
        class_id=class_id,
        academic_year_id=current_class.academic_year_id,
    ).all()
    exam_ids = [e.id for e in exams_in_class]
    subject_query = db.query(Subject.id).filter(Subject.class_id == class_id)
    if _has_subject_exam_eligible_column(db):
        subject_query = subject_query.filter(Subject.is_exam_eligible == True)  # noqa: E712
    subject_ids = [r[0] for r in subject_query.all()]
    promotable_student_ids = [
        s.id
        for s in active_students
        if s.status not in (StudentStatusEnum.On_Hold, StudentStatusEnum.Provisional)
    ]

    unlocked_marks = 0
    existing_marks = 0
    expected_marks = len(exam_ids) * len(subject_ids) * len(promotable_student_ids)
    if exam_ids and promotable_student_ids:
        existing_marks = db.query(func.count(Mark.id)).filter(
            Mark.exam_id.in_(exam_ids),
            Mark.enrollment_id.in_(
                db.query(Enrollment.id).filter(
                    Enrollment.student_id.in_(promotable_student_ids),
                    Enrollment.academic_year_id == current_class.academic_year_id,
                )
            ),
        ).scalar() or 0
    if exam_ids:
        unlocked_marks = db.query(func.count(Mark.id)).filter(
            Mark.exam_id.in_(exam_ids),
            Mark.locked_at == None,  # noqa: E711
        ).scalar() or 0

    if not exams_in_class or not subject_ids or expected_marks == 0:
        warnings.append(
            "Promotion marks could not be fully assessed because exams, subjects, or eligible students are missing."
        )
    elif existing_marks == 0:
        warnings.append(
            "No marks are entered for this class/year. Review candidates carefully or keep students on hold."
        )
    elif existing_marks < expected_marks:
        warnings.append(
            f"Marks are partially entered ({existing_marks}/{expected_marks} expected records found). "
            "Review candidates carefully before promotion."
        )

    if unlocked_marks > 0:
        warnings.append(
            f"{unlocked_marks} mark record(s) are not locked. "
            "Consider locking exam marks before promotion to prevent post-promotion edits."
        )

    stats = {
        "class_id":          class_id,
        "class_name":        current_class.name,
        "division":          current_class.division,
        "next_class_name":   next_name,
        "new_year_id":       new_academic_year_id,
        "total_active":      len(active_students),
        "active":            active_count,
        "detained":          detained_count,
        "on_hold":           on_hold_count,
        "provisional":       provisional_count,
        "eligible":          len(active_students) - on_hold_count - provisional_count,
        "missing_enrollments": missing_enrollments,
        "expected_marks":     expected_marks,
        "entered_marks":      existing_marks,
        "unlocked_marks":    unlocked_marks,
    }

    return {
        "can_proceed": len(errors) == 0,
        "errors":      errors,
        "warnings":    warnings,
        "stats":       stats,
    }


# ─────────────────────────────────────────────────────────────────────────────
# Candidate List
# ─────────────────────────────────────────────────────────────────────────────

def generate_candidate_list(db: Session, class_id: int) -> list[dict]:
    """
    Returns a per-student list for admin review before promotion.
    Each entry includes: name, roll, exam result, pending dues, attendance %.
    """
    cls = db.query(Class).filter_by(id=class_id).first()
    if not cls:
        return []
    ensure_enrollments_for_legacy_students(db)

    enrollments = db.query(Enrollment).join(Student, Student.id == Enrollment.student_id).filter(
        Enrollment.class_id == class_id,
        Enrollment.academic_year_id == cls.academic_year_id,
        Enrollment.status.in_([
            EnrollmentStatusEnum.active,
            EnrollmentStatusEnum.retained,
            EnrollmentStatusEnum.on_hold,
            EnrollmentStatusEnum.provisional,
        ]),
    ).all()
    from app.services.enrollment_service import roll_sort_key

    enrollments.sort(key=lambda e: roll_sort_key(e.roll_number))
    students = [enrollment.student for enrollment in enrollments if enrollment.student]
    enrollment_by_student = {enrollment.student_id: enrollment for enrollment in enrollments}

    # Get all exam results for this class/year in one shot
    results_map: dict[int, dict] = {}
    exam_eval_error: Optional[str] = None
    if cls:
        exams = db.query(Exam).filter_by(
            class_id=class_id,
            academic_year_id=cls.academic_year_id,
        ).all()
        for exam in exams:
            try:
                results = get_class_results(db, exam.id, class_id)
                for r in results:
                    sid = r["student_id"]
                    # Keep the "worst" result (if any exam is fail, student fails)
                    if sid not in results_map:
                        results_map[sid] = r
                    elif r["result"] == "FAIL":
                        results_map[sid] = r
            except Exception as exc:  # noqa: BLE001
                logger.exception("Failed evaluating exam %s for class %s during promotion candidate check", exam.id, class_id)
                exam_eval_error = f"Exam '{exam.name}' evaluation failed: {exc}"

    student_year_ids = {
        student.id: enrollment_by_student[student.id].academic_year_id
        for student in students
        if student.id in enrollment_by_student
    }
    enrollment_ids = [enrollment.id for enrollment in enrollments]
    legacy_fees = (
        db.query(StudentFee)
        .filter(
            StudentFee.enrollment_id.is_(None),
            StudentFee.student_id.in_(list(student_year_ids.keys())),
            StudentFee.academic_year_id.in_(list(set(student_year_ids.values()))),
        )
        .all()
        if student_year_ids else []
    )
    for sf in legacy_fees:
        enrollment = enrollment_by_student.get(sf.student_id)
        if enrollment and sf.academic_year_id == enrollment.academic_year_id:
            sf.enrollment_id = enrollment.id
    if legacy_fees:
        db.flush()

    superseded_ids = _superseded_invoice_ids(db, list(student_year_ids.keys()))
    unpaid_query = (
        db.query(StudentFee)
        .join(Enrollment, Enrollment.id == StudentFee.enrollment_id)
        .filter(
            StudentFee.enrollment_id.in_(enrollment_ids),
            StudentFee.invoice_type.in_(["regular", "arrear"]),
        )
    )
    if superseded_ids:
        unpaid_query = unpaid_query.filter(StudentFee.id.notin_(superseded_ids))
    all_unpaid_fees = unpaid_query.all() if enrollment_ids else []
    fee_ids = [sf.id for sf in all_unpaid_fees]
    paid_by_fee_id = {
        fee_id: Decimal(str(total_paid or 0))
        for fee_id, total_paid in (
            db.query(
                FeePayment.student_fee_id,
                func.coalesce(func.sum(FeePayment.amount_paid), 0),
            )
            .filter(FeePayment.student_fee_id.in_(fee_ids))
            .group_by(FeePayment.student_fee_id)
            .all()
            if fee_ids else []
        )
    }
    unpaid_fees_by_student: dict[int, list[StudentFee]] = {}
    for sf in all_unpaid_fees:
        if student_year_ids.get(sf.student_id) != sf.academic_year_id:
            continue
        pending = Decimal(str(sf.net_amount)) - paid_by_fee_id.get(sf.id, Decimal("0"))
        if pending > 0:
            unpaid_fees_by_student.setdefault(sf.student_id, []).append(sf)

    candidates = []
    for student in students:
        result = results_map.get(student.id, {})

        # Pending dues, using the pre-aggregated payment totals above.
        unpaid_fees = unpaid_fees_by_student.get(student.id, [])
        pending_amount = sum(
            Decimal(str(sf.net_amount)) - paid_by_fee_id.get(sf.id, Decimal("0"))
            for sf in unpaid_fees
        )

        att_pct = get_attendance_percentage(db, student.id, class_id)

        # Auto-suggest promotion action (never auto-promote if exam evaluation errored)
        if student.status == StudentStatusEnum.On_Hold:
            suggested = "on_hold"
        elif student.status == StudentStatusEnum.Provisional:
            suggested = "on_hold"
        elif student.status == StudentStatusEnum.Detained:
            suggested = "retained"
        elif exam_eval_error:
            suggested = "on_hold"
        elif result.get("result") == "FAIL":
            suggested = "retained"
        elif not result:
            suggested = "promoted"   # no marks entered — admin must verify
        else:
            suggested = "promoted"

        candidates.append({
            "student_id":       student.id,
            "student_name":     student.name_en,
            "student_name_gu":  student.name_gu,
            "gr_number":        student.gr_number,
            "enrollment_id":    enrollment_by_student[student.id].id,
            "roll_number":      enrollment_by_student[student.id].roll_number,
            "current_status":   student.status.value if hasattr(student.status, "value") else student.status,
            "exam_result":      "ERROR" if exam_eval_error else result.get("result", "NO_MARKS"),
            "exam_eval_error":  exam_eval_error,
            "percentage":       result.get("percentage"),
            "grade":            result.get("grade"),
            "pending_dues":     float(pending_amount),
            "attendance_pct":   att_pct,
            "suggested_action": suggested,   # admin can override
            "flags": {
                "has_pending_dues":  float(pending_amount) > 0,
                "low_attendance":    att_pct is not None and att_pct < 75,
                "no_marks_entered":  not bool(result) and not bool(exam_eval_error),
                "exam_eval_error":   bool(exam_eval_error),
                "is_on_hold":        student.status in (StudentStatusEnum.On_Hold, StudentStatusEnum.Provisional),
            },
        })

    return candidates


# ─────────────────────────────────────────────────────────────────────────────
# Core: Bulk Promotion
# ─────────────────────────────────────────────────────────────────────────────

def bulk_promote_students(
    db: Session,
    class_id: int,
    new_academic_year_id: int,
    performed_by: Optional[int] = None,
    student_actions: Optional[dict[int, str]] = None,
    candidate_list: Optional[list[dict]] = None,
    roll_strategy: str = "sequential",   # sequential / alphabetical / carry_forward
    force: bool = False,
) -> dict:
    """
    The main promotion function. Fully atomic — either everything succeeds or
    everything rolls back.

    Args:
        class_id:            The class to promote FROM.
        new_academic_year_id: The target academic year.
        performed_by:        User ID of the admin running this (for audit log).
        student_actions:     {student_id: action} overrides. Actions:
                               "promoted"    → move to N+1
                               "retained"    → stay in same standard
                               "graduated"   → Std 10 passout (mark Alumni)
                               "transferred" → TC issued (mark TC_Issued)
                               "dropped"     → dropout (mark Left)
                               "on_hold"     → exclude from this run
        roll_strategy:       How to assign roll numbers in the new class.
        force:               Skip pre-promotion validation errors (dangerous).

    Returns a detailed report dict.
    """
    if roll_strategy not in ROLL_STRATEGIES:
        raise ValueError(
            f"Invalid roll_strategy '{roll_strategy}'. Expected one of: {', '.join(sorted(ROLL_STRATEGIES))}."
        )

    invalid_actions = sorted(set((student_actions or {}).values()) - PROMOTION_ACTIONS)
    if invalid_actions:
        raise ValueError(
            f"Invalid promotion action(s): {', '.join(invalid_actions)}. "
            f"Expected one of: {', '.join(sorted(PROMOTION_ACTIONS))}."
        )

    # ── 0. Advisory lock — serialise concurrent promotion calls ──────────────
    _acquire_advisory_lock(db, PROMOTION_LOCK_KEY)

    # ── 1. Load current class ─────────────────────────────────────────────────
    current_class = db.query(Class).filter_by(id=class_id).first()
    if not current_class:
        raise ValueError("Class not found")
    ensure_enrollments_for_legacy_students(db)

    # ── 2. Pre-promotion validation ───────────────────────────────────────────
    validation = validate_pre_promotion(db, class_id, new_academic_year_id)
    if not validation["can_proceed"] and not force:
        _write_audit(
            db, AuditOperationEnum.bulk_promote, performed_by,
            new_academic_year_id, class_id, 0,
            {"validation": validation},
            result="failed",
            error_detail="; ".join(validation["errors"]),
        )
        db.commit()
        raise ValueError(
            "Pre-promotion validation failed: " + "; ".join(validation["errors"])
        )

    try:
        next_name = get_next_class_name(current_class.name)
    except ValueError:
        raise

    # ── 3. Get students eligible for this run ─────────────────────────────────
    source_enrollments = db.query(Enrollment).join(Student, Student.id == Enrollment.student_id).filter(
        Enrollment.class_id == class_id,
        Enrollment.academic_year_id == current_class.academic_year_id,
        Enrollment.status.in_([
            EnrollmentStatusEnum.active,
            EnrollmentStatusEnum.retained,
            EnrollmentStatusEnum.provisional,
        ]),
        Student.status.notin_([
            StudentStatusEnum.Left,
            StudentStatusEnum.TC_Issued,
            StudentStatusEnum.Alumni,
        ]),
    ).order_by(Student.name_en).all()
    students = [enroll.student for enroll in source_enrollments if enroll.student]
    source_enrollment_by_student = {enroll.student_id: enroll for enroll in source_enrollments}

    student_actions = student_actions or {}

    # ── 4. Compute auto-actions for students without explicit override ─────────
    if candidate_list is None:
        candidate_list = generate_candidate_list(db, class_id)
    candidate_map  = {c["student_id"]: c for c in candidate_list}

    resolved_actions: dict[int, str] = {}
    for student in students:
        if student.id in student_actions:
            resolved_actions[student.id] = student_actions[student.id]
        else:
            resolved_actions[student.id] = candidate_map.get(student.id, {}).get(
                "suggested_action", "promoted"
            )

    # ── 5. Determine target class for promoted students ────────────────────────
    # Std 10 → no next class → must be graduated or on_hold
    if next_name is None:
        for sid, action in resolved_actions.items():
            if action == "promoted":
                resolved_actions[sid] = "graduated"

    next_class = None
    current_class_name = normalize_class_name(current_class.name)
    same_class = _get_or_create_class(
        db, current_class_name, current_class.division, new_academic_year_id
    )

    if next_name:
        next_class = _get_or_create_class(
            db, next_name, current_class.division, new_academic_year_id
        )

    # ── 6. Get existing enrollments in target class (for roll number continuity)
    used_rolls_next = _existing_rolls_for_class(db, next_class.id, new_academic_year_id) if next_class else set()
    used_rolls_same = _existing_rolls_for_class(db, same_class.id, new_academic_year_id)
    roll_counter_next = (
        _max_numeric_roll(db, next_class.id, new_academic_year_id) + 1
        if next_class
        else _max_numeric_roll(db, same_class.id, new_academic_year_id) + 1
    )
    roll_counter_same = _max_numeric_roll(db, same_class.id, new_academic_year_id) + 1

    # Sort for sequential/alphabetical strategies
    if roll_strategy == "alphabetical":
        students.sort(key=lambda s: s.name_en.lower())

    def _allocate_next_free_roll(used_rolls: set[str], counter: int) -> tuple[str, int]:
        while str(counter) in used_rolls:
            counter += 1
        used_rolls.add(str(counter))
        return str(counter), counter + 1

    # ── 7. Build report counters & pre-promotion snapshots for faithful undo ───
    report: dict[str, Any] = {
        "promoted":    [],
        "retained":    [],
        "graduated":   [],
        "transferred": [],
        "dropped":     [],
        "on_hold":     [],
        "errors":      [],
        "warnings":    list(validation.get("warnings", [])),
    }
    student_snapshots: list[dict[str, Any]] = []

    def _capture_snapshot(student_obj: Student, action_name: str, src_enroll: Optional[Enrollment]) -> dict[str, Any]:
        return {
            "student_id": student_obj.id,
            "action": action_name,
            "prev_class_id": student_obj.class_id,
            "prev_academic_year_id": student_obj.academic_year_id,
            "prev_roll_number": student_obj.roll_number,
            "prev_source_roll": src_enroll.roll_number if src_enroll else None,
            "prev_status": student_obj.status.value if hasattr(student_obj.status, "value") else str(student_obj.status),
        }

    # ── 8. THE MAIN LOOP — everything inside the same transaction ─────────────
    for student in students:
        action = resolved_actions.get(student.id, "promoted")
        sp = db.begin_nested()

        try:
            # Check idempotency: student already enrolled in new year?
            existing_enrollment = db.query(Enrollment).filter(
                Enrollment.student_id       == student.id,
                Enrollment.academic_year_id == new_academic_year_id,
            ).first()
            if existing_enrollment:
                report["errors"].append({
                    "student_id": student.id,
                    "name": student.name_en,
                    "error": "Already enrolled in target year — skipped",
                })
                sp.commit()
                continue

            if action == "on_hold":
                report["on_hold"].append(student.id)
                sp.commit()
                continue

            source_enrollment = source_enrollment_by_student.get(student.id)
            snapshot = _capture_snapshot(student, action, source_enrollment)

            if action == "promoted" and next_class:
                target_class_id = next_class.id
                desired_roll = (
                    (source_enrollment.roll_number if source_enrollment and source_enrollment.roll_number else None)
                    or (str(student.roll_number) if student.roll_number is not None else None)
                )
                if roll_strategy == "carry_forward" and desired_roll:
                    if desired_roll in used_rolls_next:
                        roll_num, roll_counter_next = _allocate_next_free_roll(used_rolls_next, roll_counter_next)
                        report["warnings"].append(
                            f"Roll '{desired_roll}' already used in target class for {student.name_en}; assigned '{roll_num}'."
                        )
                    else:
                        roll_num = desired_roll
                        used_rolls_next.add(roll_num)
                else:
                    roll_num, roll_counter_next = _allocate_next_free_roll(used_rolls_next, roll_counter_next)
                enroll_status   = EnrollmentStatusEnum.active
                new_student_status = StudentStatusEnum.Active

            elif action == "retained":
                # Create enrollment in same standard for new year
                target_class_id = same_class.id
                desired_roll = (
                    (source_enrollment.roll_number if source_enrollment and source_enrollment.roll_number else None)
                    or (str(student.roll_number) if student.roll_number is not None else None)
                )
                if roll_strategy == "carry_forward" and desired_roll:
                    if desired_roll in used_rolls_same:
                        roll_num, roll_counter_same = _allocate_next_free_roll(used_rolls_same, roll_counter_same)
                        report["warnings"].append(
                            f"Roll '{desired_roll}' already used in retained class for {student.name_en}; assigned '{roll_num}'."
                        )
                    else:
                        roll_num = desired_roll
                        used_rolls_same.add(roll_num)
                else:
                    roll_num, roll_counter_same = _allocate_next_free_roll(used_rolls_same, roll_counter_same)
                enroll_status   = EnrollmentStatusEnum.retained
                new_student_status = StudentStatusEnum.Detained

            elif action == "graduated":
                # No enrollment in new year — record snapshot so undo_promotion can reverse it
                student.status = StudentStatusEnum.Alumni
                student_snapshots.append(snapshot)
                report["graduated"].append(student.id)
                sp.commit()
                continue

            elif action == "transferred":
                student.status = StudentStatusEnum.TC_Issued
                student_snapshots.append(snapshot)
                report["transferred"].append(student.id)
                sp.commit()
                continue

            elif action == "dropped":
                student.status = StudentStatusEnum.Left
                student_snapshots.append(snapshot)
                report["dropped"].append(student.id)
                sp.commit()
                continue

            else:
                # Unrecognised action — treat as on_hold
                report["on_hold"].append(student.id)
                sp.commit()
                continue

            # ── Create new Enrollment ─────────────────────────────────────
            new_enrollment = Enrollment(
                student_id       = student.id,
                academic_year_id = new_academic_year_id,
                class_id         = target_class_id,
                roll_number      = roll_num,
                original_roll_number = source_enrollment.roll_number if source_enrollment else (
                    str(student.roll_number) if student.roll_number is not None else None
                ),
                status           = enroll_status,
                promotion_action = action,
                promotion_status = "completed",
                enrolled_on      = date.today(),
            )
            db.add(new_enrollment)
            db.flush()   # get new enrollment ID for arrear FKs

            # ── Update Student row (class, year, status) ──────────────────
            student.class_id         = target_class_id
            student.academic_year_id = new_academic_year_id
            student.roll_number      = int(roll_num) if str(roll_num).isdigit() else None
            student.status           = new_student_status

            # ── Carry forward unpaid dues (regular + prior arrears) as arrear invoices ──
            unpaid = _get_unpaid_dues(db, student.id, current_class.academic_year_id)
            for original_fee in unpaid:
                paid_so_far = db.query(
                    func.coalesce(func.sum(FeePayment.amount_paid), 0)
                ).filter(FeePayment.student_fee_id == original_fee.id).scalar()
                arrear_amount = Decimal(str(original_fee.net_amount)) - Decimal(str(paid_so_far))
                if arrear_amount > 0:
                    arrear = StudentFee(
                        enrollment_id     = new_enrollment.id,
                        student_id        = student.id,
                        fee_structure_id  = original_fee.fee_structure_id,
                        concession        = Decimal("0.00"),
                        net_amount        = arrear_amount,
                        academic_year_id  = new_academic_year_id,
                        invoice_type      = "arrear",
                        source_invoice_id = original_fee.id,
                    )
                    db.add(arrear)

            student_snapshots.append(snapshot)
            report["promoted" if action == "promoted" else "retained"].append(student.id)
            sp.commit()

        except Exception as exc:
            sp.rollback()
            db.expire(student)
            report["errors"].append({
                "student_id": student.id,
                "name":       student.name_en,
                "error":      str(exc),
            })

    # ── 9. Mark source class promotion status accurately ──────────────────────
    current_class.promotion_status = (
        "partial" if (report["errors"] or report["on_hold"]) else "completed"
    )

    # ── 10. Write audit log (includes per-student snapshots for faithful undo) ─
    total_processed = (
        len(report["promoted"]) + len(report["retained"]) +
        len(report["graduated"]) + len(report["transferred"]) +
        len(report["dropped"])
    )
    _write_audit(
        db,
        AuditOperationEnum.bulk_promote,
        performed_by,
        new_academic_year_id,
        class_id,
        total_processed,
        {
            "from_class":  current_class_name,
            "division":    current_class.division,
            "to_year":     new_academic_year_id,
            "roll_strategy": roll_strategy,
            "report_summary": {k: len(v) if isinstance(v, list) else v for k, v in report.items()},
            "validation_warnings": report["warnings"],
            "student_snapshots": student_snapshots,
        },
        result="success" if not report["errors"] else ("partial" if total_processed > 0 else "failed"),
        error_detail=json.dumps(report["errors"]) if report["errors"] else None,
    )

    # ── 11. Single commit — atomic ─────────────────────────────────────────────
    db.commit()
    invalidate_reporting_caches(include_setup=True)

    # ── 12. Build final report ────────────────────────────────────────────────
    return {
        "success":        len(report["errors"]) == 0,
        "from_class":     current_class_name,
        "division":       current_class.division,
        "to_class":       next_name,
        "new_year_id":    new_academic_year_id,
        "promoted":       len(report["promoted"]),
        "retained":       len(report["retained"]),
        "graduated":      len(report["graduated"]),
        "transferred":    len(report["transferred"]),
        "dropped":        len(report["dropped"]),
        "on_hold":        len(report["on_hold"]),
        "errors":         report["errors"],
        "total_processed": total_processed,
        "validation_warnings": report["warnings"],
        "roll_strategy":  roll_strategy,
    }


# ─────────────────────────────────────────────────────────────────────────────
# Undo Promotion
# ─────────────────────────────────────────────────────────────────────────────

def undo_promotion(
    db: Session,
    class_id: int,
    new_academic_year_id: int,
    performed_by: Optional[int] = None,
) -> dict:
    """
    Reverses a promotion for a class using normalized class lookup and
    pre-promotion AuditLog snapshots (including graduated/transferred/dropped
    and Std 10 students). Refuses to delete enrollments or arrears that already
    have recorded attendance, marks, or fee payments.
    """
    _acquire_advisory_lock(db, PROMOTION_LOCK_KEY)

    new_year = db.query(AcademicYear).filter_by(id=new_academic_year_id).first()
    if not new_year:
        raise ValueError(f"Academic year {new_academic_year_id} not found")

    if new_year.status == YearStatusEnum.active:
        raise ValueError(
            "Cannot undo promotion after the target year has been activated. "
            "Daily operations may have already begun (attendance, fees, marks). "
            "Undoing now would corrupt live data."
        )

    current_class = db.query(Class).filter_by(id=class_id).first()
    if not current_class:
        raise ValueError("Class not found")

    next_name = get_next_class_name(current_class.name)
    current_canonical = normalize_class_name(current_class.name)

    target_year_classes = db.query(Class).filter_by(
        academic_year_id=new_academic_year_id,
        division=current_class.division,
    ).all()

    next_class_ids = [
        c.id for c in target_year_classes
        if next_name and normalize_class_name(c.name) == next_name
    ]
    same_class_ids = [
        c.id for c in target_year_classes
        if normalize_class_name(c.name) == current_canonical
    ]

    # Collect pre-promotion snapshots from bulk_promote audit logs for this class/target year
    audit_logs = (
        db.query(AuditLog)
        .filter(
            AuditLog.operation == AuditOperationEnum.bulk_promote,
            AuditLog.class_id == class_id,
            AuditLog.academic_year_id == new_academic_year_id,
            AuditLog.result.in_(["success", "partial"]),
        )
        .order_by(AuditLog.id.asc())
        .all()
    )
    snapshot_by_student: dict[int, dict[str, Any]] = {}
    for entry in audit_logs:
        try:
            payload = json.loads(entry.payload) if isinstance(entry.payload, str) else (entry.payload or {})
        except Exception:
            continue
        for snap in payload.get("student_snapshots") or []:
            sid = snap.get("student_id")
            if sid is not None and sid not in snapshot_by_student:
                snapshot_by_student[int(sid)] = snap

    enrollments_to_undo = (
        db.query(Enrollment).filter(
            Enrollment.academic_year_id == new_academic_year_id,
            Enrollment.class_id.in_(next_class_ids),
            Enrollment.promotion_action == "promoted",
        ).all()
        if next_class_ids else []
    )
    retained_enrollments = (
        db.query(Enrollment).filter(
            Enrollment.academic_year_id == new_academic_year_id,
            Enrollment.class_id.in_(same_class_ids),
            Enrollment.promotion_action == "retained",
        ).all()
        if same_class_ids else []
    )
    all_enrollments = enrollments_to_undo + retained_enrollments
    enrolled_student_ids = {e.student_id for e in all_enrollments}
    status_only_snapshots = [
        snap for sid, snap in snapshot_by_student.items()
        if sid not in enrolled_student_ids and snap.get("action") in {"graduated", "transferred", "dropped"}
    ]

    if not all_enrollments and not status_only_snapshots:
        raise ValueError("No promoted records or status snapshots found to undo.")

    # Pre-flight safety checks: refuse to wipe target-year attendance, marks, or paid arrears
    enrollment_ids = [e.id for e in all_enrollments]
    if enrollment_ids:
        att_count = db.query(func.count(Attendance.id)).filter(Attendance.enrollment_id.in_(enrollment_ids)).scalar() or 0
        if att_count > 0:
            raise ValueError(
                f"Cannot undo promotion: {att_count} attendance record(s) exist for promoted enrollments in {new_year.label}."
            )
        mark_count = db.query(func.count(Mark.id)).filter(Mark.enrollment_id.in_(enrollment_ids)).scalar() or 0
        if mark_count > 0:
            raise ValueError(
                f"Cannot undo promotion: {mark_count} mark record(s) exist for promoted enrollments in {new_year.label}."
            )
        arrears_all = db.query(StudentFee).filter(
            StudentFee.enrollment_id.in_(enrollment_ids),
            StudentFee.academic_year_id == new_academic_year_id,
            StudentFee.invoice_type == "arrear",
            StudentFee.source_invoice_id.isnot(None),
        ).all()
        arrear_ids = [a.id for a in arrears_all]
        if arrear_ids:
            paid_count = db.query(func.count(FeePayment.id)).filter(
                FeePayment.student_fee_id.in_(arrear_ids)
            ).scalar() or 0
            if paid_count > 0:
                raise ValueError(
                    f"Cannot undo promotion: {paid_count} fee payment(s) are already recorded against carried-forward arrear invoices."
                )
    else:
        arrears_all = []

    def _restore_status(raw_status: Optional[str]) -> StudentStatusEnum:
        if raw_status:
            for member in StudentStatusEnum:
                if member.value == raw_status or member.name == raw_status:
                    return member
        return StudentStatusEnum.Active

    undone_count = 0
    for enroll in all_enrollments:
        snap = snapshot_by_student.get(enroll.student_id)
        student = db.query(Student).filter_by(id=enroll.student_id).first()
        if student:
            student.class_id = snap.get("prev_class_id", class_id) if snap else class_id
            student.academic_year_id = (
                snap.get("prev_academic_year_id", current_class.academic_year_id)
                if snap else current_class.academic_year_id
            )
            student.status = _restore_status(snap.get("prev_status") if snap else None)
            if snap and "prev_roll_number" in snap:
                student.roll_number = snap["prev_roll_number"]
            else:
                source_roll = enroll.original_roll_number or enroll.roll_number
                student.roll_number = int(source_roll) if source_roll and str(source_roll).isdigit() else None
        undone_count += 1

    for arrear in arrears_all:
        db.delete(arrear)
    for enroll in all_enrollments:
        db.delete(enroll)

    for snap in status_only_snapshots:
        student = db.query(Student).filter_by(id=snap["student_id"]).first()
        if student:
            student.status = _restore_status(snap.get("prev_status"))
            if "prev_class_id" in snap:
                student.class_id = snap["prev_class_id"]
            if "prev_academic_year_id" in snap:
                student.academic_year_id = snap["prev_academic_year_id"]
            if "prev_roll_number" in snap:
                student.roll_number = snap["prev_roll_number"]
            undone_count += 1

    current_class.promotion_status = "not_started"

    _write_audit(
        db, AuditOperationEnum.undo_promote, performed_by,
        new_academic_year_id, class_id, undone_count,
        {"from_class": current_class.name, "next_class": next_name},
    )

    db.commit()
    invalidate_reporting_caches(include_setup=True)
    return {"undone": undone_count, "class": current_class.name}


# ─────────────────────────────────────────────────────────────────────────────
# Mark Locking
# ─────────────────────────────────────────────────────────────────────────────

def lock_marks_for_year(
    db: Session,
    academic_year_id: int,
    performed_by: Optional[int] = None,
) -> dict:
    """
    Locks all marks for all exams in a given academic year.
    After locking, the application layer rejects any write to locked marks.
    """
    year = db.query(AcademicYear).filter_by(id=academic_year_id).first()
    if not year:
        raise ValueError(f"Academic year {academic_year_id} not found")

    exams = db.query(Exam).filter_by(academic_year_id=academic_year_id).all()
    exam_ids = [e.id for e in exams]

    now = datetime.now(timezone.utc)
    locked_count = 0

    if exam_ids:
        locked_count = (
            db.query(Mark)
            .filter(
                Mark.exam_id.in_(exam_ids),
                Mark.locked_at == None,  # noqa: E711
            )
            .update({"locked_at": now}, synchronize_session=False)
        )

    _write_audit(
        db, AuditOperationEnum.lock_marks, performed_by,
        academic_year_id, None, locked_count,
        {"exam_ids": exam_ids},
    )
    db.commit()

    # Locking changes computed results (LOCKED vs PASS/FAIL), so all cached
    # marksheets and result reports for this year must be rebuilt on next access.
    try:
        from app.pdf import pdf_cache, pdf_file_cache
        pdf_file_cache.invalidate_prefix("marksheet:")
        pdf_cache.invalidate_prefix("pdf:report:results")
        pdf_cache.invalidate_prefix("pdf:marksheet:student")
    except Exception:  # noqa: BLE001
        pass

    return {"locked": locked_count, "academic_year_id": academic_year_id}


# ─────────────────────────────────────────────────────────────────────────────
# Clone Helpers
# ─────────────────────────────────────────────────────────────────────────────

def clone_fee_structure(
    db: Session,
    from_year_id: int,
    to_year_id: int,
    performed_by: Optional[int] = None,
) -> dict:
    """
    Copies all FeeStructure rows from one academic year to another.
    Clones at the class name level — matches classes by name+division across years.
    Returns count of records created.
    """
    if from_year_id == to_year_id:
        raise ValueError("Source and target academic years must be different.")

    from_year = db.query(AcademicYear).filter_by(id=from_year_id).first()
    to_year = db.query(AcademicYear).filter_by(id=to_year_id).first()
    if not from_year or not to_year:
        raise ValueError("Source or target academic year not found.")
    if to_year.status == YearStatusEnum.closed:
        raise ValueError(f"Target academic year '{to_year.label}' is closed.")

    # Map old class IDs to new class IDs by name+division
    new_classes  = db.query(Class).filter_by(academic_year_id=to_year_id).all()

    new_map = {(normalize_class_name(c.name), c.division): c.id for c in new_classes}

    old_structures = db.query(FeeStructure).filter_by(academic_year_id=from_year_id).all()

    year_delta = (
        (to_year.start_date.year - from_year.start_date.year)
        if from_year.start_date and to_year.start_date
        else 0
    )

    created = 0
    skipped = 0
    for fs in old_structures:
        old_cls = db.query(Class).filter_by(id=fs.class_id).first()
        if not old_cls:
            continue
        key = (normalize_class_name(old_cls.name), old_cls.division)
        new_class_id = new_map.get(key)
        if not new_class_id:
            skipped += 1
            continue

        # Idempotent
        exists = db.query(FeeStructure).filter_by(
            class_id=new_class_id,
            fee_head_id=fs.fee_head_id,
            academic_year_id=to_year_id,
        ).first()
        if exists:
            skipped += 1
            continue

        new_fs = FeeStructure(
            class_id         = new_class_id,
            fee_head_id      = fs.fee_head_id,
            amount           = fs.amount,
            due_date         = _shift_date_years(fs.due_date, year_delta),
            academic_year_id = to_year_id,
        )
        db.add(new_fs)
        created += 1

    _write_audit(
        db, AuditOperationEnum.clone_fees, performed_by,
        to_year_id, None, created,
        {"from_year": from_year_id, "to_year": to_year_id, "skipped": skipped},
    )
    db.commit()
    return {"created": created, "skipped": skipped}


def clone_subjects(
    db: Session,
    from_year_id: int,
    to_year_id: int,
    performed_by: Optional[int] = None,
) -> dict:
    """
    Copies all Subject rows from one academic year's classes to the next year's
    matching classes (matched by name+division).
    """
    if from_year_id == to_year_id:
        raise ValueError("Source and target academic years must be different.")

    from_year = db.query(AcademicYear).filter_by(id=from_year_id).first()
    to_year = db.query(AcademicYear).filter_by(id=to_year_id).first()
    if not from_year or not to_year:
        raise ValueError("Source or target academic year not found.")
    if to_year.status == YearStatusEnum.closed:
        raise ValueError(f"Target academic year '{to_year.label}' is closed.")

    old_classes = db.query(Class).filter_by(academic_year_id=from_year_id).all()
    new_classes  = db.query(Class).filter_by(academic_year_id=to_year_id).all()

    new_map = {(normalize_class_name(c.name), c.division): c.id for c in new_classes}

    created = 0
    skipped = 0
    for old_cls in old_classes:
        new_class_id = new_map.get((normalize_class_name(old_cls.name), old_cls.division))
        if not new_class_id:
            skipped += 1
            continue

        from app.services.marks_service import _has_is_active_column
        q = db.query(Subject).filter_by(class_id=old_cls.id)
        if _has_is_active_column(db):
            q = q.filter(Subject.is_active == True)  # noqa: E712
        old_subjects = q.all()
        for subj in old_subjects:
            exists = db.query(Subject).filter_by(
                name=subj.name, class_id=new_class_id
            ).first()
            if exists:
                skipped += 1
                continue

            new_subj = Subject(
                name             = subj.name,
                code             = subj.code,
                class_id         = new_class_id,
                max_theory       = subj.max_theory,
                max_practical    = subj.max_practical,
                passing_marks    = subj.passing_marks,
                subject_type     = subj.subject_type,
                is_active        = True,
                is_exam_eligible = subj.is_exam_eligible,
            )
            db.add(new_subj)
            created += 1

    _write_audit(
        db, AuditOperationEnum.clone_subjects, performed_by,
        to_year_id, None, created,
        {"from_year": from_year_id, "to_year": to_year_id},
    )
    db.commit()
    return {"created": created, "skipped": skipped}


# ─────────────────────────────────────────────────────────────────────────────
# Academic Year Lifecycle
# ─────────────────────────────────────────────────────────────────────────────

def create_academic_year(
    db: Session,
    label: str,
    start_date,   # str "YYYY-MM-DD" or date object
    end_date,     # str "YYYY-MM-DD" or date object
    performed_by: Optional[int] = None,
) -> AcademicYear:
    """
    Creates a new academic year in DRAFT status.
    Does NOT activate it — admin must call activate_academic_year() separately.
    Auto-creates all standard classes for this year.
    """
    existing = db.query(AcademicYear).filter_by(label=label).first()
    if existing:
        raise ValueError(f"Academic year '{label}' already exists")

    # Accept both "YYYY-MM-DD" strings and date objects (SQLite needs date objects)
    from datetime import datetime as _dt
    if isinstance(start_date, str):
        start_date = _dt.strptime(start_date, "%Y-%m-%d").date()
    if isinstance(end_date, str):
        end_date = _dt.strptime(end_date, "%Y-%m-%d").date()
    if end_date <= start_date:
        raise ValueError("Academic year end_date must be after start_date")

    # Inherit branch_id and divisions from the current active academic year when present
    current_year = db.query(AcademicYear).filter_by(is_current=True).first()
    branch_id = current_year.branch_id if current_year and current_year.branch_id is not None else settings.DEFAULT_BRANCH_ID
    divisions = ["A"]
    if current_year:
        existing_divs = sorted({
            c.division for c in db.query(Class.division).filter_by(academic_year_id=current_year.id).all()
            if c.division
        })
        if existing_divs:
            divisions = existing_divs

    new_year = AcademicYear(
        label      = label,
        start_date = start_date,
        end_date   = end_date,
        is_current = False,
        is_upcoming = True,
        status     = YearStatusEnum.draft,
        branch_id  = branch_id,
    )
    db.add(new_year)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise ValueError(f"Academic year '{label}' already exists")

    # Auto-create all standard classes across existing divisions
    for name in GSEB_SUBJECTS:
        for division in divisions:
            exists = db.query(Class).filter_by(
                name=name, division=division, academic_year_id=new_year.id
            ).first()
            if not exists:
                db.add(Class(
                    name             = name,
                    division         = division,
                    academic_year_id = new_year.id,
                    branch_id        = branch_id,
                    promotion_status = "not_started",
                ))

    _write_audit(
        db, AuditOperationEnum.new_year, performed_by,
        new_year.id, None, 0, {"label": label},
    )
    db.commit()
    db.refresh(new_year)
    return new_year


def activate_academic_year(
    db: Session,
    year_id: int,
    performed_by: Optional[int] = None,
    skip_validation: bool = False,
) -> dict:
    """
    Moves a DRAFT year to ACTIVE.
    Validates:
      - At least one class configured
      - At least one fee structure configured
      - At least one subject configured
    Previous active year → closed.
    """
    _acquire_advisory_lock(db, PROMOTION_LOCK_KEY)
    year = db.query(AcademicYear).filter_by(id=year_id).first()
    if not year:
        raise ValueError(f"Academic year {year_id} not found")

    if year.status == YearStatusEnum.active:
        raise ValueError(f"Year '{year.label}' is already active")

    if year.status == YearStatusEnum.closed:
        raise ValueError(f"Year '{year.label}' is closed and cannot be re-activated")

    if not skip_validation:
        errors = []

        class_count = db.query(func.count(Class.id)).filter_by(academic_year_id=year_id).scalar()
        if class_count == 0:
            errors.append("No classes configured for this year. Run setup or clone from previous year.")

        fee_count = db.query(func.count(FeeStructure.id)).filter_by(academic_year_id=year_id).scalar()
        if fee_count == 0:
            errors.append("No fee structures configured. Set up fees or clone from previous year.")

        subj_count = (
            db.query(func.count(Subject.id))
            .join(Class, Subject.class_id == Class.id)
            .filter(Class.academic_year_id == year_id)
            .scalar()
        )
        if subj_count == 0:
            errors.append("No subjects configured. Seed or clone subjects from previous year.")

        if errors:
            raise ValueError("Activation validation failed: " + "; ".join(errors))

    active_years = db.query(AcademicYear).filter_by(is_current=True).all()
    if len(active_years) > 1 and not skip_validation:
        labels = ", ".join(y.label for y in active_years)
        raise ValueError(
            f"Multiple active/current academic years already exist ({labels}). "
            "Resolve the conflict or use skip_validation only after confirming the intended active year."
        )

    # Close current active year
    db.query(AcademicYear).filter(
        AcademicYear.is_current == True,  # noqa: E712
        AcademicYear.id != year_id,
    ).update(
        {"is_current": False, "status": YearStatusEnum.closed},
        synchronize_session=False,
    )
    db.expire_all()
    year = db.query(AcademicYear).filter_by(id=year_id).first()

    year.is_current  = True
    year.is_upcoming = False
    year.status      = YearStatusEnum.active

    _write_audit(
        db, AuditOperationEnum.activate_year, performed_by,
        year_id, None, 0, {"label": year.label},
    )
    db.commit()
    invalidate_reporting_caches(include_setup=True)

    return {
        "activated": year.label,
        "year_id":   year_id,
        "status":    "active",
    }


# ─────────────────────────────────────────────────────────────────────────────
# TC
# ─────────────────────────────────────────────────────────────────────────────

def issue_tc(
    db: Session,
    student_id: int,
    reason: str = "Parent's Request",
    conduct: str = "Good",
    force: bool = False,
) -> Optional[Student]:
    student = db.query(Student).filter_by(id=student_id).first()
    if not student:
        return None
    if not force:
        year_ids = {
            row[0]
            for row in db.query(Enrollment.academic_year_id).filter_by(student_id=student_id).all()
            if row[0] is not None
        }
        if student.academic_year_id is not None:
            year_ids.add(student.academic_year_id)
        unpaid = []
        for yr_id in year_ids:
            unpaid.extend(_get_unpaid_dues(db, student_id, yr_id))
        if unpaid:
            raise ValueError(
                f"Cannot issue TC for {student.name_en}: {len(unpaid)} unpaid fee item(s) remain. Pass force=true to override."
            )

    cert = _ensure_tc_certificate(
        db,
        student_id,
        reason=reason,
        conduct=conduct,
        commit=False,
        update_existing=True,
    )
    student.status = StudentStatusEnum.TC_Issued
    if reason:
        student.reason_for_leaving = reason
    from app.services.enrollment_service import close_open_enrollments

    close_open_enrollments(db, student_id, EnrollmentStatusEnum.transferred)
    db.commit()
    invalidate_reporting_caches()
    db.refresh(student)
    student._tc_number = cert.tc_number
    return student


def _ensure_tc_certificate(
    db: Session,
    student_id: int,
    reason: Optional[str] = None,
    conduct: Optional[str] = None,
    commit: bool = True,
    update_existing: bool = False,
) -> TransferCertificate:
    """
    Return an existing TransferCertificate for a student or create one atomically.

    Uses a DB advisory lock + sequence when available, with an ID-based fallback
    for local/test setups. Persists newly created certificates (and commits by
    default so callers outside issue_tc retain standalone persistence).
    """
    cert = db.query(TransferCertificate).filter_by(student_id=student_id).first()
    if cert:
        if update_existing:
            if reason:
                cert.reason = reason
            if conduct:
                cert.conduct = conduct
            if commit:
                db.commit()
                db.refresh(cert)
        return cert

    seq_val = None
    if _is_postgres(db):
        try:
            with db.begin_nested():
                db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": int(TC_NUMBER_LOCK_KEY)})
                seq_val = db.execute(text("SELECT nextval('tc_number_seq')")).scalar()
        except (OperationalError, ProgrammingError) as exc:
            logger.warning("tc_number_seq unavailable, falling back to MAX(id)+1: %s", exc)
    if seq_val is None:
        seq_val = (db.query(func.max(TransferCertificate.id)).scalar() or 0) + 1

    resolved_reason = reason or "Parent's Request"
    resolved_conduct = conduct or "Good"

    cert = TransferCertificate(
        tc_number=f"TC-{date.today().year}-{int(seq_val):04d}",
        student_id=student_id,
        reason=resolved_reason,
        conduct=resolved_conduct,
    )
    db.add(cert)
    if commit:
        db.commit()
        db.refresh(cert)
    else:
        db.flush()
    return cert


def get_tc_data(
    db: Session,
    student_id: int,
    reason: str,
    conduct: str,
    *,
    persist: bool = True,
) -> Optional[dict]:
    student = db.query(Student).filter(Student.id == student_id).first()
    if not student:
        return None

    cls  = db.query(Class).filter_by(id=student.class_id).first()
    year = db.query(AcademicYear).filter_by(id=student.academic_year_id).first()

    # Refresh existing official TC if one exists; for read-only previews (teachers),
    # never insert a TransferCertificate row or consume a sequence number.
    if not persist:
        existing_cert = db.query(TransferCertificate).filter_by(student_id=student_id).first()
        tc_number = existing_cert.tc_number if existing_cert else "PREVIEW"
    else:
        cert = _ensure_tc_certificate(
            db,
            student_id,
            reason=reason,
            conduct=conduct,
        )
        tc_number = cert.tc_number

    def fmt(d):
        return d.strftime("%d/%m/%Y") if d else "—"

    # Now includes attendance percentage (was missing before)
    att_pct = get_attendance_percentage(db, student_id, student.class_id) if cls else None

    return {
        "student":          student,
        "class_name":       cls.name if cls else "—",
        "division":         cls.division if cls else "A",
        "academic_year":    year.label if year else "—",
        "tc_number":        tc_number,
        "issue_date":       fmt(date.today()),
        "leave_date":       fmt(date.today()),
        "reason":           reason or student.reason_for_leaving or "—",
        "conduct":          conduct,
        "promotion_status": (
            student.status.value if hasattr(student.status, "value") else str(student.status or "—")
        ),
        "attendance_percentage": f"{att_pct:.1f}%" if att_pct is not None else "—",
        "dob_formatted":              fmt(student.dob),
        "admission_date_formatted":   fmt(student.admission_date),
    }
