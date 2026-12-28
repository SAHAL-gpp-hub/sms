"""
fee_service.py

FIXES APPLIED:
  BUG-B (primary fix): StudentFee.academic_year_id was missing from the ORM
  model (base_models.py). The column exists in the DB (added by migration
  384df2f48f9d) but the model didn't declare it. Every call to
  assign_fees_to_class() that wrote or filtered by this column raised:
    AttributeError: type object 'StudentFee' has no attribute 'academic_year_id'
  This made the entire /fees/assign endpoint crash with a 500 for every request.
  Fix: academic_year_id is now declared in StudentFee in base_models.py.
  The service code below that references it now works correctly.

  Additional fixes in this file:
  - generate_receipt_number: uses a PostgreSQL sequence when available.
  - get_defaulters: single aggregating GROUP BY query (was N+1 loop).
  - get_student_ledger: filters StudentFee by its own academic_year_id
    column so fee history isn't lost after student promotion.
  - create_fee_structure: refreshes net_amount on existing StudentFee rows
    when the fee amount is updated.
"""

from datetime import date
from decimal import Decimal
import logging
import threading
from typing import Optional

from sqlalchemy import case, func, text, extract, or_, select
from sqlalchemy.orm import Session, joinedload  

from app.core.constants import RECEIPT_NUMBER_LOCK_KEY
from app.models.base_models import (
    Class, DataAuditActionEnum, Enrollment, EnrollmentStatusEnum, FeeHead,
    FeePayment, FeeStructure, Student, StudentFee, StudentStatusEnum,
)
from app.schemas.fee import (
    FeeHeadCreate, FeeStructureCreate, PaymentCreate,
    StudentLedger, StudentLedgerItem,
)
from app.services.academic_year_service import ensure_academic_year_open
from app.services.audit_service import log_data_change, model_snapshot
from app.services.student_service import ensure_enrollments_for_legacy_students

logger = logging.getLogger("sms.fees")

ACTIVE_ENROLLMENT_STATUSES = (
    EnrollmentStatusEnum.active,
    EnrollmentStatusEnum.retained,
    EnrollmentStatusEnum.provisional,
)

# Canonical academic ordering for the defaulter report (Nursery → Std 10).
# Lower index = earlier grade. Unknown names sort last.
_ACADEMIC_ORDER = ["nursery", "lkg", "balvatika"] + [str(i) for i in range(1, 11)]


def _class_sort_key(class_name: str):
    """Sort key that follows the school's grade ladder instead of alphabetical.

    'Nursery' < 'LKG' < 'Balvatika' < '1' < '2' < ... < '10', and any value not on
    the ladder (divisions like '7-A'/'7-B' are normalized to '7') sorts after
    all known grades but still in a stable, readable order.
    """
    if not class_name:
        return (999, "")
    clean = str(class_name).strip().lower().removeprefix("class ").strip()
    # Normalise '7-a' / '7-b' → '7' so sections of the same grade stay together.
    base = clean.split("-", 1)[0].strip()
    try:
        return (_ACADEMIC_ORDER.index(base), clean)
    except ValueError:
        return (999, clean)


PRELOADED_FEE_HEADS = [
    {"name": "Tuition Fee",       "frequency": "Monthly"},
    {"name": "Admission Fee",     "frequency": "One-Time"},
    {"name": "Exam Fee",          "frequency": "Termly"},
    {"name": "Prospectus Fee",    "frequency": "One-Time"},
    {"name": "Sports Fee",        "frequency": "Annual"},
    {"name": "Computer Lab Fee",  "frequency": "Annual"},
    {"name": "Library Fee",       "frequency": "Annual"},
    {"name": "Late Payment Fine", "frequency": "One-Time"},
    {"name": "Development Fee",   "frequency": "Annual"},
    {"name": "School Bus Fee",    "frequency": "Monthly"},
]


# ──────────────────────────────────────────────────────────────
# Fee Heads
# ──────────────────────────────────────────────────────────────

def seed_fee_heads(db: Session):
    for fh in PRELOADED_FEE_HEADS:
        if not db.query(FeeHead).filter_by(name=fh["name"]).first():
            db.add(FeeHead(name=fh["name"], frequency=fh["frequency"], is_active=True))
    db.commit()


def get_fee_heads(db: Session):
    return db.query(FeeHead).filter_by(is_active=True).all()


def create_fee_head(db: Session, data: FeeHeadCreate):
    fh = FeeHead(**data.model_dump(), is_active=True)
    db.add(fh)
    db.commit()
    db.refresh(fh)
    return fh


# ──────────────────────────────────────────────────────────────
# Fee Structure
# ──────────────────────────────────────────────────────────────

def create_fee_structure(db: Session, data: FeeStructureCreate, *, commit: bool = True):
    ensure_academic_year_open(db, data.academic_year_id)
    if Decimal(str(data.amount)) <= 0:
        raise ValueError("Fee amount must be greater than 0")

    existing = db.query(FeeStructure).filter_by(
        class_id=data.class_id,
        fee_head_id=data.fee_head_id,
        academic_year_id=data.academic_year_id,
    ).first()

    if existing:
        old_amount = existing.amount
        existing.amount = data.amount
        if data.due_date is not None:
            existing.due_date = data.due_date

        # Refresh net_amount ONLY on regular invoices and preserve student concessions;
        # never overwrite carried-forward arrear balances.
        if old_amount != data.amount:
            adjusted_net = case(
                (data.amount - func.coalesce(StudentFee.concession, Decimal("0.00")) > Decimal("0.00"),
                 data.amount - func.coalesce(StudentFee.concession, Decimal("0.00"))),
                else_=Decimal("0.00"),
            )
            db.query(StudentFee).filter(
                StudentFee.fee_structure_id == existing.id,
                StudentFee.academic_year_id == data.academic_year_id,
                StudentFee.invoice_type == "regular",
            ).update({"net_amount": adjusted_net}, synchronize_session=False)

        if commit:
            db.commit()
            db.refresh(existing)
        else:
            db.flush()
        return existing

    fs = FeeStructure(**data.model_dump())
    db.add(fs)
    if commit:
        db.commit()
        db.refresh(fs)
    else:
        db.flush()
    return fs


