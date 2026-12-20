"""Regression tests for KVM 2 production-readiness, Year-End, and error-surfacing fixes."""

from datetime import date
from decimal import Decimal
import hashlib
import hmac
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.core.database import Base, get_db
from app.core.security import get_password_hash
from app.main import app
from app.models.base_models import (
    AcademicCalendar,
    AcademicYear,
    Class,
    Enrollment,
    EnrollmentStatusEnum,
    Exam,
    FeeHead,
    FeePayment,
    FeeStructure,
    GenderEnum,
    Student,
    StudentFee,
    StudentStatusEnum,
    Subject,
    User,
    YearStatusEnum,
)
from app.pdf import job_store
from app.routers.auth import CurrentUser, get_current_user
from app.services import calendar_service, yearend_service
from app.services.file_storage_service import FileStorageService


SQLALCHEMY_TEST_URL = "sqlite:///./test_kvm2_fixes.db"
engine = create_engine(SQLALCHEMY_TEST_URL, connect_args={"check_same_thread": False})
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def _override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture(scope="module", autouse=True)
def _setup_db():
    prev = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = _override_get_db
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)
    if prev is None:
        app.dependency_overrides.pop(get_db, None)
    else:
        app.dependency_overrides[get_db] = prev
    db_file = Path("test_kvm2_fixes.db")
    if db_file.exists():
        db_file.unlink()


@pytest.fixture()
def db():
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def client():
    return TestClient(app)


def _make_year(db, label: str, start: date, end: date, status: YearStatusEnum, is_current: bool = False):
    y = AcademicYear(label=label, start_date=start, end_date=end, status=status, is_current=is_current)
    db.add(y)
    db.flush()
    return y


_student_seq = 0


def _make_student(db, name: str, class_id: int, year_id: int, roll: str | int = 1, status=StudentStatusEnum.Active, gr: str | None = None):
    global _student_seq
    _student_seq += 1
    s = Student(
        student_id=f"SMS-KVM-{_student_seq:04d}",
        name_en=name,
        name_gu=name,
        gr_number=gr or f"GR-KVM-{_student_seq:04d}",
        father_name="Test Father",
        contact="9876543210",
        gender=GenderEnum.M,
        dob=date(2014, 1, 1),
        admission_date=date(2024, 6, 1),
        class_id=class_id,
        academic_year_id=year_id,
        roll_number=int(roll) if str(roll).isdigit() else None,
        status=status,
    )
    db.add(s)
    db.flush()
    e = Enrollment(
        student_id=s.id,
        academic_year_id=year_id,
        class_id=class_id,
        roll_number=str(roll),
        status=EnrollmentStatusEnum.active if status != StudentStatusEnum.Detained else EnrollmentStatusEnum.retained,
        enrolled_on=date.today(),
    )
    db.add(e)
    db.flush()
    return s, e


def test_health_endpoints_return_503_when_db_down(client, monkeypatch):
    import app.main as main_mod

    monkeypatch.setattr(main_mod, "check_db_connection", lambda: False)
    for path in ("/health", "/health/ready"):
        res = client.get(path)
        assert res.status_code == 503
        assert res.json()["db_connected"] is False


def test_heartbeat_returns_503_when_db_down(client, monkeypatch):
    import app.main as main_mod

    monkeypatch.setattr(settings, "CRON_SECRET", "test-cron-secret-value")
    monkeypatch.setattr(main_mod, "check_db_connection", lambda: False)
    called = []
    monkeypatch.setattr(main_mod, "_cleanup_expired_tokens_once", lambda: called.append("cleanup"))

    res = client.get("/api/v1/internal/heartbeat", headers={"Authorization": "Bearer test-cron-secret-value"})
    assert res.status_code == 503
    assert called == []


def test_forgot_password_case_insensitive_email(client, db, monkeypatch):
    from app.models.base_models import PasswordResetToken

    user = User(
        name="Case Admin",
        email="caseadmin@iqra.test",
        password_hash=get_password_hash("StrongPass@1"),
        role="admin",
        is_active=True,
    )
    db.add(user)
    db.commit()

    res = client.post("/api/v1/auth/forgot-password", json={"username_or_email": "CaseAdmin@IQRA.TEST"})
    assert res.status_code == 202
    assert db.query(PasswordResetToken).filter_by(user_id=user.id).count() == 1


