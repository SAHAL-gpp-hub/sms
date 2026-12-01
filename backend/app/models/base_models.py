"""
base_models.py — Complete rewrite incorporating all planning-doc requirements.

New models vs previous version:
  - Enrollment         : central year-scoped node (THE critical missing piece)
  - AcademicCalendar   : term / holiday / event calendar per year
  - ReportCard         : stored PDF path + is_locked flag
  - AuditLog           : every bulk operation logged with before/after state

Updated models:
  - AcademicYear       : added status (draft/active/closed), is_upcoming
  - Class              : added capacity, medium, promotion_status
  - Subject            : added code, is_exam_eligible, passing_marks
  - Exam               : added weightage
  - Student            : added reason_for_leaving, previous_school; extended status enum
  - Mark               : added locked_at
  - StudentFee         : added invoice_type, source_invoice_id (for arrears)
"""

import enum
from sqlalchemy import (
    Boolean, CheckConstraint, Column, Date, DateTime, Enum,
    ForeignKey, Index, Integer, JSON, Numeric, String, Text, UniqueConstraint,
)
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from app.core.database import Base


# ─────────────────────────────────────────────────────────────────────────────
# Enumerations
# ─────────────────────────────────────────────────────────────────────────────

class GenderEnum(str, enum.Enum):
    M     = "M"
    F     = "F"
    Other = "Other"


class StudentStatusEnum(str, enum.Enum):
    Active      = "Active"
    TC_Issued   = "TC_Issued"
    Left        = "Left"
    Passed_Out  = "Passed_Out"
    Alumni      = "Alumni"       # NEW: Std 10/12 graduate, permanent record
    On_Hold     = "On_Hold"      # NEW: decision pending (compartment etc.)
    Detained    = "Detained"     # NEW: failed, will repeat same standard
    Provisional = "Provisional"  # NEW: compartment student, pending result


class YearStatusEnum(str, enum.Enum):
    draft  = "draft"   # being configured, no live ops
    active = "active"  # current operational year
    closed = "closed"  # ended, all data read-only


class EnrollmentStatusEnum(str, enum.Enum):
    active      = "active"
    retained    = "retained"     # failed/detained, same standard next year
    graduated   = "graduated"    # completed Std 10/12
    transferred = "transferred"  # TC issued
    dropped     = "dropped"      # dropped out
    provisional = "provisional"  # compartment, result pending
    on_hold     = "on_hold"      # decision pending


class CalendarEventTypeEnum(str, enum.Enum):
    holiday      = "holiday"
    exam_period  = "exam_period"
    term_start   = "term_start"
    term_end     = "term_end"
    event        = "event"


class AuditOperationEnum(str, enum.Enum):
    bulk_promote   = "bulk_promote"
    undo_promote   = "undo_promote"
    new_year       = "new_year"
    activate_year  = "activate_year"
    close_year     = "close_year"
    lock_marks     = "lock_marks"
    issue_tc       = "issue_tc"
    clone_subjects = "clone_subjects"
    clone_fees     = "clone_fees"
    student_activation_started = "student_activation_started"
    student_activation_verified = "student_activation_verified"
    student_activation_completed = "student_activation_completed"
    student_activation_failed = "student_activation_failed"
    parent_auto_linked = "parent_auto_linked"


class ImportStatusEnum(str, enum.Enum):
    completed = "completed"
    rolled_back = "rolled_back"


class DataAuditActionEnum(str, enum.Enum):
    create = "create"
    update = "update"
    delete = "delete"


class OperationJobStatusEnum(str, enum.Enum):
    pending = "pending"
    running = "running"
    completed = "completed"
    failed = "failed"
    cancelled = "cancelled"


class CorrectionRequestStatusEnum(str, enum.Enum):
    pending = "pending"
    approved = "approved"
    rejected = "rejected"


class ActivationInviteStatusEnum(str, enum.Enum):
    pending = "pending"
    used = "used"
    revoked = "revoked"
    expired = "expired"


class AttendanceStatusEnum(str, enum.Enum):
    # The only two attendance statuses the system supports.
    # NOTE: the live DB column is a plain VARCHAR(5) (not a PG enum); this enum
    # documents the contract and is enforced by a CHECK constraint + Pydantic
    # validation. Migration `q1a2b3c4d5e6f` converts any legacy L/OL rows to "A".
    present = "P"
    absent  = "A"


# ─────────────────────────────────────────────────────────────────────────────
# Reference / Setup Tables
# ─────────────────────────────────────────────────────────────────────────────

class Branch(Base):
    __tablename__ = "branches"

    id = Column(Integer, primary_key=True)
    name = Column(Text, nullable=False)
    address = Column(Text, nullable=True)
    phone = Column(Text, nullable=True)
    gseb_affiliation_no = Column(Text, nullable=True)
    is_active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class AcademicYear(Base):
    __tablename__ = "academic_years"

    id          = Column(Integer, primary_key=True)
    label       = Column(String(10), nullable=False, unique=True)
    start_date  = Column(Date, nullable=False)
    end_date    = Column(Date, nullable=False)
    is_current  = Column(Boolean, default=False)          # legacy compat
    is_upcoming = Column(Boolean, default=False)          # NEW
    status      = Column(                                 # NEW
        Enum(YearStatusEnum),
        nullable=False,
        default=YearStatusEnum.draft,
    )
    branch_id   = Column(Integer, ForeignKey("branches.id"), nullable=True, index=True)

    # Relationships
    enrollments = relationship("Enrollment", back_populates="academic_year")
    calendar    = relationship("AcademicCalendar", back_populates="academic_year",
                               cascade="all, delete-orphan")