def get_same_standard_class_ids(db: Session, class_id: int, academic_year_id: int) -> list[int]:
    cls = db.query(Class).filter_by(id=class_id).first()
    if not cls:
        return [class_id]
    class_ids = [
        cid for (cid,) in (
            db.query(Class.id)
            .filter(
                Class.name == cls.name,
                Class.academic_year_id == academic_year_id,
            )
            .order_by(Class.id)
            .all()
        )
    ]
    return class_ids or [class_id]


def create_fee_structure_for_standard(db: Session, data: FeeStructureCreate) -> list[FeeStructure]:
    return [
        create_fee_structure(db, data.model_copy(update={"class_id": class_id}))
        for class_id in get_same_standard_class_ids(db, data.class_id, data.academic_year_id)
    ]


def get_fee_structures(
    db: Session,
    class_id: Optional[int] = None,
    academic_year_id: Optional[int] = None,
):
    q = db.query(FeeStructure).options(joinedload(FeeStructure.fee_head))
    if class_id is not None:
        q = q.filter(FeeStructure.class_id == class_id)
    if academic_year_id is not None:
        q = q.filter(FeeStructure.academic_year_id == academic_year_id)
    return q.all()


def get_fee_structure(db: Session, fs_id: int):
    return (
        db.query(FeeStructure)
        .options(joinedload(FeeStructure.fee_head))
        .filter(FeeStructure.id == fs_id)
        .first()
    )


def delete_fee_structure(db: Session, fs_id: int):
    fs = db.query(FeeStructure).filter_by(id=fs_id).first()
    if fs:
        ensure_academic_year_open(db, fs.academic_year_id)
        class_ids = get_same_standard_class_ids(db, fs.class_id, fs.academic_year_id)
        matches = db.query(FeeStructure).filter(
            FeeStructure.class_id.in_(class_ids),
            FeeStructure.academic_year_id == fs.academic_year_id,
            FeeStructure.fee_head_id == fs.fee_head_id,
        ).all()
        match_ids = [m.id for m in matches]
        if match_ids:
            linked_invoices = db.query(func.count(StudentFee.id)).filter(
                StudentFee.fee_structure_id.in_(match_ids)
            ).scalar() or 0
            if linked_invoices > 0:
                raise ValueError(
                    f"Cannot delete fee structure: {linked_invoices} student fee invoice(s) reference this fee head."
                )
        for match in matches:
            db.delete(match)
        db.commit()
    return fs


# ──────────────────────────────────────────────────────────────
# Assign fees to a class
# ──────────────────────────────────────────────────────────────

def assign_fees_to_class(
    db: Session,
    class_id: int,
    academic_year_id: Optional[int] = None,
    *,
    commit: bool = True,
) -> int:
    """
    Assigns all FeeStructure rows for a class+year to every active student
    in that class+year. Idempotent — won't create duplicate StudentFee rows.

    Returns the count of newly created StudentFee records.
    """
    if academic_year_id is None:
        student_year = (
            db.query(Enrollment.academic_year_id)
            .filter(Enrollment.class_id == class_id, Enrollment.status.in_(ACTIVE_ENROLLMENT_STATUSES))
            .first()
        )
        structure_year = (
            db.query(FeeStructure.academic_year_id)
            .filter(FeeStructure.class_id == class_id)
            .first()
        )
        academic_year_id = (
            (student_year[0] if student_year else None)
            or (structure_year[0] if structure_year else None)
        )
        if academic_year_id is None:
            raise ValueError("Cannot determine academic year for fee assignment. Specify academic_year_id.")

    ensure_academic_year_open(db, academic_year_id)

    structures = (
        db.query(FeeStructure)
        .filter_by(class_id=class_id, academic_year_id=academic_year_id)
        .all()
    )
    enrollments = (
        db.query(Enrollment)
        .filter_by(class_id=class_id, academic_year_id=academic_year_id)
        .filter(Enrollment.status.in_(ACTIVE_ENROLLMENT_STATUSES))
        .all()
    )

    existing_pairs = {
        (enrollment_id, fee_structure_id)
        for enrollment_id, fee_structure_id in (
            db.query(StudentFee.enrollment_id, StudentFee.fee_structure_id)
            .filter(StudentFee.academic_year_id == academic_year_id)
            .filter(StudentFee.invoice_type == "regular")
            .filter(StudentFee.enrollment_id.in_([enrollment.id for enrollment in enrollments]))
            .filter(StudentFee.fee_structure_id.in_([fs.id for fs in structures]))
            .all()
        )
    } if enrollments and structures else set()

    assigned = 0
    for enrollment in enrollments:
        for fs in structures:
            pair = (enrollment.id, fs.id)
            if pair not in existing_pairs:
                db.add(StudentFee(
                    enrollment_id=enrollment.id,
                    student_id=enrollment.student_id,
                    fee_structure_id=fs.id,
                    concession=Decimal("0.00"),
                    net_amount=Decimal(str(fs.amount)),
                    academic_year_id=academic_year_id,
                ))
                existing_pairs.add(pair)
                assigned += 1

    if commit:
        db.commit()
    else:
        db.flush()
    return assigned