def test_file_storage_rejects_sibling_prefix_traversal(tmp_path):
    base = tmp_path / "homework"
    sibling = tmp_path / "homework_evil"
    base.mkdir()
    sibling.mkdir()
    secret = sibling / "secret.txt"
    secret.write_text("nope")

    svc = FileStorageService(base_dir=str(base))
    with pytest.raises(HTTPException) as exc:
        svc.get_full_path("../homework_evil/secret.txt")
    assert exc.value.status_code == 400


def test_razorpay_webhook_rejects_invalid_json_with_400(client, monkeypatch):
    secret = "webhook_test_secret_12345"
    monkeypatch.setattr(settings, "RAZORPAY_WEBHOOK_SECRET", secret)
    body = b"{not-valid-json"
    sig = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()

    res = client.post(
        "/api/v1/payments/webhook",
        content=body,
        headers={"Content-Type": "application/json", "X-Razorpay-Signature": sig},
    )
    assert res.status_code == 400
    assert "Invalid webhook JSON" in res.json()["detail"]


def test_multi_year_arrears_carry_forward_and_block_tc(db):
    y1 = _make_year(db, "ARREAR-Y1", date(2024, 6, 1), date(2025, 5, 31), YearStatusEnum.active, is_current=True)
    y2 = _make_year(db, "ARREAR-Y2", date(2025, 6, 1), date(2026, 5, 31), YearStatusEnum.draft)
    y3 = _make_year(db, "ARREAR-Y3", date(2026, 6, 1), date(2027, 5, 31), YearStatusEnum.draft)
    c1 = Class(name="1", division="A", academic_year_id=y1.id)
    db.add(c1)
    db.flush()
    s, e1 = _make_student(db, "Multi Arrear", c1.id, y1.id, roll=1)
    head = FeeHead(name=f"Tuition-{y1.id}", frequency="annual")
    db.add(head)
    db.flush()
    fs = FeeStructure(class_id=c1.id, fee_head_id=head.id, amount=Decimal("10000"), academic_year_id=y1.id)
    db.add(fs)
    db.flush()
    sf1 = StudentFee(
        student_id=s.id, enrollment_id=e1.id, fee_structure_id=fs.id,
        concession=Decimal("0"), net_amount=Decimal("10000"),
        academic_year_id=y1.id, invoice_type="regular",
    )
    db.add(sf1)
    db.commit()

    # Promote Y1 -> Y2: creates arrear in Y2
    res1 = yearend_service.bulk_promote_students(db, c1.id, y2.id, student_actions={s.id: "promoted"})
    assert res1["success"] is True
    arrear_y2 = db.query(StudentFee).filter_by(student_id=s.id, academic_year_id=y2.id, invoice_type="arrear").one()
    assert Decimal(str(arrear_y2.net_amount)) == Decimal("10000")

    # Promote Y2 -> Y3: Y2 arrear MUST carry forward to Y3 (previously silently dropped!)
    c2 = db.query(Class).filter_by(name="2", division="A", academic_year_id=y2.id).one()
    res2 = yearend_service.bulk_promote_students(db, c2.id, y3.id, student_actions={s.id: "promoted"})
    assert res2["success"] is True
    arrear_y3 = db.query(StudentFee).filter_by(student_id=s.id, academic_year_id=y3.id, invoice_type="arrear").one()
    assert Decimal(str(arrear_y3.net_amount)) == Decimal("10000")
    assert arrear_y3.source_invoice_id == arrear_y2.id

    # issue_tc must see EXACTLY 1 unpaid leaf arrear (no double-counting!) and block TC
    with pytest.raises(ValueError, match="1 unpaid fee item"):
        yearend_service.issue_tc(db, s.id)


def test_candidate_list_exam_error_holds_student_instead_of_promoting(db, monkeypatch):
    y = _make_year(db, "EXAMERR-Y1", date(2025, 6, 1), date(2026, 5, 31), YearStatusEnum.active)
    c = Class(name="4", division="A", academic_year_id=y.id)
    db.add(c)
    db.flush()
    _make_student(db, "Exam Error Kid", c.id, y.id, roll=1)
    ex = Exam(name="Annual", class_id=c.id, academic_year_id=y.id, exam_date=date(2026, 3, 10))
    db.add(ex)
    db.commit()

    monkeypatch.setattr(yearend_service, "get_class_results", lambda *_a, **_kw: (_ for _ in ()).throw(RuntimeError("boom")))
    candidates = yearend_service.generate_candidate_list(db, c.id)
    assert len(candidates) == 1
    assert candidates[0]["exam_result"] == "ERROR"
    assert candidates[0]["suggested_action"] == "on_hold"
    assert candidates[0]["flags"]["exam_eval_error"] is True