class Class(Base):
    __tablename__ = "classes"

    id               = Column(Integer, primary_key=True)
    name             = Column(String(20), nullable=False)
    division         = Column(String(5), nullable=True)
    academic_year_id = Column(Integer, ForeignKey("academic_years.id"))
    capacity         = Column(Integer, nullable=True)           # NEW max students
    medium           = Column(String(20), default="English")    # NEW English/Gujarati/Both
    promotion_status = Column(                                  # NEW idempotency lock
        String(20),
        nullable=False,
        default="not_started",
    )
    branch_id        = Column(Integer, ForeignKey("branches.id"), nullable=True, index=True)
    # promotion_status values: not_started / in_progress / completed


class AcademicCalendar(Base):   # NEW
    __tablename__ = "academic_calendar"

    id               = Column(Integer, primary_key=True)
    academic_year_id = Column(Integer, ForeignKey("academic_years.id", ondelete="CASCADE"), nullable=False)
    event_type       = Column(Enum(CalendarEventTypeEnum), nullable=False)
    title            = Column(String(200), nullable=False)
    start_date       = Column(Date, nullable=False)
    end_date         = Column(Date, nullable=False)
    description      = Column(Text, nullable=True)
    affects_attendance = Column(Boolean, nullable=False, default=True)
    created_at       = Column(DateTime(timezone=True), server_default=func.now())

    academic_year = relationship("AcademicYear", back_populates="calendar")


# ─────────────────────────────────────────────────────────────────────────────
# Enrollment  (THE central year-scoped node)
# ─────────────────────────────────────────────────────────────────────────────

class Enrollment(Base):
    """
    One row per student per academic year.

    This is the architectural fix for the entire year-end system. Previously,
    attendance, marks, and fees all FK'd to student_id — a permanent identity
    that changes meaning each year. Now they should FK to enrollment_id, which
    is fully year-scoped.

    Migration back-fills enrollments from existing student rows, so existing
    data is preserved. New promotions create new Enrollment rows instead of
    mutating the Student row.
    """
    __tablename__ = "enrollments"
    __table_args__ = (
        UniqueConstraint("student_id", "academic_year_id", name="uq_enrollment_student_year"),
        Index("ix_enrollments_class_id_academic_year_id_status", "class_id", "academic_year_id", "status"),
    )

    id               = Column(Integer, primary_key=True)
    student_id       = Column(Integer, ForeignKey("students.id", ondelete="RESTRICT"), nullable=False)
    academic_year_id = Column(Integer, ForeignKey("academic_years.id"), nullable=False, index=True)
    class_id         = Column(Integer, ForeignKey("classes.id"), nullable=False, index=True)
    roll_number      = Column(String(30), nullable=True)   # string: supports "2025-07-A-01"
    original_roll_number = Column(String(30), nullable=True)
    status           = Column(
        Enum(EnrollmentStatusEnum),
        nullable=False,
        default=EnrollmentStatusEnum.active,
    )
    promotion_action = Column(String(20), nullable=True)   # promoted/retained/graduated/etc.
    promotion_status = Column(String(20), nullable=False, default="not_started")
                                                           # not_started / completed (idempotency)
    enrolled_on      = Column(Date, nullable=False, default=func.current_date())
    reason_for_leaving = Column(Text, nullable=True)
    created_at       = Column(DateTime(timezone=True), server_default=func.now())

    # Relationships
    student      = relationship("Student", back_populates="enrollments")
    academic_year = relationship("AcademicYear", back_populates="enrollments")
    class_obj = relationship("Class")
    report_cards = relationship("ReportCard", back_populates="enrollment",
                                cascade="all, delete-orphan")


# ─────────────────────────────────────────────────────────────────────────────
# Students
# ─────────────────────────────────────────────────────────────────────────────