# ──────────────────────────────────────────────────────────────
# Student Ledger
# ──────────────────────────────────────────────────────────────

def _carried_forward_source_ids_subquery():
    """Return StudentFee IDs whose unpaid remainder was carried forward into an active arrear."""
    return select(StudentFee.source_invoice_id).where(
        StudentFee.source_invoice_id.isnot(None),
        StudentFee.invoice_type == "arrear",
    )


def _months_amount(annual_total: Decimal, months: int) -> Decimal:
    """Multiply by months before dividing by 12 to avoid per-month quantization drift."""
    return (annual_total * Decimal(str(months)) / Decimal("12")).quantize(Decimal("0.01"))


def get_student_ledger(db: Session, student_id: int) -> Optional[StudentLedger]:
    student = db.query(Student).filter_by(id=student_id).first()
    if not student:
        return None

    # Show the active cross-year ledger without double-counting source invoices
    # whose unpaid balance has already been carried forward as an arrear.
    student_fees = (
        db.query(StudentFee)
        .options(
            joinedload(StudentFee.fee_structure).joinedload(FeeStructure.fee_head),
            joinedload(StudentFee.payments),
        )
        .outerjoin(Enrollment, Enrollment.id == StudentFee.enrollment_id)
        .filter(
            or_(StudentFee.student_id == student_id, Enrollment.student_id == student_id),
            ~StudentFee.id.in_(_carried_forward_source_ids_subquery()),
        )
        .order_by(StudentFee.id)
        .all()
    )

    items: list[StudentLedgerItem] = []
    total_due  = Decimal("0.00")
    total_paid = Decimal("0.00")

    for sf in student_fees:
        paid = sum(
            (Decimal(str(p.amount_paid)) for p in sf.payments),
            Decimal("0.00"),
        )
        net = Decimal(str(sf.net_amount))
        total_due  += net
        total_paid += paid

        items.append(StudentLedgerItem(
            fee_head_name=sf.fee_structure.fee_head.name,
            frequency=sf.fee_structure.fee_head.frequency,
            net_amount=net,
            paid_amount=paid,
            balance=net - paid,
            student_fee_id=sf.id,
            enrollment_id=sf.enrollment_id,
            academic_year_id=sf.academic_year_id,
            invoice_type=sf.invoice_type or "regular",
            months_paid=int(sf.months_paid or 0),
        ))

    return StudentLedger(
        student_id=student_id,
        student_name=student.name_en,
        total_due=total_due,
        total_paid=total_paid,
        total_balance=total_due - total_paid,
        items=items,
    )


# ──────────────────────────────────────────────────────────────
# Payments
# ──────────────────────────────────────────────────────────────

class PaymentConflictError(ValueError):
    """Raised when concurrent or duplicate payments leave insufficient unpaid balance."""


_payment_locks_guard = threading.Lock()
_payment_locks: dict[int, threading.Lock] = {}
_receipt_gen_lock = threading.Lock()


def _get_student_payment_lock(student_id: int) -> threading.Lock:
    with _payment_locks_guard:
        lock = _payment_locks.get(student_id)
        if lock is None:
            lock = threading.Lock()
            _payment_locks[student_id] = lock
        return lock


def generate_receipt_number(db: Session) -> str:
    """
    Generate a unique receipt number safely across concurrent workers.
    Uses PostgreSQL sequences / advisory locks in Postgres and an in-process
    lock around MAX(id) + 1 on SQLite to avoid subtransaction churn.
    """
    year = date.today().year
    dialect_name = db.bind.dialect.name if db.bind is not None else ""
    with _receipt_gen_lock:
        if dialect_name == "postgresql":
            try:
                with db.begin_nested():
                    num = db.execute(text("SELECT nextval('receipt_number_seq')")).scalar()
            except Exception:
                logger.warning("receipt_number_seq not available, falling back to advisory lock + MAX(id)")
                try:
                    db.execute(text(f"SELECT pg_advisory_xact_lock({RECEIPT_NUMBER_LOCK_KEY})"))
                except Exception:
                    pass
                num = (db.query(func.max(FeePayment.id)).scalar() or 0) + 1
        else:
            num = (db.query(func.max(FeePayment.id)).scalar() or 0) + 1
        receipt = f"RCPT-{year}-{int(num):05d}"
    logger.info("Generated receipt number: %s", receipt)
    return receipt


def allocate_payment(
    db: Session,
    student_id: int,
    amount: Decimal,
    payment_date: date,
    mode: str,
    collected_by: str | None = None,
    notes: str | None = None,
    online_order_id: int | None = None,
    actor_user_id: int | None = None,
    academic_year_id: int | None = None,
    student_fee_id: int | None = None,
    months_to_cover: int | None = None,
) -> list[FeePayment]:
    with _get_student_payment_lock(student_id):
        return _allocate_payment_locked(
            db=db,
            student_id=student_id,
            amount=amount,
            payment_date=payment_date,
            mode=mode,
            collected_by=collected_by,
            notes=notes,
            online_order_id=online_order_id,
            actor_user_id=actor_user_id,
            academic_year_id=academic_year_id,
            student_fee_id=student_fee_id,
            months_to_cover=months_to_cover,
        )


