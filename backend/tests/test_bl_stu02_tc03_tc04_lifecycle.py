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
    User,
    YearStatusEnum,
)


@pytest.fixture()
def lifecycle_env():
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

    cls = Class(name="1", division="A", academic_year_id=ay.id)
    db.add(cls)
    db.flush()

    admin = User(
        name="Principal", email="stu02-admin@test.com",
        password_hash=get_password_hash("Pass123!"), role="admin", is_active=True,
    )
    db.add(admin)
    db.flush()

    s_keep = Student(
        student_id="LC-KEEP", name_en="Active Stay", name_gu="અ", dob=date(2019, 1, 1),
        gender=GenderEnum.M, class_id=cls.id, father_name="F1", contact="9876543101",
        admission_date=date(2025, 6, 1), academic_year_id=ay.id, status=StudentStatusEnum.Active,
    )
    s_tc = Student(
        student_id="LC-TC", name_en="TC Leaver", name_gu="બ", dob=date(2019, 2, 1),
        gender=GenderEnum.F, class_id=cls.id, father_name="F2", contact="9876543102",
        admission_date=date(2025, 6, 1), academic_year_id=ay.id, status=StudentStatusEnum.Active,
    )
    s_del = Student(
        student_id="LC-DEL", name_en="Soft Deleted", name_gu="ક", dob=date(2019, 3, 1),
        gender=GenderEnum.M, class_id=cls.id, father_name="F3", contact="9876543103",
        admission_date=date(2025, 6, 1), academic_year_id=ay.id, status=StudentStatusEnum.Active,
    )
    db.add_all([s_keep, s_tc, s_del])
    db.flush()

    enr_keep = Enrollment(student_id=s_keep.id, class_id=cls.id, academic_year_id=ay.id, roll_number="1", status=EnrollmentStatusEnum.active)
    enr_tc = Enrollment(student_id=s_tc.id, class_id=cls.id, academic_year_id=ay.id, roll_number="2", status=EnrollmentStatusEnum.active)
    enr_del = Enrollment(student_id=s_del.id, class_id=cls.id, academic_year_id=ay.id, roll_number="3", status=EnrollmentStatusEnum.active)
    db.add_all([enr_keep, enr_tc, enr_del])
    db.flush()

    fh = FeeHead(name="Tuition", frequency="Annual", is_active=True)
    db.add(fh)
    db.flush()
    fs = FeeStructure(class_id=cls.id, fee_head_id=fh.id, academic_year_id=ay.id, amount=Decimal("5000.00"))
    db.add(fs)
    db.flush()

    for enr, stu in [(enr_keep, s_keep), (enr_tc, s_tc), (enr_del, s_del)]:
        db.add(StudentFee(
            student_id=stu.id, enrollment_id=enr.id, fee_structure_id=fs.id,
            concession=Decimal("0.00"), net_amount=Decimal("5000.00"), academic_year_id=ay.id,
        ))
    db.commit()

    ids = {
        "ay_id": ay.id, "cls_id": cls.id,
        "keep_id": s_keep.id, "tc_id": s_tc.id, "del_id": s_del.id,
        "enr_tc_id": enr_tc.id, "enr_del_id": enr_del.id,
    }
    db.close()

    with TestClient(app) as client:
        yield client, TestingSessionLocal, ids

    Base.metadata.drop_all(bind=engine)
    if prev is None:
        app.dependency_overrides.pop(get_db, None)
    else:
        app.dependency_overrides[get_db] = prev
    engine.dispose()


def test_issue_tc_and_delete_student_close_enrollments_and_exclude_from_daily_and_defaulters(lifecycle_env):
    client, SessionLocal, ids = lifecycle_env
    tok = client.post("/api/v1/auth/login", data={"username": "stu02-admin@test.com", "password": "Pass123!"}).json()["access_token"]
    hdrs = {"Authorization": f"Bearer {tok}"}

    # Issue TC (using force=True for unpaid dues once BL-TC-01 guard is active; works before too)
    tc_res = client.post(
        f"/api/v1/yearend/issue-tc/{ids['tc_id']}",
        json={"reason": "Relocation", "conduct": "Good", "force": True},
        headers=hdrs,
    )
    assert tc_res.status_code == 200, tc_res.text

    # Delete student
    del_res = client.delete(f"/api/v1/students/{ids['del_id']}", headers=hdrs)
    assert del_res.status_code == 200, del_res.text

    with SessionLocal() as db:
        enr_tc = db.query(Enrollment).filter_by(id=ids["enr_tc_id"]).one()
        enr_del = db.query(Enrollment).filter_by(id=ids["enr_del_id"]).one()
        assert enr_tc.status == EnrollmentStatusEnum.transferred, f"TC enrollment remained {enr_tc.status}"
        assert enr_del.status == EnrollmentStatusEnum.dropped, f"Deleted enrollment remained {enr_del.status}"

    # Daily attendance roster must contain only active staying student
    daily_ids = [
        r["student_id"]
        for r in client.get(
            "/api/v1/attendance/daily",
            params={"class_id": ids["cls_id"], "date": "2025-11-10"},
            headers=hdrs,
        ).json()
    ]
    assert ids["keep_id"] in daily_ids
    assert ids["tc_id"] not in daily_ids, f"TC student still in daily roster: {daily_ids}"
    assert ids["del_id"] not in daily_ids, f"Left student still in daily roster: {daily_ids}"

    # Defaulters list must also exclude TC_Issued and Left students
    defaulter_ids = [
        d["student_id"]
        for d in client.get(
            "/api/v1/fees/defaulters",
            params={"academic_year_id": ids["ay_id"]},
            headers=hdrs,
        ).json()
    ]
    assert ids["keep_id"] in defaulter_ids
    assert ids["tc_id"] not in defaulter_ids, f"TC student still in defaulters: {defaulter_ids}"
    assert ids["del_id"] not in defaulter_ids, f"Left student still in defaulters: {defaulter_ids}"