class Student(Base):
    __tablename__ = "students"

    id               = Column(Integer, primary_key=True)
    student_id       = Column(String(20), unique=True, nullable=False)
    gr_number        = Column(String(20), nullable=True, index=True)   # index added
    name_en          = Column(String(100), nullable=False)
    name_gu          = Column(String(100), nullable=False)
    dob              = Column(Date, nullable=False)
    gender           = Column(Enum(GenderEnum), nullable=False)
    class_id         = Column(Integer, ForeignKey("classes.id"), index=True)
    roll_number      = Column(Integer, nullable=True)   # legacy; use enrollment.roll_number
    father_name      = Column(String(100), nullable=False)
    mother_name      = Column(String(100), nullable=True)
    contact          = Column(String(20), nullable=False)
    student_phone    = Column(String(20), nullable=True)
    guardian_email   = Column(String(100), nullable=True, index=True)
    guardian_phone   = Column(String(20), nullable=True)
    address          = Column(Text, nullable=True)
    category         = Column(String(10), nullable=True)
    aadhar_last4     = Column(String(4), nullable=True)
    admission_date   = Column(Date, nullable=False)
    academic_year_id = Column(Integer, ForeignKey("academic_years.id"), nullable=False, index=True)
    branch_id        = Column(Integer, ForeignKey("branches.id"), nullable=True, index=True)
    parent_user_id   = Column(Integer, ForeignKey("users.id"), nullable=True)
    status           = Column(
        Enum(StudentStatusEnum),
        default=StudentStatusEnum.Active,
        index=True,
    )
    photo_path          = Column(String(255), nullable=True)
    reason_for_leaving  = Column(Text, nullable=True)      # NEW mandatory for dropout
    previous_school     = Column(Text, nullable=True)      # NEW for transfer-in students
    created_at          = Column(DateTime(timezone=True), server_default=func.now())

    # Relationships
    enrollments = relationship("Enrollment", back_populates="student",
                               order_by="Enrollment.academic_year_id")


# ─────────────────────────────────────────────────────────────────────────────
# Import Audit
# ─────────────────────────────────────────────────────────────────────────────

class ImportBatch(Base):
    __tablename__ = "import_batches"

    id                 = Column(Integer, primary_key=True)
    entity_type        = Column(String(32), nullable=False, index=True)
    file_name          = Column(String(255), nullable=False)
    file_format        = Column(String(16), nullable=False)
    merge_mode         = Column(String(32), nullable=False, default="skip_duplicates")
    status             = Column(Enum(ImportStatusEnum), nullable=False, default=ImportStatusEnum.completed, index=True)
    total_rows         = Column(Integer, nullable=False, default=0)
    imported_rows      = Column(Integer, nullable=False, default=0)
    skipped_rows       = Column(Integer, nullable=False, default=0)
    error_rows         = Column(Integer, nullable=False, default=0)
    summary            = Column(JSON, nullable=True)
    rollback_summary   = Column(JSON, nullable=True)
    created_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at         = Column(DateTime(timezone=True), server_default=func.now())
    rolled_back_at     = Column(DateTime(timezone=True), nullable=True)

    created_by = relationship("User")
    items = relationship("ImportBatchItem", back_populates="batch", cascade="all, delete-orphan")


class ImportBatchItem(Base):
    __tablename__ = "import_batch_items"

    id              = Column(Integer, primary_key=True)
    import_batch_id = Column(Integer, ForeignKey("import_batches.id", ondelete="CASCADE"), nullable=False, index=True)
    entity_type     = Column(String(32), nullable=False, index=True)
    entity_id       = Column(Integer, nullable=True)
    action          = Column(String(32), nullable=False)
    payload         = Column(JSON, nullable=True)
    created_at      = Column(DateTime(timezone=True), server_default=func.now())

    batch = relationship("ImportBatch", back_populates="items")


# ─────────────────────────────────────────────────────────────────────────────
# Academic Content
# ─────────────────────────────────────────────────────────────────────────────

class Subject(Base):
    __tablename__ = "subjects"

    id              = Column(Integer, primary_key=True)
    name            = Column(String(100), nullable=False)
    code            = Column(String(20), nullable=True)     # NEW e.g. MATH, ENG
    class_id        = Column(Integer, ForeignKey("classes.id"))
    max_theory      = Column(Integer, default=100)
    max_practical   = Column(Integer, default=0)
    passing_marks   = Column(Integer, nullable=True)        # NEW explicit passing threshold
    subject_type    = Column(String(20), default="Theory")
    is_active       = Column(Boolean, default=True, nullable=False)
    is_exam_eligible = Column(Boolean, default=True, nullable=False)  # NEW

    exam_configs = relationship(
        "ExamSubjectConfig", back_populates="subject", cascade="all, delete-orphan"
    )


class Exam(Base):
    __tablename__ = "exams"

    id               = Column(Integer, primary_key=True)
    name             = Column(String(50), nullable=False)
    class_id         = Column(Integer, ForeignKey("classes.id"), index=True)
    exam_date        = Column(Date, nullable=True)
    academic_year_id = Column(Integer, ForeignKey("academic_years.id"), index=True)
    weightage        = Column(Numeric(5, 2), nullable=True)  # NEW % contribution to final

    subject_configs = relationship(
        "ExamSubjectConfig", back_populates="exam", cascade="all, delete-orphan"
    )


class ExamSubjectConfig(Base):
    __tablename__ = "exam_subject_configs"
    __table_args__ = (
        UniqueConstraint("exam_id", "subject_id", name="uq_exam_subject_config"),
    )

    id            = Column(Integer, primary_key=True)
    exam_id       = Column(Integer, ForeignKey("exams.id", ondelete="CASCADE"), nullable=False)
    subject_id    = Column(Integer, ForeignKey("subjects.id", ondelete="CASCADE"), nullable=False)
    max_theory    = Column(Integer, nullable=False)
    max_practical = Column(Integer, nullable=False, default=0)

    exam    = relationship("Exam",    back_populates="subject_configs")
    subject = relationship("Subject", back_populates="exam_configs")