def _allocate_payment_locked(
    db: Session,
    student_id: int,
    amount: Decimal,
    payment_date: date,
    mode: str,
    collected_by: str | None = None,
    notes: str | None = None,
    online_order_id: int | None = None,
    actor_user_id: int | None = None,
    academic_year_id: int | None = None,
    student_fee_id: int | None = None,
    months_to_cover: int | None = None,
) -> list[FeePayment]:
    """
    Allocate a payment across StudentFee rows for a month-based payment plan.

    MONTH-BASED PAYMENT MODEL
    ─────────────────────────
    The school year is 12 months.  A payment covers a contiguous number of
    months (3, 6, 9, or 12).  There is no plan locking — every payment is
    flexible.

    months_to_cover, when provided:
      - must be one of 3, 6, 9, or 12
      - amount must equal per_month_rate * months_to_cover (±₹0.02) UNLESS the
        payment clears all outstanding dues, in which case amount must equal
        the exact remaining balance
      - increments months_paid by months_to_cover on every fee row that
        receives payment (capped at 12)

    When months_to_cover is None (legacy / direct-amount flows), the amount is
    distributed greedily across fee heads and months_paid is left untouched.

    Payment is always distributed proportionally across fee heads when
    months_to_cover is set, so every fee head advances at the same rate.
    """
    if amount <= 0:
        raise ValueError("Payment amount must be greater than 0")

    if months_to_cover is not None and months_to_cover not in (3, 6, 9, 12):
        raise ValueError(
            f"months_to_cover must be 3, 6, 9, or 12 (got {months_to_cover})"
        )

    query = db.query(StudentFee).outerjoin(Enrollment, Enrollment.id == StudentFee.enrollment_id).filter(
        or_(StudentFee.student_id == student_id, Enrollment.student_id == student_id)
    )
    if academic_year_id:
        query = query.filter(StudentFee.academic_year_id == academic_year_id)
    elif not student_fee_id:
        query = query.filter(~StudentFee.id.in_(_carried_forward_source_ids_subquery()))
    if student_fee_id:
        query = query.filter(StudentFee.id == student_fee_id)

    ordered_query = query.order_by(StudentFee.id)
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        ordered_query = ordered_query.with_for_update(of=StudentFee)
    student_fees = ordered_query.all()

    payable_items = []
    total_outstanding = Decimal("0.00")
    total_paid_existing = Decimal("0.00")
    for sf in student_fees:
        paid_so_far = Decimal(str(
            db.query(func.coalesce(func.sum(FeePayment.amount_paid), 0))
            .filter(FeePayment.student_fee_id == sf.id)
            .scalar()
        ))
        total_paid_existing += paid_so_far
        outstanding = Decimal(str(sf.net_amount)) - paid_so_far
        if outstanding > 0:
            payable_items.append((sf, outstanding, paid_so_far))
            total_outstanding += outstanding

    if student_fees and total_outstanding <= Decimal("0.00"):
        raise PaymentConflictError("All matching fee items have already been paid in full.")

    # ── Validate months_to_cover amount ────────────────────────────────────
    # The "clears all" path is allowed when amount == total_outstanding
    # (rounding safe).  Any smaller amount must match per_month_rate * months.
    # Per-month rate uses the SAME basis as get_payment_options: only regular
    # (non-arrear) fee rows.  Arrears are paid separately and must not inflate
    # the monthly rate used to validate a month-grouping payment.
    if months_to_cover is not None and payable_items:
        regular_original = sum(
            Decimal(str(sf.net_amount))
            for sf, _, _ in payable_items
            if (sf.invoice_type or "regular") != "arrear"
        )
        per_month_rate = (regular_original / Decimal("12")).quantize(Decimal("0.01"))
        if amount < total_outstanding:
            expected = _months_amount(regular_original, months_to_cover)
            if abs(amount - expected) > Decimal("0.02"):
                raise ValueError(
                    f"Amount ₹{amount} doesn't match {months_to_cover} months "
                    f"× ₹{per_month_rate} = ₹{expected}"
                )

    if amount > total_outstanding:
        msg = f"Payment amount ₹{amount} exceeds total outstanding balance ₹{total_outstanding}"
        if total_paid_existing > Decimal("0.00"):
            raise PaymentConflictError(msg)
        raise ValueError(msg)

    remaining = amount
    payments = []

    # ONE receipt number per payment session — shared across all fee-head rows.
    shared_receipt = generate_receipt_number(db)

    # ── Proportional allocation ───────────────────────────────────────────
    # When months_to_cover is set, distribute the payment proportionally across
    # REGULAR (non-arrear) fee heads only, so every fee head advances at the
    # same rate.  Arrears are never touched by a month-based payment.
    # Example: regular total 750, 6-month payment = 375
    #   Tuition 500 -> 500/750 * 375 = 250
    #   Exam    150 -> 150/750 * 375 = 75
    #   Activity100 -> 100/750 * 375 = 50
    # Otherwise greedy fill is used (covers direct/legacy flows that may also
    # pay arrears).
    proportional_amounts: dict[int, Decimal] = {}
    if months_to_cover is not None:
        # Month-based payments only ever apply to regular fee rows.
        month_items = [
            (sf, outstanding)
            for sf, outstanding, _ in payable_items
            if (sf.invoice_type or "regular") != "arrear"
        ]
        total_original = sum(Decimal(str(sf.net_amount)) for sf, _ in month_items) or Decimal("0.00")
        allocated_so_far = Decimal("0.00")
        for i, (sf, outstanding) in enumerate(month_items):
            if i == len(month_items) - 1:
                proportional_amounts[sf.id] = min(
                    (amount - allocated_so_far).quantize(Decimal("0.01")),
                    outstanding,
                )
            elif total_original > 0:
                share = (Decimal(str(sf.net_amount)) / total_original * amount).quantize(Decimal("0.01"))
                share = min(share, outstanding)
                proportional_amounts[sf.id] = share
                allocated_so_far += share

    for sf, outstanding, _paid_so_far in payable_items:
        if remaining <= 0:
            break

        if proportional_amounts:
            applied = min(proportional_amounts.get(sf.id, Decimal("0.00")), outstanding, remaining)
        else:
            applied = min(outstanding, remaining)

        if applied > 0:
            payment = FeePayment(
                student_fee_id=sf.id,
                amount_paid=applied,
                payment_date=payment_date,
                mode=mode,
                receipt_number=shared_receipt,
                collected_by=collected_by,
                notes=notes,
                online_order_id=online_order_id,
                months_covered=months_to_cover,
            )
            db.add(payment)
            db.flush()
            payments.append(payment)
            remaining = (remaining - applied).quantize(Decimal("0.01"))

            # Advance months_paid on every regular fee row that received payment.
            if months_to_cover is not None and (sf.invoice_type or "regular") != "arrear":
                sf.months_paid = min(12, int(sf.months_paid or 0) + months_to_cover)

    db.commit()

    for payment in payments:
        db.refresh(payment)
        try:
            log_data_change(
                db,
                user_id=actor_user_id,
                action=DataAuditActionEnum.create,
                table_name="fee_payments",
                record_id=payment.id,
                old_value=None,
                new_value=model_snapshot(payment),
            )
            db.commit()
        except Exception as exc:
            db.rollback()
            logger.warning("Audit log failed for payment %s: %s", payment.id, exc)

    # Send ONE notification per payment session (all fee-head rows share the
    # same receipt_number so the PDF is already a consolidated receipt).
    if payments:
        try:
            from app.services.notification_service import enqueue_payment_confirmation
            enqueue_payment_confirmation(db, payments[0].id, total_amount=amount)
            db.commit()
        except Exception as exc:
            db.rollback()
            logger.warning("Could not queue payment confirmation: %s", exc)

    return payments