def test_attendance_percentage_returns_none_when_no_working_days(db):
    y = _make_year(db, "NOWORK-Y1", date(2099, 6, 1), date(2100, 5, 31), YearStatusEnum.draft)
    c = Class(name="5", division="A", academic_year_id=y.id)
    db.add(c)
    db.flush()
    s, _ = _make_student(db, "Future Kid", c.id, y.id, roll=1)
    db.commit()
    assert yearend_service.get_attendance_percentage(db, s.id, c.id) is None


def test_undo_promotion_restores_status_only_detained_and_prefixed_class(db):
    y1 = _make_year(db, "UNDOFIX-Y1", date(2025, 6, 1), date(2026, 5, 31), YearStatusEnum.active)
    y2 = _make_year(db, "UNDOFIX-Y2", date(2026, 6, 1), date(2027, 5, 31), YearStatusEnum.draft)
    c1 = Class(name="Std 2", division="A", academic_year_id=y1.id)
    db.add(c1)
    db.flush()
    s_detained, _ = _make_student(db, "Detained Kid", c1.id, y1.id, roll="A-01", status=StudentStatusEnum.Detained)
    s_dropped, _ = _make_student(db, "Dropped Kid", c1.id, y1.id, roll="A-02", status=StudentStatusEnum.Active)
    s_tc, _ = _make_student(db, "TC Kid", c1.id, y1.id, roll="A-03", status=StudentStatusEnum.Active)
    db.commit()

    res = yearend_service.bulk_promote_students(
        db,
        c1.id,
        y2.id,
        student_actions={
            s_detained.id: "retained",
            s_dropped.id: "dropped",
            s_tc.id: "transferred",
        },
        roll_strategy="carry_forward",
    )
    assert res["success"] is True
    assert s_detained.roll_number is None  # alphanumeric roll did not crash
    db.refresh(s_dropped)
    db.refresh(s_tc)
    assert s_dropped.status == StudentStatusEnum.Left
    assert s_tc.status == StudentStatusEnum.TC_Issued

    undone = yearend_service.undo_promotion(db, c1.id, y2.id)
    assert undone["undone"] == 3
    db.refresh(s_detained)
    db.refresh(s_dropped)
    db.refresh(s_tc)
    assert s_detained.status == StudentStatusEnum.Detained
    assert s_dropped.status == StudentStatusEnum.Active
    assert s_tc.status == StudentStatusEnum.Active


def test_undo_promotion_blocks_when_arrear_has_payment(db):
    y1 = _make_year(db, "UNDOPAY-Y1", date(2025, 6, 1), date(2026, 5, 31), YearStatusEnum.active)
    y2 = _make_year(db, "UNDOPAY-Y2", date(2026, 6, 1), date(2027, 5, 31), YearStatusEnum.draft)
    c1 = Class(name="6", division="A", academic_year_id=y1.id)
    db.add(c1)
    db.flush()
    s, e1 = _make_student(db, "Paid Arrear Kid", c1.id, y1.id, roll=1)
    head = FeeHead(name=f"Fees-{y1.id}", frequency="annual")
    db.add(head)
    db.flush()
    fs = FeeStructure(class_id=c1.id, fee_head_id=head.id, amount=Decimal("2000"), academic_year_id=y1.id)
    db.add(fs)
    db.flush()
    db.add(StudentFee(
        student_id=s.id, enrollment_id=e1.id, fee_structure_id=fs.id,
        concession=Decimal("0"), net_amount=Decimal("2000"),
        academic_year_id=y1.id, invoice_type="regular",
    ))
    db.commit()

    yearend_service.bulk_promote_students(db, c1.id, y2.id, student_actions={s.id: "promoted"})
    arrear = db.query(StudentFee).filter_by(student_id=s.id, academic_year_id=y2.id, invoice_type="arrear").one()
    db.add(FeePayment(student_fee_id=arrear.id, amount_paid=Decimal("500"), payment_date=date.today(), mode="cash", receipt_number="RCPT-TEST-1"))
    db.commit()

    with pytest.raises(ValueError, match="fee payment"):
        yearend_service.undo_promotion(db, c1.id, y2.id)