class Mark(Base):
    __tablename__ = "marks"
    __table_args__ = (
        UniqueConstraint("enrollment_id", "subject_id", "exam_id", name="uq_mark_enrollment_subject_exam"),
    )

    id              = Column(Integer, primary_key=True)
    enrollment_id   = Column(Integer, ForeignKey("enrollments.id", ondelete="CASCADE"), nullable=True, index=True)
    student_id      = Column(Integer, ForeignKey("students.id"), nullable=True, index=True)  # legacy mirror
    subject_id      = Column(Integer, ForeignKey("subjects.id"))
    exam_id         = Column(Integer, ForeignKey("exams.id"))
    theory_marks    = Column(Numeric(5, 2), nullable=True)
    practical_marks = Column(Numeric(5, 2), nullable=True)
    is_absent       = Column(Boolean, default=False)
    locked_at       = Column(DateTime(timezone=True), nullable=True)   # NEW


# ─────────────────────────────────────────────────────────────────────────────
# Homework Module (NEW)
# ─────────────────────────────────────────────────────────────────────────────

class HomeworkStatusEnum(str, enum.Enum):
    draft = "draft"
    published = "published"
    archived = "archived"


class HomeworkPriorityEnum(str, enum.Enum):
    low = "low"
    normal = "normal"
    high = "high"
    urgent = "urgent"


class HomeworkActivityActionEnum(str, enum.Enum):
    created = "created"
    updated = "updated"
    published = "published"
    archived = "archived"
    reopened = "reopened"
    completed = "completed"
    completion_removed = "completion_removed"
    deleted = "deleted"
    attachment_added = "attachment_added"
    attachment_removed = "attachment_removed"


class AttachmentScanStatusEnum(str, enum.Enum):
    pending = "pending"
    clean = "clean"
    infected = "infected"
    skipped = "skipped"


class Homework(Base):
    __tablename__ = "homework"
    __table_args__ = (
        Index("ix_homework_teacher_id", "teacher_id"),
        Index("ix_homework_class_subject_year", "class_id", "subject_id", "academic_year_id"),
        Index("ix_homework_due_date", "due_date"),
        Index("ix_homework_status", "status"),
        Index("ix_homework_class_due_date", "class_id", "due_date"),
        Index("ix_homework_is_deleted", "is_deleted"),
    )

    id               = Column(Integer, primary_key=True)
    teacher_id       = Column(Integer, ForeignKey("users.id"), nullable=False)
    class_id         = Column(Integer, ForeignKey("classes.id"), nullable=False)
    subject_id       = Column(Integer, ForeignKey("subjects.id"), nullable=False)
    academic_year_id = Column(Integer, ForeignKey("academic_years.id"), nullable=False)
    title            = Column(String(200), nullable=False)
    description      = Column(Text, nullable=True)
    instructions     = Column(Text, nullable=True)
    due_date         = Column(Date, nullable=False)
    priority         = Column(String(10), nullable=False, default="normal")
    estimated_minutes = Column(Integer, nullable=True)
    reference_links  = Column(JSON, nullable=True)
    status           = Column(String(20), nullable=False, default="published")
    is_deleted       = Column(Boolean, nullable=False, default=False)
    deleted_at       = Column(DateTime(timezone=True), nullable=True)
    deleted_by       = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at       = Column(DateTime(timezone=True), server_default=func.now())
    updated_at       = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    teacher       = relationship("User", foreign_keys=[teacher_id])
    class_ref     = relationship("Class", foreign_keys=[class_id])
    subject       = relationship("Subject", foreign_keys=[subject_id])
    academic_year = relationship("AcademicYear", foreign_keys=[academic_year_id])
    attachments   = relationship("HomeworkAttachment", back_populates="homework", cascade="all, delete-orphan")
    completions   = relationship("HomeworkCompletion", back_populates="homework")


class HomeworkAttachment(Base):
    __tablename__ = "homework_attachments"

    id           = Column(Integer, primary_key=True)
    homework_id  = Column(Integer, ForeignKey("homework.id", ondelete="CASCADE"), nullable=False, index=True)
    file_name    = Column(String(255), nullable=False)
    file_path    = Column(String(500), nullable=False)
    file_size    = Column(Integer, nullable=False)
    mime_type    = Column(String(100), nullable=False)
    scan_status  = Column(String(20), nullable=False, default="pending")
    uploaded_at  = Column(DateTime(timezone=True), server_default=func.now())

    homework = relationship("Homework", back_populates="attachments")


class HomeworkCompletion(Base):
    __tablename__ = "homework_completions"
    __table_args__ = (
        UniqueConstraint("homework_id", "student_id", name="uq_homework_completion_student"),
        Index("ix_homework_completions_student_id", "student_id"),
        Index("ix_homework_completions_completed_at", "completed_at"),
    )

    id                   = Column(Integer, primary_key=True)
    homework_id          = Column(Integer, ForeignKey("homework.id"), nullable=False, index=True)
    student_id           = Column(Integer, ForeignKey("students.id"), nullable=False)
    completed_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    completed_at         = Column(DateTime(timezone=True), server_default=func.now())
    ip_address           = Column(String(64), nullable=True)
    is_deleted           = Column(Boolean, nullable=False, default=False)
    deleted_at           = Column(DateTime(timezone=True), nullable=True)

    homework          = relationship("Homework", back_populates="completions")
    student           = relationship("Student", foreign_keys=[student_id])
    completed_by_user = relationship("User", foreign_keys=[completed_by_user_id])