def record_payment(db: Session, data: PaymentCreate, actor_user_id: int | None = None) -> dict:
    logger.info(
        "record_payment start: student_id=%s amount=%s mode=%s months_to_cover=%s",
        data.student_id, data.amount_paid, data.mode, data.months_to_cover,
    )
    with _get_student_payment_lock(data.student_id):
        if not (db.new or db.dirty or db.deleted):
            db.rollback()
            db.expire_all()

        student_q = db.query(Student).filter_by(id=data.student_id)
        if db.bind is not None and db.bind.dialect.name == "postgresql":
            student_q = student_q.with_for_update()
        student = student_q.first()
        if not student:
            raise LookupError("Student not found")

        payments = _allocate_payment_locked(
            db=db,
            student_id=data.student_id,
            amount=Decimal(str(data.amount_paid)),
            payment_date=data.payment_date,
            mode=data.mode,
            collected_by=data.collected_by,
            notes=data.notes,
            actor_user_id=actor_user_id,
            academic_year_id=data.academic_year_id,
            months_to_cover=data.months_to_cover,
        )

        if not payments:
            raise ValueError("No outstanding fees found or payment could not be allocated")

        enrollment = (
            db.query(Enrollment)
            .filter_by(student_id=data.student_id)
            .order_by(Enrollment.id.desc())
            .first()
        )
        cls = db.query(Class).filter_by(id=enrollment.class_id).first() if enrollment else None

        total_balance_after = Decimal("0.00")
        all_fees = (
            db.query(StudentFee)
            .outerjoin(Enrollment, Enrollment.id == StudentFee.enrollment_id)
            .filter(
                or_(StudentFee.student_id == data.student_id, Enrollment.student_id == data.student_id),
                ~StudentFee.id.in_(_carried_forward_source_ids_subquery()),
            )
            .all()
        )
        for sf in all_fees:
            paid = Decimal(str(
                db.query(func.coalesce(func.sum(FeePayment.amount_paid), 0))
                .filter(FeePayment.student_fee_id == sf.id)
                .scalar()
            ))
            total_balance_after += (Decimal(str(sf.net_amount)) - paid)

        allocations = []
        for p in payments:
            sf = db.query(StudentFee).filter_by(id=p.student_fee_id).first()
            fh_name = sf.fee_structure.fee_head.name if sf.fee_structure and sf.fee_structure.fee_head else "Unknown"

            paid_for_sf = Decimal(str(
                db.query(func.coalesce(func.sum(FeePayment.amount_paid), 0))
                .filter(FeePayment.student_fee_id == sf.id)
                .scalar()
            ))
            bal_sf = Decimal(str(sf.net_amount)) - paid_for_sf

            allocations.append({
                "fee_head_name": fh_name,
                "amount_applied": Decimal(str(p.amount_paid)),
                "balance_after": bal_sf,
            })

        logger.info(
            "record_payment success: student_id=%s receipt=%s payment_ids=%s total=%s balance_after=%s",
            data.student_id,
            payments[0].receipt_number,
            [p.id for p in payments],
            data.amount_paid,
            total_balance_after,
        )
        return {
            "id": payments[0].id,
            "payment_ids": [p.id for p in payments],
            "receipt_numbers": list(dict.fromkeys(p.receipt_number for p in payments)),
            "total_amount": data.amount_paid,
            "payment_date": data.payment_date,
            "mode": data.mode,
            "collected_by": data.collected_by,
            "student_name": student.name_en,
            "student_gr_no": student.gr_number,
            "class_name": f"Class {cls.name} — {cls.division}" if cls else None,
            "allocations": allocations,
            "total_balance_after": total_balance_after,
        }


