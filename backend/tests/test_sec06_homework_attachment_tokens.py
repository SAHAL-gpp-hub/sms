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
    Student,
    StudentStatusEnum,
    Subject,
    TeacherClassAssignment,
    User,
)
from app.services.file_storage_service import file_storage_service


SQLALCHEMY_TEST_URL = "sqlite:///./test_sec06_homework_att.db"
engine = create_engine(SQLALCHEMY_TEST_URL, connect_args={"check_same_thread": False})
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def _override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture(scope="module", autouse=True)
def setup_database(tmp_path_factory):
    previous_override = app.dependency_overrides.get(get_db)
    previous_base_dir = file_storage_service.base_dir
    upload_dir = tmp_path_factory.mktemp("hw_sec06_uploads")
    file_storage_service.base_dir = Path(upload_dir)
    app.dependency_overrides[get_db] = _override_get_db
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)

    db = TestingSessionLocal()
    year = AcademicYear(label="2026-27", start_date=date(2026, 6, 1), end_date=date(2027, 3, 31), is_current=True)
    db.add(year)
    db.flush()
    cls_a = Class(name="5", division="A", academic_year_id=year.id)
    cls_b = Class(name="6", division="A", academic_year_id=year.id)
    db.add_all([cls_a, cls_b])
    db.flush()
    subj = Subject(name="Mathematics", code="M5", class_id=cls_a.id)
    db.add(subj)
    db.flush()

    teacher_a = User(name="Teacher A", email="sec06-ta@test.com", password_hash=get_password_hash("TeacherPass123!"), role="teacher", is_active=True)
    parent_a = User(name="Parent A", email="sec06-pa@test.com", password_hash=get_password_hash("ParentPass123!"), role="parent", is_active=True)
    parent_b = User(name="Parent B", email="sec06-pb@test.com", password_hash=get_password_hash("ParentPass123!"), role="parent", is_active=True)
    db.add_all([teacher_a, parent_a, parent_b])
    db.flush()

    db.add(TeacherClassAssignment(teacher_id=teacher_a.id, class_id=cls_a.id, academic_year_id=year.id, subject_id=subj.id))
    stu_a = Student(
        student_id="SMS-SEC06-A", name_en="Child A", name_gu="એ", dob=date(2015, 1, 1),
        gender=GenderEnum.F, class_id=cls_a.id, father_name="PA", contact="9876540001",
        admission_date=date(2026, 6, 1), academic_year_id=year.id, status=StudentStatusEnum.Active, parent_user_id=parent_a.id,
    )
    stu_b = Student(
        student_id="SMS-SEC06-B", name_en="Child B", name_gu="બી", dob=date(2014, 1, 1),
        gender=GenderEnum.M, class_id=cls_b.id, father_name="PB", contact="9876540002",
        admission_date=date(2026, 6, 1), academic_year_id=year.id, status=StudentStatusEnum.Active, parent_user_id=parent_b.id,
    )
    db.add_all([stu_a, stu_b])
    db.flush()
    db.add_all([
        Enrollment(student_id=stu_a.id, class_id=cls_a.id, academic_year_id=year.id, status=EnrollmentStatusEnum.active),
        Enrollment(student_id=stu_b.id, class_id=cls_b.id, academic_year_id=year.id, status=EnrollmentStatusEnum.active),
    ])
    hw1 = Homework(
        teacher_id=teacher_a.id, class_id=cls_a.id, subject_id=subj.id, academic_year_id=year.id,
        title="Worksheet 1", due_date=date.today() + timedelta(days=3), status="published",
    )
    db.add(hw1)
    db.flush()

    att1_dir = Path(upload_dir) / str(hw1.id)
    att1_dir.mkdir(parents=True, exist_ok=True)
    (att1_dir / "sample1.pdf").write_bytes(b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n")
    (att1_dir / "sample2.pdf").write_bytes(b"%PDF-1.4\n2 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n")

    att1 = HomeworkAttachment(
        homework_id=hw1.id, file_name="worksheet1.pdf", file_path=f"{hw1.id}/sample1.pdf",
        file_size=64, mime_type="application/pdf", scan_status="clean",
    )
    att2 = HomeworkAttachment(
        homework_id=hw1.id, file_name="worksheet2.pdf", file_path=f"{hw1.id}/sample2.pdf",
        file_size=64, mime_type="application/pdf", scan_status="clean",
    )
    db.add_all([att1, att2])
    db.commit()
    db.close()

    yield

    file_storage_service.base_dir = previous_base_dir
    Base.metadata.drop_all(bind=engine)
    if previous_override is None:
        app.dependency_overrides.pop(get_db, None)
    else:
        app.dependency_overrides[get_db] = previous_override
    engine.dispose()


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


def _login(client: TestClient, email: str, password: str) -> str:
    res = client.post("/api/v1/auth/login", data={"username": email, "password": password})
    assert res.status_code == 200, res.text
    return res.json()["access_token"]


def test_full_jwt_in_attachment_query_param_is_rejected(client: TestClient):
    teacher_jwt = _login(client, "sec06-ta@test.com", "TeacherPass123!")
    res = client.get(f"/api/v1/homework/attachments/1/download?token={teacher_jwt}")
    assert res.status_code in (401, 403), (
        f"Full access JWT should NOT be accepted in ?token= URL query parameter, got {res.status_code}"
    )


def test_attachment_download_via_auth_header_and_single_resource_token(client: TestClient):
    parent_a_jwt = _login(client, "sec06-pa@test.com", "ParentPass123!")
    parent_b_jwt = _login(client, "sec06-pb@test.com", "ParentPass123!")

    # Authorization-header blob fetch works for enrolled parent
    hdr_res = client.get(
        "/api/v1/homework/attachments/1/download",
        headers={"Authorization": f"Bearer {parent_a_jwt}"},
    )
    assert hdr_res.status_code == 200, hdr_res.text
    assert hdr_res.content.startswith(b"%PDF")

    # Unrelated parent cannot access another class's attachment
    unauth_hdr = client.get(
        "/api/v1/homework/attachments/1/download",
        headers={"Authorization": f"Bearer {parent_b_jwt}"},
    )
    assert unauth_hdr.status_code == 403

    # Scoped single-resource token works ONLY for attachment 1 (not attachment 2)
    tok_res = client.get(
        "/api/v1/homework/attachments/1/token",
        headers={"Authorization": f"Bearer {parent_a_jwt}"},
    )
    assert tok_res.status_code == 200, tok_res.text
    scoped_token = tok_res.json()["token"]
    assert scoped_token != parent_a_jwt

    dl_ok = client.get(f"/api/v1/homework/attachments/1/download?token={scoped_token}")
    assert dl_ok.status_code == 200

    dl_wrong_resource = client.get(f"/api/v1/homework/attachments/2/download?token={scoped_token}")
    assert dl_wrong_resource.status_code == 403