class HomeworkActivityLog(Base):
    __tablename__ = "homework_activity_log"
    __table_args__ = (
        Index("ix_homework_activity_log_homework_created", "homework_id", "created_at"),
    )

    id          = Column(Integer, primary_key=True)
    homework_id = Column(Integer, ForeignKey("homework.id"), nullable=False)
    user_id     = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    action      = Column(String(30), nullable=False)
    details     = Column(JSON, nullable=True)
    ip_address  = Column(String(64), nullable=True)
    created_at  = Column(DateTime(timezone=True), server_default=func.now())

    homework = relationship("Homework")
    user     = relationship("User", foreign_keys=[user_id])


# ─────────────────────────────────────────────────────────────────────────────
# Report Cards  (NEW)
# ─────────────────────────────────────────────────────────────────────────────

class ReportCard(Base):
    __tablename__ = "report_cards"
    __table_args__ = (
        UniqueConstraint("enrollment_id", "exam_id", name="uq_report_card_enrollment_exam"),
    )

    id            = Column(Integer, primary_key=True)
    enrollment_id = Column(Integer, ForeignKey("enrollments.id", ondelete="CASCADE"), nullable=False)
    exam_id       = Column(Integer, ForeignKey("exams.id"), nullable=True)
    pdf_path      = Column(String(500), nullable=True)
    is_locked     = Column(Boolean, nullable=False, default=False)
    generated_at  = Column(DateTime(timezone=True), server_default=func.now())
    locked_at     = Column(DateTime(timezone=True), nullable=True)

    enrollment = relationship("Enrollment", back_populates="report_cards")


# ─────────────────────────────────────────────────────────────────────────────
# Fees
# ─────────────────────────────────────────────────────────────────────────────

class FeeHead(Base):
    __tablename__ = "fee_heads"

    id          = Column(Integer, primary_key=True)
    name        = Column(String(100), nullable=False)
    frequency   = Column(String(20), nullable=False)
    description = Column(Text, nullable=True)
    is_active   = Column(Boolean, default=True)


class FeeStructure(Base):
    __tablename__ = "fee_structures"
    __table_args__ = (
        UniqueConstraint("class_id", "fee_head_id", "academic_year_id", name="uq_fee_structure_class_head_year"),
    )

    id               = Column(Integer, primary_key=True)
    class_id         = Column(Integer, ForeignKey("classes.id"))
    fee_head_id      = Column(Integer, ForeignKey("fee_heads.id"))
    amount           = Column(Numeric(10, 2), nullable=False)
    due_date         = Column(Date, nullable=True)
    academic_year_id = Column(Integer, ForeignKey("academic_years.id"))


class StudentFee(Base):
    __tablename__ = "student_fees"

    id                = Column(Integer, primary_key=True)
    enrollment_id     = Column(Integer, ForeignKey("enrollments.id", ondelete="CASCADE"), nullable=True, index=True)
    student_id        = Column(Integer, ForeignKey("students.id"), nullable=True, index=True)  # legacy mirror
    fee_structure_id  = Column(Integer, ForeignKey("fee_structures.id"))
    concession        = Column(Numeric(10, 2), default=0)
    net_amount        = Column(Numeric(10, 2), nullable=False)
    academic_year_id  = Column(Integer, ForeignKey("academic_years.id"), nullable=True, index=True)
    invoice_type      = Column(String(10), nullable=False, default="regular")  # regular/arrear
    source_invoice_id = Column(Integer, ForeignKey("student_fees.id"), nullable=True)  # for arrears
    # Month-based flexible payment tracking. School year = 12 months; a payment
    # covers a contiguous number of months (3/6/9/12). Written atomically to ALL
    # fee rows for a student+year by allocate_payment() on every payment.
    months_paid = Column(Integer, nullable=False, default=0)  # 0..12



class FeePayment(Base):
    __tablename__ = "fee_payments"

    id             = Column(Integer, primary_key=True)
    student_fee_id = Column(Integer, ForeignKey("student_fees.id"))
    amount_paid    = Column(Numeric(10, 2), nullable=False)
    payment_date   = Column(Date, nullable=False, index=True)
    mode           = Column(String(20), nullable=False)
    receipt_number = Column(String(30), unique=False, index=True)
    collected_by   = Column(String(100), nullable=True)
    online_order_id = Column(Integer, ForeignKey("online_payment_orders.id"), nullable=True)
    months_covered = Column(Integer, nullable=True)
    notes          = Column(Text, nullable=True)