def get_payments_by_student(db: Session, student_id: int):
    sf_ids = [
        sf.id
        for sf in db.query(StudentFee)
        .outerjoin(Enrollment, Enrollment.id == StudentFee.enrollment_id)
        .filter(or_(StudentFee.student_id == student_id, Enrollment.student_id == student_id))
        .all()
    ]
    if not sf_ids:
        return []
    return (
        db.query(FeePayment)
        .filter(FeePayment.student_fee_id.in_(sf_ids))
        .order_by(FeePayment.payment_date.desc(), FeePayment.id.desc())
        .all()
    )


# ──────────────────────────────────────────────────────────────
# Defaulters — single aggregating query (not N+1)
# ──────────────────────────────────────────────────────────────

def get_defaulters(
    db: Session,
    class_id: Optional[int] = None,
    academic_year_id: Optional[int] = None,
    link_legacy: bool = True,
):
    """
    Returns students with outstanding fee balance, using a single SQL query
    with GROUP BY instead of a Python loop with one query per student.

    link_legacy: when True (default), self-heal any StudentFee rows that lack
        an enrollment_id by linking them to their Enrollment. This is a WRITE
        and must not run on every read path — pass link_legacy=False from the
        defaulter PDF report, and keep True only for the interactive admin
        defaulters list. Once the data is fully migrated (no legacy unlinked
        rows), this flag and the linking block can be removed entirely.
    """
    if link_legacy:
        ensure_enrollments_for_legacy_students(db)
        unlinked_fees = db.query(StudentFee).filter(StudentFee.enrollment_id.is_(None)).all()
        linked_any = False
        for fee in unlinked_fees:
            enrollment = db.query(Enrollment).filter_by(
                student_id=fee.student_id,
                academic_year_id=fee.academic_year_id,
            ).first()
            if enrollment:
                fee.enrollment_id = enrollment.id
                linked_any = True
        if linked_any:
            db.commit()
    payment_totals = (
        db.query(
            FeePayment.student_fee_id.label("student_fee_id"),
            func.coalesce(func.sum(FeePayment.amount_paid), 0).label("total_paid"),
        )
        .group_by(FeePayment.student_fee_id)
        .subquery()
    )

    fee_totals = (
    db.query(
        Enrollment.student_id.label("student_id"),
        Enrollment.class_id.label("class_id"),
        Enrollment.academic_year_id.label("academic_year_id"),
        func.coalesce(func.sum(StudentFee.net_amount), 0).label("total_due"),
        func.sum(func.coalesce(payment_totals.c.total_paid, 0)).label("total_paid"),
    )
    .select_from(StudentFee)
    .join(Enrollment, Enrollment.id == StudentFee.enrollment_id)
    .outerjoin(FeeStructure, StudentFee.fee_structure_id == FeeStructure.id)
    .outerjoin(payment_totals, payment_totals.c.student_fee_id == StudentFee.id)
    )

    if academic_year_id is not None:
        fee_totals = fee_totals.filter(Enrollment.academic_year_id == academic_year_id)
    else:
        fee_totals = fee_totals.filter(
            Enrollment.status.in_(ACTIVE_ENROLLMENT_STATUSES),
            ~StudentFee.id.in_(_carried_forward_source_ids_subquery()),
        )

    if class_id is not None:
        fee_totals = fee_totals.filter(Enrollment.class_id == class_id)

    fee_totals = fee_totals.group_by(
        Enrollment.student_id, Enrollment.class_id, Enrollment.academic_year_id
    ).subquery()

    q = (
        db.query(
            Student,
            Class.name.label("class_name"),
            fee_totals.c.class_id,
            fee_totals.c.academic_year_id,
            fee_totals.c.total_due,
            fee_totals.c.total_paid,
        )
        .join(fee_totals, fee_totals.c.student_id == Student.id)
        .outerjoin(Class, Class.id == fee_totals.c.class_id)
        .filter(Student.status == StudentStatusEnum.Active)
    )

    defaulters = []
    for student, class_name, row_class_id, row_year_id, total_due, total_paid in q.all():
        balance = Decimal(str(total_due)) - Decimal(str(total_paid))
        if balance > 0:
            defaulters.append({
                "student_id":   student.id,
                "student_name": student.name_en,
                "class_id":     row_class_id,
                "class_name":   class_name or "—",
                "contact":      student.contact,
                "total_due":    float(total_due),
                "total_paid":   float(total_paid),
                "balance":      float(balance),
            })

    # When no specific year is requested, a promoted student can legitimately
    # have outstanding rows in more than one year (e.g. carry-over from the
    # previous year before promotion). Keep only the most relevant row per
    # student so the report lists each student once. When a year IS specified
    # the grouping already guarantees one row per student.
    if academic_year_id is None:
        seen: dict[int, dict] = {}
        for d in defaulters:
            sid = d["student_id"]
            prev = seen.get(sid)
            if prev is None or d["balance"] > prev["balance"]:
                seen[sid] = d
        defaulters = list(seen.values())

    # Sort by class (academic ladder), then balance desc within a class so the
    # biggest defaulters surface first in each grade section.
    defaulters.sort(key=lambda x: (
        _class_sort_key(x["class_name"]),
        -x["balance"],
        (x["student_name"] or "").lower(),
    ))
    return defaulters




