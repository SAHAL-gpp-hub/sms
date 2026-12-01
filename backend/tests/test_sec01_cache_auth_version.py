from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.database import Base, get_db
from app.core.redis_client import redis_client
from app.core.security import create_access_token, get_password_hash
from app.main import app
from app.models.base_models import (
    AcademicYear,
    Class,
    GenderEnum,
    Student,
    StudentStatusEnum,
    TeacherClassAssignment,
    User,
)


SQLALCHEMY_TEST_URL = "sqlite:///./test_sec01_cache_auth.db"
engine = create_engine(SQLALCHEMY_TEST_URL, connect_args={"check_same_thread": False})
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def _override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture(scope="module", autouse=True)
def setup_database():
    previous_override = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = _override_get_db
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)

    db = TestingSessionLocal()
    year = AcademicYear(label="2026-27", start_date=date(2026, 6, 1), end_date=date(2027, 3, 31), is_current=True)
    db.add(year)
    db.flush()
    cls = Class(name="5", division="A", academic_year_id=year.id)
    db.add(cls)
    db.flush()

    admin = User(name="Admin", email="sec01-admin@test.com", password_hash=get_password_hash("AdminPass123!"), role="admin", is_active=True)
    teacher = User(name="Demote Teacher", email="sec01-teacher@test.com", password_hash=get_password_hash("TeacherPass123!"), role="teacher", is_active=True)
    parent = User(name="Parent Cache", email="sec01-parent@test.com", password_hash=get_password_hash("ParentPass123!"), role="parent", is_active=True)
    db.add_all([admin, teacher, parent])
    db.flush()

    db.add(TeacherClassAssignment(teacher_id=teacher.id, class_id=cls.id, academic_year_id=year.id))
    student = Student(
        student_id="SMS-SEC01-001",
        name_en="Cache Child",
        name_gu="કેશ",
        dob=date(2016, 1, 1),
        gender=GenderEnum.M,
        class_id=cls.id,
        father_name="Parent Cache",
        contact="9876500111",
        guardian_email="sec01-parent@test.com",
        admission_date=date(2026, 6, 1),
        academic_year_id=year.id,
        status=StudentStatusEnum.Active,
    )
    db.add(student)
    db.commit()
    db.close()

    yield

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


def _auth(tok: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {tok}"}


def test_demote_user_role_revokes_old_privileges_immediately(client: TestClient):
    teacher_token = _login(client, "sec01-teacher@test.com", "TeacherPass123!")
    # Populate cu:{teacher.id} cache
    me_before = client.get("/api/v1/auth/me", headers=_auth(teacher_token))
    assert me_before.status_code == 200
    assert me_before.json()["role"] == "teacher"
    teacher_id = me_before.json()["id"]

    # Admin demotes teacher -> parent
    admin_token = _login(client, "sec01-admin@test.com", "AdminPass123!")
    demote_res = client.put(
        f"/api/v1/admin/users/{teacher_id}",
        json={"role": "parent"},
        headers=_auth(admin_token),
    )
    assert demote_res.status_code == 200, demote_res.text

    # Cache entry cu:{teacher_id} must be invalidated (not left stale as teacher)
    assert redis_client.get(f"cu:{teacher_id}") is None

    # Old teacher token must lose teacher access immediately (401 on bumped auth_version)
    att_res = client.get(
        "/api/v1/attendance/daily",
        params={"class_id": 1, "date": str(date.today())},
        headers=_auth(teacher_token),
    )
    assert att_res.status_code == 401, f"Expected old teacher token rejected (401), got {att_res.status_code}"

    # Newly issued token reflects demoted 'parent' role and is 403 on teacher endpoint
    new_token = _login(client, "sec01-teacher@test.com", "TeacherPass123!")
    assert client.get("/api/v1/auth/me", headers=_auth(new_token)).json()["role"] == "parent"
    att_new = client.get(
        "/api/v1/attendance/daily",
        params={"class_id": 1, "date": str(date.today())},
        headers=_auth(new_token),
    )
    assert att_new.status_code == 403


def test_mismatched_jwt_role_and_stale_cache_rejected(client: TestClient):
    parent_token = _login(client, "sec01-parent@test.com", "ParentPass123!")
    me_res = client.get("/api/v1/auth/me", headers=_auth(parent_token))
    assert me_res.status_code == 200
    parent_id = me_res.json()["id"]
    # Cache is now warm for parent_id with role="parent"
    assert redis_client.get(f"cu:{parent_id}") is not None

    # A token with mismatched role="admin" for the same user_id must be rejected even with warm cache
    forged_role_token = create_access_token(
        subject=parent_id,
        role="admin",
        extra_claims={"av": 1},
    )
    res = client.get("/api/v1/auth/me", headers=_auth(forged_role_token))
    assert res.status_code == 401


def test_cache_invalidated_on_link_change_and_password_change_and_login(client: TestClient):
    parent_token = _login(client, "sec01-parent@test.com", "ParentPass123!")
    me1 = client.get("/api/v1/auth/me", headers=_auth(parent_token))
    assert me1.status_code == 200
    parent_id = me1.json()["id"]
    assert me1.json()["linked_student_ids"] == []
    assert redis_client.get(f"cu:{parent_id}") is not None

    # Admin links student to parent -> cu:{parent_id} cache must be invalidated immediately
    admin_token = _login(client, "sec01-admin@test.com", "AdminPass123!")
    link_res = client.post(
        "/api/v1/admin/portal/link-student",
        json={"user_id": parent_id, "student_id": 1, "role": "parent"},
        headers=_auth(admin_token),
    )
    assert link_res.status_code == 200, link_res.text
    assert redis_client.get(f"cu:{parent_id}") is None

    me2 = client.get("/api/v1/auth/me", headers=_auth(parent_token))
    assert me2.status_code == 200
    assert me2.json()["linked_student_ids"] == [1]

    # Unlinking parent from student also invalidates cache immediately
    unlink_res = client.post(
        "/api/v1/admin/students/1/unlink-parent",
        json={"reason": "cache invalidation verification"},
        headers=_auth(admin_token),
    )
    assert unlink_res.status_code == 200, unlink_res.text
    assert redis_client.get(f"cu:{parent_id}") is None
    assert client.get("/api/v1/auth/me", headers=_auth(parent_token)).json()["linked_student_ids"] == []

    # Admin password change invalidates cache AND rejects pre-change token via auth_version
    pw_res = client.post(
        f"/api/v1/admin/users/{parent_id}/reset-password",
        json={"new_password": "NewParentPass456!"},
        headers=_auth(admin_token),
    )
    assert pw_res.status_code == 200, pw_res.text
    assert redis_client.get(f"cu:{parent_id}") is None
    assert client.get("/api/v1/auth/me", headers=_auth(parent_token)).status_code == 401

    # Login invalidates cache before issuing new session
    parent_token_2 = _login(client, "sec01-parent@test.com", "NewParentPass456!")
    assert client.get("/api/v1/auth/me", headers=_auth(parent_token_2)).status_code == 200