class OnlinePaymentOrder(Base):
    __tablename__ = "online_payment_orders"
    __table_args__ = (
        CheckConstraint(
            "status IN ('created', 'paid', 'failed', 'expired')",
            name="online_payment_status_check",
        ),
    )

    id                  = Column(Integer, primary_key=True)
    student_fee_id      = Column(Integer, ForeignKey("student_fees.id"), nullable=True)
    student_id          = Column(Integer, ForeignKey("students.id"), nullable=True, index=True)
    scope               = Column(String(30), nullable=False, default="single_fee")
    payment_option      = Column(String(20), nullable=True)
    razorpay_order_id   = Column(Text, unique=True, nullable=False)
    razorpay_payment_id = Column(Text, nullable=True)
    razorpay_signature  = Column(Text, nullable=True)
    amount              = Column(Numeric(10, 2), nullable=False)
    net_amount          = Column(Numeric(10, 2), nullable=False)
    platform_charge     = Column(Numeric(10, 2), nullable=False, default=0)
    gross_amount        = Column(Numeric(10, 2), nullable=False)
    currency            = Column(String(3), nullable=False, default="INR")
    status              = Column(String(20), nullable=False, default="created")
    created_at          = Column(DateTime(timezone=True), server_default=func.now())
    paid_at             = Column(DateTime(timezone=True), nullable=True)
    failure_reason      = Column(Text, nullable=True)


class TransferCertificate(Base):
    __tablename__ = "transfer_certificates"

    id          = Column(Integer, primary_key=True)
    tc_number   = Column(String(30), unique=True, nullable=False, index=True)
    student_id  = Column(Integer, ForeignKey("students.id"), nullable=False, index=True)
    reason      = Column(Text, nullable=True)
    conduct     = Column(String(100), nullable=True)
    issued_at   = Column(DateTime(timezone=True), server_default=func.now())


# ─────────────────────────────────────────────────────────────────────────────
# Attendance
# ─────────────────────────────────────────────────────────────────────────────

class Attendance(Base):
    __tablename__ = "attendance"
    __table_args__ = (
        UniqueConstraint("enrollment_id", "date", name="uq_attendance_enrollment_date"),
        # Enforce the present/absent-only contract at the DB level.
        CheckConstraint("status IN ('P', 'A')", name="ck_attendance_status_present_absent"),
    )

    id         = Column(Integer, primary_key=True)
    enrollment_id = Column(Integer, ForeignKey("enrollments.id", ondelete="CASCADE"), nullable=True, index=True)
    student_id = Column(Integer, ForeignKey("students.id"), nullable=True, index=True)  # legacy mirror
    class_id   = Column(Integer, ForeignKey("classes.id"), nullable=True, index=True)  # legacy mirror
    date       = Column(Date, nullable=False)
    status     = Column(
        Enum(AttendanceStatusEnum, native_enum=False, values_callable=lambda x: [e.value for e in x]),
        nullable=False,
    )


# ─────────────────────────────────────────────────────────────────────────────
# Audit Logs  (NEW)
# ─────────────────────────────────────────────────────────────────────────────

class AuditLog(Base):
    __tablename__ = "audit_logs"
    __table_args__ = (
        Index("ix_audit_logs_year_operation_created_at", "academic_year_id", "operation", "created_at"),
    )

    id               = Column(Integer, primary_key=True)
    operation        = Column(Enum(AuditOperationEnum), nullable=False)
    performed_by     = Column(Integer, ForeignKey("users.id"), nullable=True)
    academic_year_id = Column(Integer, nullable=True)
    class_id         = Column(Integer, nullable=True)
    affected_count   = Column(Integer, nullable=True)
    payload          = Column(Text, nullable=True)    # JSON snapshot of before/after state
    result           = Column(String(20), nullable=False, default="success")
    error_detail     = Column(Text, nullable=True)
    created_at       = Column(DateTime(timezone=True), server_default=func.now())


# ─────────────────────────────────────────────────────────────────────────────
# Users & Auth
# ─────────────────────────────────────────────────────────────────────────────

class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(
            "role IN ('admin', 'teacher', 'parent')",
            name="users_role_check",
        ),
    )

    id            = Column(Integer, primary_key=True)
    name          = Column(String(100), nullable=False)
    email         = Column(String(100), unique=True, nullable=False)
    password_hash = Column(String(255), nullable=False)
    role          = Column(String(20), default="admin")
    is_active     = Column(Boolean, default=True)
    branch_id     = Column(Integer, ForeignKey("branches.id"), nullable=True, index=True)
    two_factor_enabled = Column(Boolean, nullable=False, default=False)
    two_factor_channel = Column(String(20), nullable=True)
    two_factor_destination = Column(String(255), nullable=True)
    auth_version = Column(Integer, nullable=False, server_default="1", default=1)


class TeacherClassAssignment(Base):
    __tablename__ = "teacher_class_assignments"
    __table_args__ = (
        UniqueConstraint(
            "teacher_id", "class_id", "academic_year_id", "subject_id",
            name="uq_teacher_class_year_subject",
        ),
    )

    id               = Column(Integer, primary_key=True)
    teacher_id       = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    class_id         = Column(Integer, ForeignKey("classes.id", ondelete="CASCADE"), nullable=False)
    academic_year_id = Column(Integer, ForeignKey("academic_years.id"), nullable=False)
    subject_id       = Column(Integer, ForeignKey("subjects.id"), nullable=True)
    created_at       = Column(DateTime(timezone=True), server_default=func.now())