def get_monthly_collections(
    db: Session,
    month: int,
    academic_year_id: Optional[int] = None,
) -> list[dict]:
    q = (
        db.query(
            FeePayment.payment_date.label("pdate"),
            func.coalesce(func.sum(FeePayment.amount_paid), 0).label("total"),
        )
        .filter(extract("month", FeePayment.payment_date) == month)
    )
    if academic_year_id is not None:
        q = (
            q.join(StudentFee, StudentFee.id == FeePayment.student_fee_id)
             .filter(StudentFee.academic_year_id == academic_year_id)
        )
    rows = (
        q.group_by(FeePayment.payment_date)
         .order_by(FeePayment.payment_date)
         .all()
    )
    MONTH_SHORT = ["Jan","Feb","Mar","Apr","May","Jun",
                   "Jul","Aug","Sep","Oct","Nov","Dec"]
    return [
        {"day": f"{r.pdate.day} {MONTH_SHORT[r.pdate.month-1]}", "collected": float(r.total)}
        for r in rows
    ]


def get_collection_summary(
    db: Session,
    class_id: Optional[int] = None,
    academic_year_id: Optional[int] = None,
) -> dict:
    """
    Returns overall collection totals for ALL enrolled students (not just
    defaulters).  Used by the KPI cards and donut chart on the Defaulters page
    so that "Collected" includes students who have fully paid as well as those
    who have only partially paid.

    Returns { total_due, total_paid, total_balance, total_students, defaulters,
              by_class: [{ class_name, total_due, total_paid, total_balance }] }
    """
    payment_totals = (
        db.query(
            FeePayment.student_fee_id.label("student_fee_id"),
            func.coalesce(func.sum(FeePayment.amount_paid), 0).label("total_paid"),
        )
        .group_by(FeePayment.student_fee_id)
        .subquery()
    )

    # --- Per-student aggregation (for overall totals + defaulter count) ---
    fee_totals = (
        db.query(
            Enrollment.student_id.label("student_id"),
            Enrollment.class_id.label("class_id"),
            Enrollment.academic_year_id.label("academic_year_id"),
            func.coalesce(func.sum(StudentFee.net_amount), 0).label("total_due"),
            func.sum(func.coalesce(payment_totals.c.total_paid, 0)).label("total_paid"),
        )
        .select_from(StudentFee)
        .join(Enrollment, Enrollment.id == StudentFee.enrollment_id)
        .outerjoin(payment_totals, payment_totals.c.student_fee_id == StudentFee.id)
    )

    if academic_year_id is not None:
        fee_totals = fee_totals.filter(Enrollment.academic_year_id == academic_year_id)
    else:
        fee_totals = fee_totals.filter(
            Enrollment.status.in_(ACTIVE_ENROLLMENT_STATUSES),
            ~StudentFee.id.in_(_carried_forward_source_ids_subquery()),
        )

    if class_id is not None:
        fee_totals = fee_totals.filter(Enrollment.class_id == class_id)

    rows = (
        fee_totals
        .group_by(
            Enrollment.student_id, Enrollment.class_id, Enrollment.academic_year_id
        )
        .all()
    )

    total_due = Decimal("0.00")
    total_paid = Decimal("0.00")
    total_students = 0
    defaulters = 0

    for r in rows:
        due  = Decimal(str(r.total_due))
        paid = Decimal(str(r.total_paid))
        balance = due - paid
        total_due  += due
        total_paid += paid
        total_students += 1
        if balance > 0:
            defaulters += 1

    # --- Per-grade aggregation (for the stacked bar chart) ---
    # Group by Class.name (grade) only, collapsing divisions (7-A, 7-B, ...)
    # into a single bar per grade.  Otherwise the chart shows duplicate
    # "Class 9" bars, one per division.
    class_rows = (
        db.query(
            Class.name.label("name"),
            func.coalesce(func.sum(StudentFee.net_amount), 0).label("total_due"),
            func.sum(func.coalesce(payment_totals.c.total_paid, 0)).label("total_paid"),
        )
        .select_from(StudentFee)
        .join(Enrollment, Enrollment.id == StudentFee.enrollment_id)
        .outerjoin(Class, Class.id == Enrollment.class_id)
        .outerjoin(payment_totals, payment_totals.c.student_fee_id == StudentFee.id)
    )

    if academic_year_id is not None:
        class_rows = class_rows.filter(Enrollment.academic_year_id == academic_year_id)
    else:
        class_rows = class_rows.filter(Enrollment.status.in_(ACTIVE_ENROLLMENT_STATUSES))

    if class_id is not None:
        class_rows = class_rows.filter(Enrollment.class_id == class_id)

    class_rows = (
        class_rows
        .group_by(Class.name)
        .order_by(
            (func.coalesce(func.sum(StudentFee.net_amount), 0)
             - func.sum(func.coalesce(payment_totals.c.total_paid, 0))).desc()
        )
        .all()
    )

    by_class = []
    for cr in class_rows:
        due  = Decimal(str(cr.total_due))
        paid = Decimal(str(cr.total_paid))
        by_class.append({
            "class_name":   cr.name or "—",
            "total_due":    float(due),
            "total_paid":   float(paid),
            "total_balance": float(due - paid),
        })

    return {
        "total_students": total_students,
        "defaulters": defaulters,
        "total_due":  float(total_due),
        "total_paid": float(total_paid),
        "total_balance": float(total_due - total_paid),
        "by_class": by_class,
    }


