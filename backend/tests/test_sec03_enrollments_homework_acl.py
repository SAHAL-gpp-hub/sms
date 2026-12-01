from datetime import date, timedelta
from pathlib import Path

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
    Homework,
    HomeworkAttachment,
    HomeworkCompletion,
    Student,
    StudentStatusEnum,
    Subject,
    TeacherClassAssignment,
    User,
)
from app.services.file_storage_service import file_storage_service


@pytest.fixture(scope="module")
def sec03_env(tmp_path_factory):
    db_file = tmp_path_factory.mktemp("sec03_db") / "sec03.db"
    upload_dir = tmp_path_factory.mktemp("sec03_uploads")
    engine = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False})
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    def _override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    previous_override = app.dependency_overrides.get(get_db)
    previous_base_dir = file_storage_service.base_dir
    file_storage_service.base_dir = Path(upload_dir)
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

    subj_1a = Subject(name="English", code="E1", class_id=cls_1a.id)
    subj_1b = Subject(name="Science", code="S1", class_id=cls_1b.id)
    db.add_all([subj_1a, subj_1b])
    db.flush()

    admin = User(name="Admin", email="sec03-admin@test.com", password_hash=get_password_hash("Pass123!"), role="admin", is_active=True)
    teacher_1a = User(name="Teacher 1A", email="sec03-t1a@test.com", password_hash=get_password_hash("Pass123!"), role="teacher", is_active=True)
    teacher_1b = User(name="Teacher 1B", email="sec03-t1b@test.com", password_hash=get_password_hash("Pass123!"), role="teacher", is_active=True)
    parent_1a = User(name="Parent 1A", email="sec03-p1a@test.com", password_hash=get_password_hash("Pass123!"), role="parent", is_active=True)
    parent_1b = User(name="Parent 1B", email="sec03-p1b@test.com", password_hash=get_password_hash("Pass123!"), role="parent", is_active=True)
    db.add_all([admin, teacher_1a, teacher_1b, parent_1a, parent_1b])
    db.flush()

    db.add_all([
        TeacherClassAssignment(teacher_id=teacher_1a.id, class_id=cls_1a.id, academic_year_id=year.id, subject_id=None),
        TeacherClassAssignment(teacher_id=teacher_1b.id, class_id=cls_1b.id, academic_year_id=year.id, subject_id=None),
    ])

    stu_1a = Student(
        student_id="SMS-SEC03-1A", name_en="Stu OneA", name_gu="એ", dob=date(2018, 1, 1),
        gender=GenderEnum.F, class_id=cls_1a.id, father_name="FA", contact="9876510001",
        admission_date=date(2026, 6, 1), academic_year_id=year.id, status=StudentStatusEnum.Active, parent_user_id=parent_1a.id,
    )
    stu_1b = Student(
        student_id="SMS-SEC03-1B", name_en="Stu OneB", name_gu="બી", dob=date(2018, 2, 1),
        gender=GenderEnum.M, class_id=cls_1b.id, father_name="FB", contact="9876510002",
        admission_date=date(2026, 6, 1), academic_year_id=year.id, status=StudentStatusEnum.Active, parent_user_id=parent_1b.id,
    )
    db.add_all([stu_1a, stu_1b])
    db.flush()

    enr_1a = Enrollment(student_id=stu_1a.id, class_id=cls_1a.id, academic_year_id=year.id, status=EnrollmentStatusEnum.active)
    enr_1b = Enrollment(student_id=stu_1b.id, class_id=cls_1b.id, academic_year_id=year.id, status=EnrollmentStatusEnum.active)
    db.add_all([enr_1a, enr_1b])
    db.flush()

    hw_1a = Homework(
        teacher_id=teacher_1a.id, class_id=cls_1a.id, subject_id=subj_1a.id, academic_year_id=year.id,
        title="Class 1A Homework", due_date=date.today() + timedelta(days=2), status="published",
    )
    db.add(hw_1a)
    db.flush()

    att_dir = Path(upload_dir) / str(hw_1a.id)
    att_dir.mkdir(parents=True, exist_ok=True)
    (att_dir / "class1a.pdf").write_bytes(b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n")
    att_1a = HomeworkAttachment(
        homework_id=hw_1a.id, file_name="class1a.pdf", file_path=f"{hw_1a.id}/class1a.pdf",
        file_size=64, mime_type="application/pdf", scan_status="clean",
    )
    db.add(att_1a)
    db.add(HomeworkCompletion(
        homework_id=hw_1a.id, student_id=stu_1a.id, completed_by_user_id=parent_1a.id,
        ip_address="203.0.113.77",
    ))
    db.commit()

    ids = {
        "year_id": year.id,
        "cls_1a_id": cls_1a.id,
        "cls_1b_id": cls_1b.id,
        "stu_1a_id": stu_1a.id,
        "stu_1b_id": stu_1b.id,
        "enr_1a_id": enr_1a.id,
        "enr_1b_id": enr_1b.id,
        "hw_1a_id": hw_1a.id,
        "att_1a_id": att_1a.id,
    }
    db.close()

    with TestClient(app) as client:
        yield client, ids

    file_storage_service.base_dir = previous_base_dir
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


def test_enrollments_list_and_lookup_are_scoped_for_teachers(sec03_env):
    client, ids = sec03_env
    admin_hdrs = _login(client, "sec03-admin@test.com")
    t1a_hdrs = _login(client, "sec03-t1a@test.com")

    admin_res = client.get("/api/v1/enrollments/", headers=admin_hdrs)
    assert admin_res.status_code == 200
    assert {e["student_id"] for e in admin_res.json()} == {ids["stu_1a_id"], ids["stu_1b_id"]}

    t1a_res = client.get("/api/v1/enrollments/", headers=t1a_hdrs)
    assert t1a_res.status_code == 200
    returned_stu_ids = {e["student_id"] for e in t1a_res.json()}
    assert returned_stu_ids == {ids["stu_1a_id"]}, f"Teacher 1A saw cross-class enrollments: {returned_stu_ids}"

    assert client.get(f"/api/v1/enrollments/?class_id={ids['cls_1b_id']}", headers=t1a_hdrs).status_code == 403
    assert client.get(f"/api/v1/enrollments/{ids['enr_1b_id']}", headers=t1a_hdrs).status_code == 403
    assert client.get(f"/api/v1/enrollments/student/{ids['stu_1b_id']}", headers=t1a_hdrs).status_code == 403
    assert client.get(
        f"/api/v1/enrollments/class/{ids['cls_1b_id']}/roll-list",
        params={"academic_year_id": ids["year_id"]},
        headers=t1a_hdrs,
    ).status_code == 403


def test_homework_detail_completions_and_attachment_enforce_acl(sec03_env):
    client, ids = sec03_env
    admin_hdrs = _login(client, "sec03-admin@test.com")
    t1a_hdrs = _login(client, "sec03-t1a@test.com")
    t1b_hdrs = _login(client, "sec03-t1b@test.com")
    p1a_hdrs = _login(client, "sec03-p1a@test.com")
    p1b_hdrs = _login(client, "sec03-p1b@test.com")

    # Authorized reads -> 200
    assert client.get(f"/api/v1/homework/{ids['hw_1a_id']}", headers=admin_hdrs).status_code == 200
    assert client.get(f"/api/v1/homework/{ids['hw_1a_id']}", headers=t1a_hdrs).status_code == 200
    assert client.get(f"/api/v1/homework/{ids['hw_1a_id']}", headers=p1a_hdrs).status_code == 200
    assert client.get(f"/api/v1/homework/attachments/{ids['att_1a_id']}/download", headers=p1a_hdrs).status_code == 200

    # Cross-class teacher & unlinked parent -> 403
    assert client.get(f"/api/v1/homework/{ids['hw_1a_id']}", headers=t1b_hdrs).status_code == 403
    assert client.get(f"/api/v1/homework/{ids['hw_1a_id']}", headers=p1b_hdrs).status_code == 403
    assert client.get(f"/api/v1/homework/{ids['hw_1a_id']}/completions", headers=t1b_hdrs).status_code == 403
    assert client.get(f"/api/v1/homework/attachments/{ids['att_1a_id']}/download", headers=t1b_hdrs).status_code == 403
    assert client.get(f"/api/v1/homework/attachments/{ids['att_1a_id']}/download", headers=p1b_hdrs).status_code == 403


def test_homework_completion_ip_address_hidden_for_non_admins(sec03_env):
    client, ids = sec03_env
    admin_hdrs = _login(client, "sec03-admin@test.com")
    t1a_hdrs = _login(client, "sec03-t1a@test.com")
    p1a_hdrs = _login(client, "sec03-p1a@test.com")

    admin_comp = client.get(f"/api/v1/homework/{ids['hw_1a_id']}/completions", headers=admin_hdrs)
    assert admin_comp.status_code == 200
    assert admin_comp.json()["completions"][0]["ip_address"] == "203.0.113.77"

    teacher_comp = client.get(f"/api/v1/homework/{ids['hw_1a_id']}/completions", headers=t1a_hdrs)
    assert teacher_comp.status_code == 200
    for item in teacher_comp.json()["completions"]:
        assert item.get("ip_address") is None and "ip_address" not in item, (
            f"Teacher completions response must not leak parent ip_address: {item}"
        )

    portal_hw = client.get("/api/v1/portal/me/homework", headers=p1a_hdrs)
    assert portal_hw.status_code == 200
    for hw in portal_hw.json():
        my_comp = hw.get("my_completion")
        if my_comp:
            assert my_comp.get("ip_address") is None and "ip_address" not in my_comp, (
                f"Portal completion must not expose ip_address: {my_comp}"
            )