class TokenBlocklist(Base):
    __tablename__ = "token_blocklist"

    id         = Column(Integer, primary_key=True)
    jti        = Column(String(36), unique=True, nullable=False, index=True)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class PasswordResetToken(Base):
    __tablename__ = "password_reset_tokens"

    id         = Column(Integer, primary_key=True)
    user_id    = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    token_hash = Column(String(128), unique=True, nullable=False, index=True)
    expires_at = Column(DateTime(timezone=True), nullable=False, index=True)
    used_at    = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    ip_address = Column(String(45), nullable=True)

    user = relationship("User")


class AuthRefreshSession(Base):
    __tablename__ = "auth_refresh_sessions"

    id            = Column(Integer, primary_key=True)
    user_id       = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    token_hash    = Column(String(128), unique=True, nullable=False, index=True)
    family_id     = Column(String(36), nullable=False, index=True)
    replaced_by_session_id = Column(Integer, ForeignKey("auth_refresh_sessions.id"), nullable=True)
    user_agent    = Column(String(255), nullable=True)
    ip_address    = Column(String(64), nullable=True)
    expires_at    = Column(DateTime(timezone=True), nullable=False, index=True)
    revoked_at    = Column(DateTime(timezone=True), nullable=True)
    created_at    = Column(DateTime(timezone=True), server_default=func.now())
    last_used_at  = Column(DateTime(timezone=True), nullable=True)


class PortalActivationInvite(Base):
    __tablename__ = "portal_activation_invites"

    id            = Column(Integer, primary_key=True)
    invite_id     = Column(String(36), unique=True, nullable=False, index=True)
    token_hash    = Column(String(128), unique=True, nullable=False, index=True)
    student_id    = Column(Integer, ForeignKey("students.id", ondelete="CASCADE"), nullable=False, index=True)
    account_type  = Column(String(20), nullable=False)
    destination   = Column(String(255), nullable=False)
    status        = Column(Enum(ActivationInviteStatusEnum), nullable=False, default=ActivationInviteStatusEnum.pending, index=True)
    created_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    expires_at    = Column(DateTime(timezone=True), nullable=False, index=True)
    used_at       = Column(DateTime(timezone=True), nullable=True)
    revoked_at    = Column(DateTime(timezone=True), nullable=True)
    created_at    = Column(DateTime(timezone=True), server_default=func.now())

    student = relationship("Student")


class StudentActivationRequest(Base):
    __tablename__ = "student_activation_requests"

    id                    = Column(Integer, primary_key=True)
    activation_id         = Column(String(36), unique=True, nullable=False, index=True)
    student_id            = Column(Integer, ForeignKey("students.id", ondelete="CASCADE"), nullable=False, index=True)
    account_type          = Column(String(20), nullable=False)  # student / parent
    destination           = Column(String(255), nullable=False)
    destination_fingerprint = Column(String(64), nullable=False, index=True)
    status                = Column(String(20), nullable=False, default="pending")
    verified_at           = Column(DateTime(timezone=True), nullable=True)
    completed_at          = Column(DateTime(timezone=True), nullable=True)
    expires_at            = Column(DateTime(timezone=True), nullable=False, index=True)
    resend_count          = Column(Integer, nullable=False, default=0)
    locked_until          = Column(DateTime(timezone=True), nullable=True)
    request_ip            = Column(String(64), nullable=True)
    user_agent            = Column(String(255), nullable=True)
    created_at            = Column(DateTime(timezone=True), server_default=func.now())
    updated_at            = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    student = relationship("Student")


class OTPVerification(Base):
    __tablename__ = "otp_verifications"

    id                    = Column(Integer, primary_key=True)
    activation_request_id = Column(Integer, ForeignKey("student_activation_requests.id", ondelete="CASCADE"), nullable=False, index=True)
    provider              = Column(String(20), nullable=False, default="email")
    destination_fingerprint = Column(String(64), nullable=False, index=True)
    otp_hash              = Column(String(128), nullable=False)
    expires_at            = Column(DateTime(timezone=True), nullable=False, index=True)
    verified_at           = Column(DateTime(timezone=True), nullable=True)
    attempt_count         = Column(Integer, nullable=False, default=0)
    max_attempts          = Column(Integer, nullable=False, default=5)
    resend_available_at   = Column(DateTime(timezone=True), nullable=False)
    created_at            = Column(DateTime(timezone=True), server_default=func.now())

    activation_request = relationship("StudentActivationRequest")


class AdminLoginOTPChallenge(Base):
    __tablename__ = "admin_login_otp_challenges"

    id            = Column(Integer, primary_key=True)
    challenge_id  = Column(String(36), unique=True, nullable=False, index=True)
    user_id       = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    channel       = Column(String(20), nullable=False, default="whatsapp")
    destination   = Column(String(255), nullable=False)
    otp_hash      = Column(String(128), nullable=False)
    expires_at    = Column(DateTime(timezone=True), nullable=False, index=True)
    verified_at   = Column(DateTime(timezone=True), nullable=True)
    attempt_count = Column(Integer, nullable=False, default=0)
    max_attempts  = Column(Integer, nullable=False, default=5)
    created_at    = Column(DateTime(timezone=True), server_default=func.now())