def get_payment_options(db: Session, student_id: int) -> dict:
    """
    Returns month-based flexible payment options for a student.

    The school year is 12 months.  A payment always covers a contiguous number
    of months (3, 6, 9, or 12).  After any partial payment all valid remaining
    month groupings are offered — there is no "plan locking".

    Options logic
    ─────────────
        remaining_months == 12  →  show 12, 6, 3
        remaining_months == 9   →  show 9 (clears all), 6, 3
        remaining_months == 6   →  show 6 (clears all), 3
        remaining_months == 3   →  show 3 (clears all)
        remaining_months == 0   →  empty list (fully paid)

    The per-month rate is always derived from the ORIGINAL total (never the
    remaining balance), so a 3-month payment always costs the same per-month
    rate regardless of how many months were already paid.  The "clears all"
    option uses total_balance directly to avoid rounding drift.

    Arrear invoices are excluded — they are shown separately in the UI and are
    not payable through these month options.

    Return shape
    ─────────────
    {
      "student_id": int,
      "fee_items": [
        {
          "student_fee_id": int,
          "fee_head_name": str,
          "original_amount": Decimal,
          "paid_amount": Decimal,
          "balance": Decimal,
        }
      ],
      "summary": {
        "total_original": Decimal,
        "total_paid": Decimal,
        "total_balance": Decimal,
        "months_paid": int,
        "remaining_months": int,
        "per_month_rate": Decimal,
        "options": [
          {
            "months": int,
            "amount": Decimal,
            "clears_all": bool,
            "label": "Pay for N Months",
            "sublabel": "Clears all dues" | "N month coverage",
          }
        ]
      }
    }
    """
    from app.services.academic_year_service import require_current_academic_year

    try:
        year = require_current_academic_year(db)
        year_id = year.id
    except Exception:
        year_id = None

    query = (
        db.query(StudentFee)
        .options(joinedload(StudentFee.fee_structure).joinedload(FeeStructure.fee_head))
        .outerjoin(Enrollment, Enrollment.id == StudentFee.enrollment_id)
        .filter(or_(StudentFee.student_id == student_id, Enrollment.student_id == student_id))
        .filter(StudentFee.invoice_type != "arrear")
    )
    if year_id:
        query = query.filter(StudentFee.academic_year_id == year_id)

    student_fees = query.all()

    # Single grouped paid-amount query — avoids N+1 per fee head.
    sf_ids = [sf.id for sf in student_fees]
    paid_map: dict[int, Decimal] = {}
    if sf_ids:
        for sf_id, total in (
            db.query(
                FeePayment.student_fee_id,
                func.coalesce(func.sum(FeePayment.amount_paid), 0),
            )
            .filter(FeePayment.student_fee_id.in_(sf_ids))
            .group_by(FeePayment.student_fee_id)
            .all()
        ):
            paid_map[sf_id] = Decimal(str(total))

    fee_items = []
    total_original = Decimal("0.00")
    total_paid_all = Decimal("0.00")
    months_paid = 0

    for sf in student_fees:
        paid = paid_map.get(sf.id, Decimal("0.00"))
        original = Decimal(str(sf.net_amount))
        balance = original - paid
        fee_head_name = (
            sf.fee_structure.fee_head.name
            if sf.fee_structure and sf.fee_structure.fee_head
            else "General Fee"
        )
        fee_items.append({
            "student_fee_id": sf.id,
            "fee_head_name": fee_head_name,
            "original_amount": original,
            "paid_amount": paid,
            "balance": balance,
        })
        total_original += original
        total_paid_all += paid
        # months_paid is written to every row together by allocate_payment(),
        # so they are always in sync.  max() is a defensive guard only.
        months_paid = max(months_paid, int(sf.months_paid or 0))

    total_balance = total_original - total_paid_all

    # Per-month rate is always derived from the ORIGINAL total.
    per_month_rate = (total_original / Decimal("12")).quantize(Decimal("0.01"))
    remaining_months = max(0, 12 - months_paid)

    # Build options.  The UI contract (admin + parents portal) is:
    #   - one PRIMARY "clears all dues" card = paying exactly remaining_months
    #   - zero or more SECONDARY cards = the smaller groupings (6 and 3 only)
    #     that are strictly less than remaining_months.
    # The 9-month card is NEVER a secondary — it only appears as the "clears
    # all" primary when exactly 3 months are already paid.  The 12-month card
    # is only the primary when nothing is paid yet.
    VALID_STEPS = (3, 6, 9, 12)
    options = []
    if remaining_months > 0 and total_balance > Decimal("0.00"):
        # Primary: clears all dues (the remaining balance in one shot).
        # Use the exact remaining balance to avoid any rounding drift.
        primary_months = remaining_months if remaining_months in VALID_STEPS else None
        if primary_months is not None:
            options.append({
                "months": primary_months,
                "amount": total_balance,
                "clears_all": True,
                "label": f"Pay for {primary_months} Months",
                "sublabel": "Clears all dues",
            })
        # Secondaries: only 6 and 3 (never 9 or 12), strictly smaller than remaining.
        for months in (6, 3):
            if months < remaining_months:
                amount = _months_amount(total_original, months)
                options.append({
                    "months": months,
                    "amount": amount,
                    "clears_all": False,
                    "label": f"Pay for {months} Months",
                    "sublabel": f"{months} month coverage",
                })

    return {
        "student_id": student_id,
        "fee_items": fee_items,
        "summary": {
            "total_original": total_original,
            "total_paid": total_paid_all,
            "total_balance": total_balance,
            "months_paid": months_paid,
            "remaining_months": remaining_months,
            "per_month_rate": per_month_rate,
            "options": options,
        },
    }