from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.database import Base, get_db
from app.core.security import get_password_hash
from app.main import app
from app.models.base_models import (
    AcademicYear,
    Attendance,
    Class,
    Enrollment,
    EnrollmentStatusEnum,
    GenderEnum,
    Student,
    StudentStatusEnum,
    TeacherClassAssignment,
    User,
)


@pytest.fixture(scope="module")
def sec04_env(tmp_path_factory):
    db_file = tmp_path_factory.mktemp("sec04_db") / "sec04.db"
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
    year = AcademicYear(label="2026-27", start_date=date(2026, 6, 1), end_date=date(2027, 3, 31), is_current=True)
    db.add(year)
    db.flush()

    cls_1a = Class(name="1", division="A", academic_year_id=year.id)
    cls_1b = Class(name="1", division="B", academic_year_id=year.id)
    db.add_all([cls_1a, cls_1b])
    db.flush()

    admin = User(name="Admin", email="sec04-admin@test.com", password_hash=get_password_hash("Pass123!"), role="admin", is_active=True)
    teacher_1a = User(name="Teacher 1A", email="sec04-t1a@test.com", password_hash=get_password_hash("Pass123!"), role="teacher", is_active=True)
    teacher_1b = User(name="Teacher 1B", email="sec04-t1b@test.com", password_hash=get_password_hash("Pass123!"), role="teacher", is_active=True)
    teacher_both = User(name="Teacher Both", email="sec04-tboth@test.com", password_hash=get_password_hash("Pass123!"), role="teacher", is_active=True)
    db.add_all([admin, teacher_1a, teacher_1b, teacher_both])
    db.flush()

    db.add_all([
        TeacherClassAssignment(teacher_id=teacher_1a.id, class_id=cls_1a.id, academic_year_id=year.id, subject_id=None),
        TeacherClassAssignment(teacher_id=teacher_1b.id, class_id=cls_1b.id, academic_year_id=year.id, subject_id=None),
        TeacherClassAssignment(teacher_id=teacher_both.id, class_id=cls_1a.id, academic_year_id=year.id, subject_id=None),
        TeacherClassAssignment(teacher_id=teacher_both.id, class_id=cls_1b.id, academic_year_id=year.id, subject_id=None),
    ])

    stu_1a = Student(
        student_id="SMS-SEC04-1A", name_en="Stu 1A", name_gu="એ", dob=date(2018, 1, 1),
        gender=GenderEnum.M, class_id=cls_1a.id, father_name="FA", contact="9876520001",
        admission_date=date(2026, 6, 1), academic_year_id=year.id, status=StudentStatusEnum.Active,
    )
    stu_1b = Student(
        student_id="SMS-SEC04-1B", name_en="Stu 1B", name_gu="બી", dob=date(2018, 2, 1),
        gender=GenderEnum.F, class_id=cls_1b.id, father_name="FB", contact="9876520002",
        admission_date=date(2026, 6, 1), academic_year_id=year.id, status=StudentStatusEnum.Active,
    )
    db.add_all([stu_1a, stu_1b])
    db.flush()

    enr_1a = Enrollment(student_id=stu_1a.id, class_id=cls_1a.id, academic_year_id=year.id, status=EnrollmentStatusEnum.active)
    enr_1b = Enrollment(student_id=stu_1b.id, class_id=cls_1b.id, academic_year_id=year.id, status=EnrollmentStatusEnum.active)
    db.add_all([enr_1a, enr_1b])
    db.commit()

    ids = {
        "cls_1a_id": cls_1a.id,
        "cls_1b_id": cls_1b.id,
        "stu_1a_id": stu_1a.id,
        "enr_1a_id": enr_1a.id,
        "enr_1b_id": enr_1b.id,
    }
    db.close()

    with TestClient(app) as client:
        yield client, ids, TestingSessionLocal

    Base.metadata.drop_all(bind=engine)
    if previous_override is None:
        app.dependency_overrides.pop(get_db, None)
    else:
        app.dependency_overrides[get_db] = previous_override
    engine.dispose()


def _login(client: TestClient, email: str) -> dict[str, str]:
    res = client.post("/api/v1/auth/login", data={"username": email, "password": "Pass123!"})
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_cross_class_enrollment_id_spoofing_in_attendance_bulk_is_rejected(sec04_env):
    client, ids, SessionLocal = sec04_env
    t1b_hdrs = _login(client, "sec04-t1b@test.com")
    t1a_hdrs = _login(client, "sec04-t1a@test.com")
    tboth_hdrs = _login(client, "sec04-tboth@test.com")
    admin_hdrs = _login(client, "sec04-admin@test.com")
    att_date = date(2026, 7, 15).isoformat()

    # Teacher 1B sends Class 1A's enrollment_id paired with Teacher 1B's own class_id
    spoof_res = client.post(
        "/api/v1/attendance/bulk",
        json=[{
            "enrollment_id": ids["enr_1a_id"],
            "student_id": ids["stu_1a_id"],
            "class_id": ids["cls_1b_id"],
            "date": att_date,
            "status": "A",
        }],
        headers=t1b_hdrs,
    )
    assert spoof_res.status_code == 403, f"Expected 403 on cross-class enrollment_id, got {spoof_res.status_code}: {spoof_res.text}"

    # Verify DB was NOT modified
    db = SessionLocal()
    assert db.query(Attendance).filter_by(enrollment_id=ids["enr_1a_id"], date=date(2026, 7, 15)).first() is None
    db.close()

    # Teacher assigned to both classes OR Admin sending mismatched enrollment.class_id != entry.class_id -> 422
    mismatch_teacher = client.post(
        "/api/v1/attendance/bulk",
        json=[{
            "enrollment_id": ids["enr_1a_id"],
            "class_id": ids["cls_1b_id"],
            "date": att_date,
            "status": "P",
        }],
        headers=tboth_hdrs,
    )
    assert mismatch_teacher.status_code == 422, f"Expected 422 on class mismatch, got {mismatch_teacher.status_code}"

    mismatch_admin = client.post(
        "/api/v1/attendance/bulk",
        json=[{
            "enrollment_id": ids["enr_1a_id"],
            "class_id": ids["cls_1b_id"],
            "date": att_date,
            "status": "P",
        }],
        headers=admin_hdrs,
    )
    assert mismatch_admin.status_code == 422, f"Expected 422 for admin class mismatch, got {mismatch_admin.status_code}"

    # Teacher 1A marking own class student succeeds -> 200
    valid_res = client.post(
        "/api/v1/attendance/bulk",
        json=[{
            "enrollment_id": ids["enr_1a_id"],
            "student_id": ids["stu_1a_id"],
            "class_id": ids["cls_1a_id"],
            "date": att_date,
            "status": "P",
        }],
        headers=t1a_hdrs,
    )
    assert valid_res.status_code == 200, valid_res.text