class NotificationOutbox(Base):
    __tablename__ = "notification_outbox"

    id              = Column(Integer, primary_key=True)
    provider        = Column(String(20), nullable=False)
    destination     = Column(String(255), nullable=False)
    subject         = Column(String(255), nullable=True)
    body            = Column(Text, nullable=False)
    payload         = Column(JSON, nullable=True)
    status          = Column(String(20), nullable=False, default="pending", index=True)
    attempts        = Column(Integer, nullable=False, default=0)
    max_attempts    = Column(Integer, nullable=False, default=3)
    next_attempt_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), index=True)
    last_error      = Column(Text, nullable=True)
    sent_at         = Column(DateTime(timezone=True), nullable=True)
    created_at      = Column(DateTime(timezone=True), server_default=func.now())
    updated_at      = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class NotificationLog(Base):
    __tablename__ = "notification_log"

    id                = Column(Integer, primary_key=True)
    student_id        = Column(Integer, ForeignKey("students.id"), nullable=True)
    sender_user_id    = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    sender_name       = Column(String(100), nullable=True)
    notification_type = Column(String(40), nullable=False, index=True)
    channel           = Column(String(20), nullable=False, index=True)
    recipient_phone   = Column(String(20), nullable=False)
    recipients        = Column(JSON, nullable=True)
    template_name     = Column(String(100), nullable=True)
    message_preview   = Column(Text, nullable=True)
    sent_count        = Column(Integer, nullable=True)
    failed_count      = Column(Integer, nullable=True)
    status            = Column(String(20), nullable=False, default="queued", index=True)
    error_message     = Column(Text, nullable=True)
    idempotency_key   = Column(String(160), unique=True, nullable=True, index=True)
    outbox_id         = Column(Integer, ForeignKey("notification_outbox.id"), nullable=True)
    sent_at           = Column(DateTime(timezone=True), nullable=True)
    created_at        = Column(DateTime(timezone=True), server_default=func.now())


class DataAuditLog(Base):
    __tablename__ = "data_audit_logs"

    id         = Column(Integer, primary_key=True)
    user_id    = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    action     = Column(Enum(DataAuditActionEnum), nullable=False, index=True)
    table_name = Column(String(120), nullable=False, index=True)
    record_id  = Column(String(64), nullable=False, index=True)
    old_value  = Column(JSON, nullable=True)
    new_value  = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)


class OperationJob(Base):
    __tablename__ = "operation_jobs"

    id           = Column(Integer, primary_key=True)
    job_type     = Column(String(80), nullable=False, index=True)
    status       = Column(Enum(OperationJobStatusEnum), nullable=False, default=OperationJobStatusEnum.pending, index=True)
    actor_user_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    payload      = Column(JSON, nullable=True)
    progress     = Column(Integer, nullable=False, default=0)
    result       = Column(JSON, nullable=True)
    error        = Column(Text, nullable=True)
    created_at   = Column(DateTime(timezone=True), server_default=func.now(), index=True)
    updated_at   = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    completed_at = Column(DateTime(timezone=True), nullable=True)


class ProfileCorrectionRequest(Base):
    __tablename__ = "profile_correction_requests"

    id              = Column(Integer, primary_key=True)
    student_id      = Column(Integer, ForeignKey("students.id"), nullable=False, index=True)
    requested_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    field_name      = Column(String(80), nullable=False)
    current_value   = Column(Text, nullable=True)
    requested_value = Column(Text, nullable=False)
    reason          = Column(Text, nullable=True)
    status          = Column(Enum(CorrectionRequestStatusEnum), nullable=False, default=CorrectionRequestStatusEnum.pending, index=True)
    admin_note      = Column(Text, nullable=True)
    resolved_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    resolved_at     = Column(DateTime(timezone=True), nullable=True)
    created_at      = Column(DateTime(timezone=True), server_default=func.now(), index=True)


# ─────────────────────────────────────────────────────────────────────────────
# Relationships (post-class to avoid forward-ref issues)
# ─────────────────────────────────────────────────────────────────────────────

FeeStructure.fee_head = relationship("FeeHead", foreign_keys=[FeeStructure.fee_head_id])
Attendance.enrollment = relationship("Enrollment", foreign_keys=[Attendance.enrollment_id])
Mark.enrollment = relationship("Enrollment", foreign_keys=[Mark.enrollment_id])
StudentFee.student = relationship("Student", foreign_keys=[StudentFee.student_id])
StudentFee.enrollment = relationship("Enrollment", foreign_keys=[StudentFee.enrollment_id])
StudentFee.fee_structure = relationship("FeeStructure", foreign_keys=[StudentFee.fee_structure_id])
StudentFee.payments = relationship("FeePayment", foreign_keys=[FeePayment.student_fee_id])
StudentFee.source_invoice = relationship("StudentFee", foreign_keys=[StudentFee.source_invoice_id], remote_side=[StudentFee.id])
OnlinePaymentOrder.student_fee = relationship("StudentFee", foreign_keys=[OnlinePaymentOrder.student_fee_id])
OnlinePaymentOrder.student = relationship("Student", foreign_keys=[OnlinePaymentOrder.student_id])
OnlinePaymentOrder.payments = relationship("FeePayment", foreign_keys=[FeePayment.online_order_id])