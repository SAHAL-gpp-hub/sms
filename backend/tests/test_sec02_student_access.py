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
    Class,
    Enrollment,
    EnrollmentStatusEnum,
    GenderEnum,
    Student,
    StudentStatusEnum,
    Subject,
    TeacherClassAssignment,
    User,
)


@pytest.fixture(scope="module")
def sec02_env(tmp_path_factory):
    db_file = tmp_path_factory.mktemp("sec02_db") / "sec02.db"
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

    subj_math = Subject(name="Math", code="M1", class_id=cls_1a.id)
    db.add(subj_math)
    db.flush()

    admin = User(name="Admin", email="sec02-admin@test.com", password_hash=get_password_hash("Pass123!"), role="admin", is_active=True)
    teacher_1a = User(name="Teacher 1A", email="sec02-t1a@test.com", password_hash=get_password_hash("Pass123!"), role="teacher", is_active=True)
    subj_teacher_1a = User(name="Subject 1A", email="sec02-s1a@test.com", password_hash=get_password_hash("Pass123!"), role="teacher", is_active=True)
    teacher_1b = User(name="Teacher 1B", email="sec02-t1b@test.com", password_hash=get_password_hash("Pass123!"), role="teacher", is_active=True)
    parent_1a = User(name="Parent 1A", email="sec02-p1a@test.com", password_hash=get_password_hash("Pass123!"), role="parent", is_active=True)
    parent_1b = User(name="Parent 1B", email="sec02-p1b@test.com", password_hash=get_password_hash("Pass123!"), role="parent", is_active=True)
    db.add_all([admin, teacher_1a, subj_teacher_1a, teacher_1b, parent_1a, parent_1b])
    db.flush()

    db.add_all([
        TeacherClassAssignment(teacher_id=teacher_1a.id, class_id=cls_1a.id, academic_year_id=year.id, subject_id=None),
        TeacherClassAssignment(teacher_id=subj_teacher_1a.id, class_id=cls_1a.id, academic_year_id=year.id, subject_id=subj_math.id),
        TeacherClassAssignment(teacher_id=teacher_1b.id, class_id=cls_1b.id, academic_year_id=year.id, subject_id=None),
    ])

    stu_1a = Student(
        student_id="SMS-SEC02-1A", name_en="Aarav OneA", name_gu="આરવ", dob=date(2018, 5, 1),
        gender=GenderEnum.M, class_id=cls_1a.id, father_name="Parent A", contact="9876500001",
        admission_date=date(2026, 6, 1), academic_year_id=year.id, status=StudentStatusEnum.Active, parent_user_id=parent_1a.id,
    )
    stu_1b = Student(
        student_id="SMS-SEC02-1B", name_en="Vivaan OneB", name_gu="વિવાન", dob=date(2018, 6, 1),
        gender=GenderEnum.M, class_id=cls_1b.id, father_name="Parent B", contact="9876500002",
        admission_date=date(2026, 6, 1), academic_year_id=year.id, status=StudentStatusEnum.Active, parent_user_id=parent_1b.id,
    )
    db.add_all([stu_1a, stu_1b])
    db.flush()

    db.add_all([
        Enrollment(student_id=stu_1a.id, class_id=cls_1a.id, academic_year_id=year.id, status=EnrollmentStatusEnum.active),
        Enrollment(student_id=stu_1b.id, class_id=cls_1b.id, academic_year_id=year.id, status=EnrollmentStatusEnum.active),
    ])
    db.commit()

    ids = {"stu_1a_id": stu_1a.id, "stu_1b_id": stu_1b.id}
    db.close()

    with TestClient(app) as client:
        yield client, ids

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


def test_assigned_teachers_can_view_own_class_student_and_tc(sec02_env):
    client, ids = sec02_env
    t1a_headers = _login(client, "sec02-t1a@test.com")
    s1a_headers = _login(client, "sec02-s1a@test.com")

    own_res = client.get(f"/api/v1/students/{ids['stu_1a_id']}", headers=t1a_headers)
    assert own_res.status_code == 200, f"Class teacher should access own student, got {own_res.status_code}: {own_res.text}"
    assert own_res.json()["id"] == ids["stu_1a_id"]

    subj_res = client.get(f"/api/v1/students/{ids['stu_1a_id']}", headers=s1a_headers)
    assert subj_res.status_code == 200, f"Assigned subject teacher should view class student, got {subj_res.status_code}"

    tc_res = client.get(f"/api/v1/students/{ids['stu_1a_id']}/tc", headers=t1a_headers)
    assert tc_res.status_code == 200, f"Assigned teacher should access own student's TC preview, got {tc_res.status_code}"


def test_other_class_teacher_and_unlinked_parent_get_403_on_student_detail(sec02_env):
    client, ids = sec02_env
    t1b_headers = _login(client, "sec02-t1b@test.com")
    p1b_headers = _login(client, "sec02-p1b@test.com")
    p1a_headers = _login(client, "sec02-p1a@test.com")

    assert client.get(f"/api/v1/students/{ids['stu_1a_id']}", headers=t1b_headers).status_code == 403
    assert client.get(f"/api/v1/students/{ids['stu_1a_id']}", headers=p1b_headers).status_code == 403
    assert client.get(f"/api/v1/students/{ids['stu_1a_id']}", headers=p1a_headers).status_code == 200
