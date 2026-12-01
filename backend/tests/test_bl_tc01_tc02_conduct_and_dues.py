from datetime import date
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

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
    TransferCertificate,
    User,
    YearStatusEnum,
)


@pytest.fixture()
def tc_env():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    def _override_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    prev = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = _override_db
    Base.metadata.create_all(bind=engine)

    db = TestingSessionLocal()
    ay = AcademicYear(
        label="2025-26", start_date=date(2025, 6, 1), end_date=date(2026, 3, 31),
        is_current=True, status=YearStatusEnum.active,
    )
    db.add(ay)
    db.flush()

    cls = Class(name="5", division="A", academic_year_id=ay.id)
    db.add(cls)
    db.flush()

    admin = User(
        name="Principal", email="tc01-admin@test.com",
        password_hash=get_password_hash("Pass123!"), role="admin", is_active=True,
    )
    db.add(admin)
    db.flush()

    stu_unpaid = Student(
        student_id="TC01-UNPAID", name_en="Unpaid TC", name_gu="અ", dob=date(2015, 1, 1),
        gender=GenderEnum.M, class_id=cls.id, father_name="F1", contact="9876544001",
        admission_date=date(2025, 6, 1), academic_year_id=ay.id, status=StudentStatusEnum.Active,
    )
    stu_paid = Student(
        student_id="TC01-PAID", name_en="Clear TC", name_gu="બ", dob=date(2015, 2, 1),
        gender=GenderEnum.F, class_id=cls.id, father_name="F2", contact="9876544002",
        admission_date=date(2025, 6, 1), academic_year_id=ay.id, status=StudentStatusEnum.Active,
    )
    db.add_all([stu_unpaid, stu_paid])
    db.flush()

    enr_unpaid = Enrollment(student_id=stu_unpaid.id, class_id=cls.id, academic_year_id=ay.id, roll_number="1", status=EnrollmentStatusEnum.active)
    enr_paid = Enrollment(student_id=stu_paid.id, class_id=cls.id, academic_year_id=ay.id, roll_number="2", status=EnrollmentStatusEnum.active)
    db.add_all([enr_unpaid, enr_paid])
    db.flush()

    fh = FeeHead(name="Tuition", frequency="Annual", is_active=True)
    db.add(fh)
    db.flush()
    fs = FeeStructure(class_id=cls.id, fee_head_id=fh.id, academic_year_id=ay.id, amount=Decimal("6000.00"))
    db.add(fs)
    db.flush()

    db.add(StudentFee(
        student_id=stu_unpaid.id, enrollment_id=enr_unpaid.id, fee_structure_id=fs.id,
        concession=Decimal("0.00"), net_amount=Decimal("6000.00"), academic_year_id=ay.id,
    ))
    db.commit()

    ids = {"unpaid_id": stu_unpaid.id, "paid_id": stu_paid.id}
    db.close()

    with TestClient(app) as client:
        yield client, TestingSessionLocal, ids

    Base.metadata.drop_all(bind=engine)
    if prev is None:
        app.dependency_overrides.pop(get_db, None)
    else:
        app.dependency_overrides[get_db] = prev
    engine.dispose()


def test_tc_honours_conduct_blocks_unpaid_without_force_and_returns_tc_number(tc_env):
    client, SessionLocal, ids = tc_env
    tok = client.post("/api/v1/auth/login", data={"username": "tc01-admin@test.com", "password": "Pass123!"}).json()["access_token"]
    hdrs = {"Authorization": f"Bearer {tok}"}

    # 1. Unpaid dues without force=True -> blocked (400 or 422)
    blocked = client.post(
        f"/api/v1/yearend/issue-tc/{ids['unpaid_id']}",
        json={"reason": "Moving abroad", "conduct": "Excellent"},
        headers=hdrs,
    )
    assert blocked.status_code in (400, 422), f"Unpaid TC allowed without force: {blocked.status_code} {blocked.text}"

    # 2. Clear student succeeds with conduct="Excellent" and returns tc_number
    ok_paid = client.post(
        f"/api/v1/yearend/issue-tc/{ids['paid_id']}",
        json={"reason": "Graduated", "conduct": "Excellent"},
        headers=hdrs,
    )
    assert ok_paid.status_code == 200, ok_paid.text
    paid_json = ok_paid.json()
    assert paid_json.get("tc_number", "").startswith("TC-"), paid_json

    # 3. Unpaid student with force=True succeeds and persists requested conduct & tc_number
    ok_forced = client.post(
        f"/api/v1/yearend/issue-tc/{ids['unpaid_id']}",
        json={"reason": "Fee waived", "conduct": "Very Good", "force": True},
        headers=hdrs,
    )
    assert ok_forced.status_code == 200, ok_forced.text
    forced_json = ok_forced.json()
    assert forced_json.get("tc_number", "").startswith("TC-"), forced_json

    with SessionLocal() as db:
        cert_paid = db.query(TransferCertificate).filter_by(student_id=ids["paid_id"]).one()
        cert_unpaid = db.query(TransferCertificate).filter_by(student_id=ids["unpaid_id"]).one()
        assert cert_paid.conduct == "Excellent", f"Conduct dropped to {cert_paid.conduct}"
        assert cert_unpaid.conduct == "Very Good", f"Conduct dropped to {cert_unpaid.conduct}"
