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
    FeeHead,
    FeeStructure,
    GenderEnum,
    Student,
    StudentStatusEnum,
    Subject,
    User,
    YearStatusEnum,
)


@pytest.fixture()
def yr03_env():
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
    ay_closed = AcademicYear(
        label="2025-26", start_date=date(2025, 6, 1), end_date=date(2026, 3, 31),
        is_current=False, status=YearStatusEnum.closed,
    )
    ay_active = AcademicYear(
        label="2026-27", start_date=date(2026, 6, 1), end_date=date(2027, 3, 31),
        is_current=True, status=YearStatusEnum.active,
    )
    db.add_all([ay_closed, ay_active])
    db.flush()

    cls_closed = Class(name="1", division="A", academic_year_id=ay_closed.id)
    cls_active = Class(name="2", division="A", academic_year_id=ay_active.id)
    db.add_all([cls_closed, cls_active])
    db.flush()

    admin = User(
        name="Principal", email="yr03-admin@test.com",
        password_hash=get_password_hash("Pass123!"), role="admin", is_active=True,
    )
    db.add(admin)
    db.flush()

    stu = Student(
        student_id="YR03-1", name_en="Closed Year Stu", name_gu="અ", dob=date(2019, 1, 1),
        gender=GenderEnum.M, class_id=cls_active.id, father_name="F1", contact="9876542001",
        admission_date=date(2025, 6, 1), academic_year_id=ay_active.id, status=StudentStatusEnum.Active,
    )
    db.add(stu)
    db.flush()

    enr_closed = Enrollment(
        student_id=stu.id, class_id=cls_closed.id, academic_year_id=ay_closed.id,
        roll_number="1", status=EnrollmentStatusEnum.active, promotion_action="promoted",
    )
    db.add(enr_closed)
    db.flush()

    subj_closed = Subject(name="Math", class_id=cls_closed.id, max_theory=100, max_practical=0, is_active=True)
    db.add(subj_closed)
    db.flush()

    exam_closed = Exam(name="Unit Test 1", class_id=cls_closed.id, academic_year_id=ay_closed.id, exam_date=date(2025, 8, 15))
    db.add(exam_closed)
    db.flush()

    fh = FeeHead(name="Tuition", frequency="Annual", is_active=True)
    db.add(fh)
    db.commit()

    ids = {
        "ay_closed_id": ay_closed.id,
        "cls_closed_id": cls_closed.id,
        "stu_id": stu.id,
        "enr_closed_id": enr_closed.id,
        "subj_closed_id": subj_closed.id,
        "exam_closed_id": exam_closed.id,
        "fee_head_id": fh.id,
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


def test_closed_academic_year_rejects_attendance_marks_exams_and_fee_structure_writes(yr03_env):
    client, ids = yr03_env
    tok = client.post("/api/v1/auth/login", data={"username": "yr03-admin@test.com", "password": "Pass123!"}).json()["access_token"]
    hdrs = {"Authorization": f"Bearer {tok}"}

    # 1. Attendance write against closed year
    r_att = client.post(
        "/api/v1/attendance/bulk",
        json={"entries": [{"enrollment_id": ids["enr_closed_id"], "class_id": ids["cls_closed_id"], "date": "2025-08-05", "status": "A"}]},
        headers=hdrs,
    )
    assert r_att.status_code in (400, 422), f"Closed year accepted attendance write: {r_att.status_code} {r_att.text}"

    # 2. Exam creation against closed year
    r_exam = client.post(
        "/api/v1/marks/exams",
        json={"name": "Retroactive Exam", "class_id": ids["cls_closed_id"], "academic_year_id": ids["ay_closed_id"], "exam_date": "2026-03-10"},
        headers=hdrs,
    )
    assert r_exam.status_code in (400, 422), f"Closed year accepted exam creation: {r_exam.status_code} {r_exam.text}"

    # 3. Marks bulk write against closed year
    r_marks = client.post(
        "/api/v1/marks/bulk",
        json=[{
            "student_id": ids["stu_id"],
            "enrollment_id": ids["enr_closed_id"],
            "subject_id": ids["subj_closed_id"],
            "exam_id": ids["exam_closed_id"],
            "theory_marks": 55,
            "is_absent": False,
        }],
        headers=hdrs,
    )
    assert r_marks.status_code in (400, 422), f"Closed year accepted marks write: {r_marks.status_code} {r_marks.text}"

    # 4. Fee structure write against closed year
    r_fee = client.post(
        "/api/v1/fees/structure",
        json={
            "class_id": ids["cls_closed_id"],
            "fee_head_id": ids["fee_head_id"],
            "amount": 5000,
            "academic_year_id": ids["ay_closed_id"],
        },
        headers=hdrs,
    )
    assert r_fee.status_code in (400, 422), f"Closed year accepted fee structure write: {r_fee.status_code} {r_fee.text}"
