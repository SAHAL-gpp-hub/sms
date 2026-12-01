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
    Exam,
    GenderEnum,
    Mark,
    Student,
    StudentStatusEnum,
    Subject,
    User,
    YearStatusEnum,
)
from app.services import marks_service


@pytest.fixture()
def yr01_env():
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
        label="2025-26",
        start_date=date(2025, 6, 1),
        end_date=date(2026, 3, 31),
        is_current=True,
        status=YearStatusEnum.active,
    )
    db.add(ay)
    db.flush()

    cls = Class(name="1", division="A", academic_year_id=ay.id)
    db.add(cls)
    db.flush()

    admin = User(
        name="Principal",
        email="yr01-admin@test.com",
        password_hash=get_password_hash("Pass123!"),
        role="admin",
        is_active=True,
    )
    db.add(admin)
    db.flush()

    subj = Subject(name="Math", class_id=cls.id, max_theory=100, max_practical=0, passing_marks=35, is_active=True)
    db.add(subj)
    db.flush()

    exam = Exam(name="Annual Exam", class_id=cls.id, academic_year_id=ay.id, exam_date=date(2026, 3, 15))
    db.add(exam)
    db.flush()

    s_pass = Student(
        student_id="YR01-P", name_en="Pass Student", name_gu="પ", dob=date(2019, 1, 1),
        gender=GenderEnum.M, class_id=cls.id, father_name="F1", contact="9876541001",
        admission_date=date(2025, 6, 1), academic_year_id=ay.id, status=StudentStatusEnum.Active,
    )
    s_fail = Student(
        student_id="YR01-F", name_en="Fail Student", name_gu="ફ", dob=date(2019, 2, 1),
        gender=GenderEnum.F, class_id=cls.id, father_name="F2", contact="9876541002",
        admission_date=date(2025, 6, 1), academic_year_id=ay.id, status=StudentStatusEnum.Active,
    )
    s_absent = Student(
        student_id="YR01-A", name_en="Absent Student", name_gu="અ", dob=date(2019, 3, 1),
        gender=GenderEnum.M, class_id=cls.id, father_name="F3", contact="9876541003",
        admission_date=date(2025, 6, 1), academic_year_id=ay.id, status=StudentStatusEnum.Active,
    )
    db.add_all([s_pass, s_fail, s_absent])
    db.flush()

    enr_p = Enrollment(student_id=s_pass.id, class_id=cls.id, academic_year_id=ay.id, roll_number="1", status=EnrollmentStatusEnum.active)
    enr_f = Enrollment(student_id=s_fail.id, class_id=cls.id, academic_year_id=ay.id, roll_number="2", status=EnrollmentStatusEnum.active)
    enr_a = Enrollment(student_id=s_absent.id, class_id=cls.id, academic_year_id=ay.id, roll_number="3", status=EnrollmentStatusEnum.active)
    db.add_all([enr_p, enr_f, enr_a])
    db.flush()

    db.add_all([
        Mark(student_id=s_pass.id, enrollment_id=enr_p.id, subject_id=subj.id, exam_id=exam.id, theory_marks=Decimal("80"), is_absent=False),
        Mark(student_id=s_fail.id, enrollment_id=enr_f.id, subject_id=subj.id, exam_id=exam.id, theory_marks=Decimal("20"), is_absent=False),
        Mark(student_id=s_absent.id, enrollment_id=enr_a.id, subject_id=subj.id, exam_id=exam.id, theory_marks=None, is_absent=True),
    ])
    db.commit()

    ids = {
        "ay_id": ay.id,
        "cls_id": cls.id,
        "exam_id": exam.id,
        "pass_id": s_pass.id,
        "fail_id": s_fail.id,
        "absent_id": s_absent.id,
    }
    db.close()

    with TestClient(app) as client:
        yield client, ids

    Base.metadata.drop_all(bind=engine)
    if prev is None:
        app.dependency_overrides.pop(get_db, None)
    else:
        app.dependency_overrides[get_db] = prev
    engine.dispose()


def test_lock_marks_preserves_fail_result_and_retained_suggestion(yr01_env):
    client, ids = yr01_env
    tok = client.post("/api/v1/auth/login", data={"username": "yr01-admin@test.com", "password": "Pass123!"}).json()["access_token"]
    hdrs = {"Authorization": f"Bearer {tok}"}

    # Before lock: FAIL -> retained
    before_cands = {
        c["student_id"]: c
        for c in client.get(f"/api/v1/yearend/promote/{ids['cls_id']}/candidates", headers=hdrs).json()["candidates"]
    }
    assert before_cands[ids["fail_id"]]["exam_result"] == "FAIL"
    assert before_cands[ids["fail_id"]]["suggested_action"] == "retained"
    assert before_cands[ids["absent_id"]]["exam_result"] == "FAIL"
    assert before_cands[ids["absent_id"]]["suggested_action"] == "retained"
    assert before_cands[ids["pass_id"]]["exam_result"] == "PASS"
    assert before_cands[ids["pass_id"]]["suggested_action"] == "promoted"

    # Lock marks
    lock_res = client.post("/api/v1/yearend/lock-marks", json={"academic_year_id": ids["ay_id"]}, headers=hdrs)
    assert lock_res.status_code == 200, lock_res.text
    assert lock_res.json()["locked"] >= 2

    # After lock: PASS/FAIL MUST stay separated from is_locked; failing students MUST stay retained!
    after_results = {
        r["student_id"]: r
        for r in client.get(
            "/api/v1/marks/results",
            params={"exam_id": ids["exam_id"], "class_id": ids["cls_id"]},
            headers=hdrs,
        ).json()
    }
    assert after_results[ids["pass_id"]]["result"] == "PASS"
    assert after_results[ids["pass_id"]]["is_locked"] is True
    assert after_results[ids["fail_id"]]["result"] == "FAIL"
    assert after_results[ids["fail_id"]]["is_locked"] is True
    assert after_results[ids["absent_id"]]["result"] == "FAIL"

    after_cands = {
        c["student_id"]: c
        for c in client.get(f"/api/v1/yearend/promote/{ids['cls_id']}/candidates", headers=hdrs).json()["candidates"]
    }
    assert after_cands[ids["fail_id"]]["exam_result"] == "FAIL", after_cands[ids["fail_id"]]
    assert after_cands[ids["fail_id"]]["suggested_action"] == "retained", after_cands[ids["fail_id"]]
    assert after_cands[ids["absent_id"]]["exam_result"] == "FAIL", after_cands[ids["absent_id"]]
    assert after_cands[ids["absent_id"]]["suggested_action"] == "retained", after_cands[ids["absent_id"]]
    assert after_cands[ids["pass_id"]]["exam_result"] == "PASS"
    assert after_cands[ids["pass_id"]]["suggested_action"] == "promoted"