def test_partial_promotion_can_resume_and_carry_forward_avoids_roll_collision(db):
    y1 = _make_year(db, "PARTIAL-Y1", date(2025, 6, 1), date(2026, 5, 31), YearStatusEnum.active)
    y2 = _make_year(db, "PARTIAL-Y2", date(2026, 6, 1), date(2027, 5, 31), YearStatusEnum.draft)
    c1 = Class(name="7", division="A", academic_year_id=y1.id)
    db.add(c1)
    db.flush()
    s1, _ = _make_student(db, "Hold First", c1.id, y1.id, roll=1)
    s2, _ = _make_student(db, "Hold Second", c1.id, y1.id, roll=1)
    db.commit()

    r1 = yearend_service.bulk_promote_students(db, c1.id, y2.id, student_actions={s1.id: "promoted", s2.id: "on_hold"}, roll_strategy="carry_forward")
    assert r1["promoted"] == 1
    assert r1["on_hold"] == 1
    db.refresh(c1)
    assert c1.promotion_status == "partial"

    r2 = yearend_service.bulk_promote_students(db, c1.id, y2.id, student_actions={s2.id: "promoted"}, roll_strategy="carry_forward")
    assert r2["promoted"] == 1
    e_s1 = db.query(Enrollment).filter_by(student_id=s1.id, academic_year_id=y2.id).one()
    e_s2 = db.query(Enrollment).filter_by(student_id=s2.id, academic_year_id=y2.id).one()
    assert e_s1.roll_number != e_s2.roll_number


def test_clone_subjects_normalizes_and_clone_fees_shifts_due_date(db):
    y1 = _make_year(db, "CLONE-Y1", date(2024, 6, 1), date(2025, 5, 31), YearStatusEnum.active)
    y2 = _make_year(db, "CLONE-Y2", date(2025, 6, 1), date(2026, 5, 31), YearStatusEnum.draft)
    c_old = Class(name="Std 1", division="A", academic_year_id=y1.id)
    c_new = Class(name="1", division="A", academic_year_id=y2.id)
    db.add_all([c_old, c_new])
    db.flush()
    db.add(Subject(name="Maths", class_id=c_old.id, max_theory=100, max_practical=0, passing_marks=33))
    head = FeeHead(name=f"CloneHead-{y1.id}", frequency="annual")
    db.add(head)
    db.flush()
    db.add(FeeStructure(class_id=c_old.id, fee_head_id=head.id, amount=Decimal("1000"), due_date=date(2024, 2, 29), academic_year_id=y1.id))
    db.commit()

    sub_res = yearend_service.clone_subjects(db, y1.id, y2.id)
    assert sub_res["created"] == 1
    fee_res = yearend_service.clone_fee_structure(db, y1.id, y2.id)
    assert fee_res["created"] == 1
    cloned_fs = db.query(FeeStructure).filter_by(class_id=c_new.id, fee_head_id=head.id, academic_year_id=y2.id).one()
    assert cloned_fs.due_date == date(2025, 2, 28)


def test_setup_seed_avoids_hardcoded_2025_26_and_duplicate_current_year(client, db):
    existing = db.query(AcademicYear).filter_by(is_current=True).first()
    if not existing:
        existing = _make_year(db, "EXISTING-CURR", date(2026, 6, 1), date(2027, 5, 31), YearStatusEnum.active, is_current=True)
        db.commit()

    prev_auth = app.dependency_overrides.get(get_current_user)
    app.dependency_overrides[get_current_user] = lambda: CurrentUser(id=1, name="Admin", email="a@b.c", role="admin", is_active=True)
    try:
        res = client.post("/api/v1/setup/seed")
    finally:
        if prev_auth is None:
            app.dependency_overrides.pop(get_current_user, None)
        else:
            app.dependency_overrides[get_current_user] = prev_auth
    assert res.status_code == 200
    assert res.json()["academic_year"] == existing.label
    assert db.query(AcademicYear).filter_by(is_current=True).count() == 1


def test_calendar_seed_requires_existing_year_and_avoids_duplicate_diwali(db):
    with pytest.raises(ValueError, match="not found"):
        calendar_service.seed_standard_holidays(db, 999999)

    y = _make_year(db, "CAL-2026", date(2026, 6, 1), date(2027, 5, 31), YearStatusEnum.draft)
    db.commit()
    calendar_service.seed_standard_holidays(db, y.id)
    titles = {row[0] for row in db.query(AcademicCalendar.title).filter_by(academic_year_id=y.id).all()}
    assert "Diwali Vacation" in titles
    assert "Diwali" not in titles


def test_job_store_prunes_expired_jobs(monkeypatch):
    jid = job_store.create_job()
    assert job_store.get(jid) is not None
    with job_store._lock:
        job_store._store[jid]["created_at"] = time.monotonic() - (job_store._JOB_TTL_SECONDS + 5)
    assert job_store.get(jid) is None
