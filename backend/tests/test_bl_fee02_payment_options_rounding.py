from datetime import date
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.database import Base, get_db
from app.core.security import get_password_hash
from app.main import app
from app.models.base_models import (
    AcademicYear,
    Class,
    Enrollment,
    EnrollmentStatusEnum,
    FeeHead,
    FeeStructure,
    GenderEnum,
    Student,
    StudentFee,
    StudentStatusEnum,
    User,
    YearStatusEnum,
)


@pytest.fixture(scope="module")
def fee02_env(tmp_path_factory):
    db_file = tmp_path_factory.mktemp("fee02_db") / "fee02.db"
    engine = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False})
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    def _override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    previous_override = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = _override_get_db
    Base.metadata.create_all(bind=engine)

    db = TestingSessionLocal()
    ay = AcademicYear(
        label="2026-27", start_date=date(2026, 6, 1), end_date=date(2027, 3, 31),
        is_current=True, status=YearStatusEnum.active,
    )
    db.add(ay)
    db.flush()

    cls1a = Class(name="1", division="A", academic_year_id=ay.id)
    db.add(cls1a)
    db.flush()

    admin = User(name="Admin", email="fee02-admin@test.com", password_hash=get_password_hash("Pass123!"), role="admin", is_active=True)
    db.add(admin)
    db.flush()

    stu = Student(
        student_id="SMS-FEE02-1", name_en="Std 1 Student", name_gu="અ", dob=date(2019, 1, 1),
        gender=GenderEnum.M, class_id=cls1a.id, father_name="F1", contact="9876544001",
        admission_date=date(2026, 6, 1), academic_year_id=ay.id, status=StudentStatusEnum.Active,
    )
    db.add(stu)
    db.flush()
    enr = Enrollment(student_id=stu.id, class_id=cls1a.id, academic_year_id=ay.id, status=EnrollmentStatusEnum.active)
    db.add(enr)
    db.flush()

    fh1 = FeeHead(name="Tuition", frequency="Annual", is_active=True)
    fh2 = FeeHead(name="Exam Fee", frequency="Annual", is_active=True)
    fh3 = FeeHead(name="Activity Fee", frequency="Annual", is_active=True)
    db.add_all([fh1, fh2, fh3])
    db.flush()

    # Exact Std 1 fee total = ₹8,600.00 (7200 + 800 + 600)
    for fh, amt in [(fh1, Decimal("7200.00")), (fh2, Decimal("800.00")), (fh3, Decimal("600.00"))]:
        fs = FeeStructure(class_id=cls1a.id, fee_head_id=fh.id, academic_year_id=ay.id, amount=amt)
        db.add(fs)
        db.flush()
        db.add(StudentFee(
            student_id=stu.id,
            enrollment_id=enr.id,
            fee_structure_id=fs.id,
            concession=Decimal("0.00"),
            net_amount=amt,
            academic_year_id=ay.id,
            invoice_type="regular",
        ))
    db.commit()
    stu_id = stu.id
    db.close()

    with TestClient(app) as client:
        yield client, stu_id

    Base.metadata.drop_all(bind=engine)
    if previous_override is None:
        app.dependency_overrides.pop(get_db, None)
    else:
        app.dependency_overrides[get_db] = previous_override
    engine.dispose()


def test_std1_8600_payment_options_have_zero_rounding_drift(fee02_env):
    client, stu_id = fee02_env
    tok = client.post("/api/v1/auth/login", data={"username": "fee02-admin@test.com", "password": "Pass123!"}).json()["access_token"]
    hdrs = {"Authorization": f"Bearer {tok}"}

    res = client.get(f"/api/v1/fees/payment-options/{stu_id}", headers=hdrs)
    assert res.status_code == 200, res.text
    summary = res.json()["summary"]
    by_months = {opt["months"]: Decimal(str(opt["amount"])) for opt in summary["options"]}

    assert by_months[12] == Decimal("8600.00")
    assert by_months[6] == Decimal("4300.00"), f"6-month drifted to {by_months[6]}"
    assert by_months[3] == Decimal("2150.00"), f"3-month drifted to {by_months[3]}"

    # Paying exact 3-month option (₹2,150.00) must leave exact ₹6,450.00 balance
    pay = client.post(
        "/api/v1/fees/payment",
        json={
            "student_id": stu_id,
            "amount_paid": 2150.00,
            "payment_date": "2026-07-01",
            "mode": "Cash",
            "months_to_cover": 3,
        },
        headers=hdrs,
    )
    assert pay.status_code == 201, pay.text
    assert Decimal(str(pay.json()["total_balance_after"])) == Decimal("6450.00")
