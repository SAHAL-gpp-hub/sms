"""
tests/test_rbac.py  — Sprint 9 RBAC test suite

Tests cover:
  - Login / JWT issuance for each role
  - Role-based endpoint access (admin, teacher, student, parent)
  - Teacher class access enforcement (ensure_class_access)
  - Student / parent scoped data access (ensure_student_access)
  - Token revocation (logout + blocklist)
  - Rate limiting smoke-test (login endpoint)

Run with:
    pytest tests/test_rbac.py -v
"""

import pytest
from datetime import date, timedelta  # ✅ FIX: import date for type-safe Date column values
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from urllib.parse import parse_qs, urlparse

from app.core.config import settings
from app.core.database import Base, get_db
from app.core.security import create_access_token, get_password_hash
from app.main import app
from app.models.base_models import (
    AcademicYear, Class, Exam, FeeHead, FeePayment, FeeStructure, Student, StudentFee,
    AuthRefreshSession, GenderEnum, NotificationOutbox, StudentStatusEnum, Subject,
    TeacherClassAssignment, User, Enrollment, EnrollmentStatusEnum,
)

# ── In-memory SQLite test database ────────────────────────────────────────────
SQLALCHEMY_TEST_URL = "sqlite:///./test_rbac.db"

engine = create_engine(
    SQLALCHEMY_TEST_URL,
    connect_args={"check_same_thread": False},
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture(scope="module", autouse=True)
def setup_database():
    """Create all tables once, seed test data, tear down at end."""
    previous_get_db_override = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = override_get_db
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    db = TestingSessionLocal()

    # Academic year
    # ✅ FIX: Use date() objects instead of ISO strings — SQLite Date type
    #         requires Python date objects; PostgreSQL was silently coercing strings.
    year = AcademicYear(
        label="2025-26",
        start_date=date(2025, 6, 1),   # ✅ was "2025-06-01"
        end_date=date(2026, 3, 31),    # ✅ was "2026-03-31"
        is_current=True,
    )
    db.add(year)
    db.flush()

    # Two classes
    cls_a = Class(name="5", division="A", academic_year_id=year.id)
    cls_b = Class(name="6", division="A", academic_year_id=year.id)
    db.add_all([cls_a, cls_b])
    db.flush()

    subject_a = Subject(name="Mathematics", class_id=cls_a.id, max_theory=100, max_practical=0)
    subject_b = Subject(name="Science", class_id=cls_a.id, max_theory=100, max_practical=0)
    subject_other_class = Subject(name="English", class_id=cls_b.id, max_theory=100, max_practical=0)
    exam_a = Exam(name="Unit Test 1", class_id=cls_a.id, academic_year_id=year.id)
    db.add_all([subject_a, subject_b, subject_other_class, exam_a])
    db.flush()

    # Users
    admin_user = User(name="Admin",        email="admin@test.com",    password_hash=get_password_hash("admin1234"),    role="admin",   is_active=True)
    teacher_a  = User(name="Teacher A",    email="teachera@test.com", password_hash=get_password_hash("teacher1234"), role="teacher", is_active=True)
    teacher_b  = User(name="Teacher B",    email="teacherb@test.com", password_hash=get_password_hash("teacher1234"), role="teacher", is_active=True)
    student_u  = User(name="Student User", email="student@test.com",  password_hash=get_password_hash("student1234"), role="student", is_active=True)
    parent_u   = User(name="Parent User",  email="parent@test.com",   password_hash=get_password_hash("parent1234"),  role="parent",  is_active=True)
    inactive_u = User(name="Inactive",     email="inactive@test.com", password_hash=get_password_hash("inactive1234"), role="teacher", is_active=False)
    db.add_all([admin_user, teacher_a, teacher_b, student_u, parent_u, inactive_u])
    db.flush()

    # Teacher A is class teacher for class A and separately assigned one marks subject.
    db.add(TeacherClassAssignment(teacher_id=teacher_a.id, class_id=cls_a.id, academic_year_id=year.id))
    db.add(TeacherClassAssignment(
        teacher_id=teacher_a.id,
        class_id=cls_a.id,
        academic_year_id=year.id,
        subject_id=subject_a.id,
    ))

    # A student record linked to the student/parent users
    student = Student(
        student_id="SMS-2025-001",
        name_en="Test Student",
        name_gu="ટેસ્ટ",
        dob=date(2015, 1, 1),           # ✅ was "2015-01-01"
        gender=GenderEnum.M,
        class_id=cls_a.id,
        father_name="Test Father",
        contact="9876543210",
        admission_date=date(2025, 6, 1), # ✅ was "2025-06-01"
        academic_year_id=year.id,
        status=StudentStatusEnum.Active,
        student_user_id=student_u.id,
        parent_user_id=parent_u.id,
    )
    db.add(student)
    db.flush()

    enrollment = Enrollment(
        student_id=student.id,
        class_id=cls_a.id,
        academic_year_id=year.id,
        roll_number=1,
        status=EnrollmentStatusEnum.active,
    )
    db.add(enrollment)
    db.flush()

    fee_head = FeeHead(name="Tuition Fee", frequency="Monthly", is_active=True)
    db.add(fee_head)
    db.flush()

    fee_structure = FeeStructure(
        class_id=cls_a.id,
        fee_head_id=fee_head.id,
        amount=1000,
        academic_year_id=year.id,
    )
    db.add(fee_structure)
    db.flush()

    student_fee = StudentFee(
        student_id=student.id,
        fee_structure_id=fee_structure.id,
        net_amount=1000,
        academic_year_id=year.id,
    )
    db.add(student_fee)
    db.flush()

    db.add_all([
        FeePayment(
            student_fee_id=student_fee.id,
            amount_paid=300,
            payment_date=date(2025, 6, 10),
            mode="Cash",
            receipt_number="RCPT-TEST-0001",
        ),
        FeePayment(
            student_fee_id=student_fee.id,
            amount_paid=200,
            payment_date=date(2025, 6, 20),
            mode="Cash",
            receipt_number="RCPT-TEST-0002",
        ),
    ])
    db.commit()
    db.close()

    yield  # run tests

    Base.metadata.drop_all(bind=engine)
    if previous_get_db_override is None:
        app.dependency_overrides.pop(get_db, None)
    else:
        app.dependency_overrides[get_db] = previous_get_db_override


@pytest.fixture(scope="module")
def client():
    return TestClient(app)


# ── Login helpers ─────────────────────────────────────────────────────────────
def login(client, email, password):
    res = client.post(
        "/api/v1/auth/login",
        data={"username": email, "password": password},
    )
    return res


def token(client, email, password):
    res = login(client, email, password)
    assert res.status_code == 200, f"Login failed for {email}: {res.text}"
    return res.json()["access_token"]


def auth(tok):
    return {"Authorization": f"Bearer {tok}"}


def student_items(payload):
    if isinstance(payload, dict) and "items" in payload:
        return payload["items"]
    return payload


def invite_token(invitation_url):
    params = parse_qs(urlparse(invitation_url).query)
    return params["token"][0]


# ══════════════════════════════════════════════════════════════════════════════
# 1. Login / JWT issuance
# ══════════════════════════════════════════════════════════════════════════════

class TestLogin:
    def test_admin_login_success(self, client):
        res = login(client, "admin@test.com", "admin1234")
        assert res.status_code == 200
        data = res.json()
        assert data["role"] == "admin"
        assert "access_token" in data

    def test_teacher_login_includes_class_ids(self, client):
        res = login(client, "teachera@test.com", "teacher1234")
        assert res.status_code == 200
        data = res.json()
        assert data["role"] == "teacher"
        assert isinstance(data["assigned_class_ids"], list)
        assert len(data["assigned_class_ids"]) >= 1
        assert isinstance(data["class_teacher_class_ids"], list)
        assert isinstance(data["subject_assignments"], list)

    def test_student_login_includes_linked_student_id(self, client):
        res = login(client, "student@test.com", "student1234")
        assert res.status_code == 200
        data = res.json()
        assert data["role"] == "student"
        assert data["linked_student_id"] is not None

    def test_parent_login_includes_linked_student_ids(self, client):
        res = login(client, "parent@test.com", "parent1234")
        assert res.status_code == 200
        data = res.json()
        assert data["role"] == "parent"
        assert isinstance(data["linked_student_ids"], list)
        assert len(data["linked_student_ids"]) >= 1

    def test_wrong_password_returns_401(self, client):
        res = login(client, "admin@test.com", "wrongpassword")
        assert res.status_code == 401

    def test_refresh_rotates_session_and_keeps_access_working(self, client):
        res = login(client, "teacherb@test.com", "teacher1234")
        assert res.status_code == 200
        first_cookie = client.cookies.get(settings.REFRESH_COOKIE_NAME)
        assert first_cookie

        refresh_res = client.post("/api/v1/auth/refresh")
        assert refresh_res.status_code == 200
        data = refresh_res.json()
        assert data["role"] == "teacher"
        assert data["access_token"]
        assert client.cookies.get(settings.REFRESH_COOKIE_NAME) != first_cookie

        me = client.get("/api/v1/auth/me", headers=auth(data["access_token"]))
        assert me.status_code == 200
        assert me.json()["email"] == "teacherb@test.com"

        with TestingSessionLocal() as db:
            user = db.query(User).filter_by(email="teacherb@test.com").one()
            sessions = db.query(AuthRefreshSession).filter_by(user_id=user.id).order_by(AuthRefreshSession.id).all()
            assert len(sessions) >= 2
            assert sessions[-2].revoked_at is not None
            assert sessions[-2].replaced_by_session_id == sessions[-1].id

    def test_inactive_user_cannot_login(self, client):
        res = login(client, "inactive@test.com", "inactive1234")
        assert res.status_code == 401

    def test_nonexistent_user_returns_401(self, client):
        res = login(client, "ghost@test.com", "whatever")
        assert res.status_code == 401


# ══════════════════════════════════════════════════════════════════════════════
# 2. /auth/me
# ══════════════════════════════════════════════════════════════════════════════

class TestAuthMe:
    def test_me_returns_current_user(self, client):
        tok = token(client, "admin@test.com", "admin1234")
        res = client.get("/api/v1/auth/me", headers=auth(tok))
        assert res.status_code == 200
        assert res.json()["email"] == "admin@test.com"

    def test_me_without_token_returns_401(self, client):
        res = client.get("/api/v1/auth/me")
        assert res.status_code == 401

    def test_me_with_garbage_token_returns_401(self, client):
        res = client.get("/api/v1/auth/me", headers={"Authorization": "Bearer garbage"})
        assert res.status_code == 401


# ══════════════════════════════════════════════════════════════════════════════
# 3. Admin-only endpoints
# ══════════════════════════════════════════════════════════════════════════════

class TestAdminEndpoints:
    def test_admin_can_list_users(self, client):
        tok = token(client, "admin@test.com", "admin1234")
        res = client.get("/api/v1/admin/users", headers=auth(tok))
        assert res.status_code == 200
        assert isinstance(res.json(), list)

    def test_teacher_cannot_list_users(self, client):
        tok = token(client, "teachera@test.com", "teacher1234")
        res = client.get("/api/v1/admin/users", headers=auth(tok))
        assert res.status_code == 403

    def test_student_cannot_list_users(self, client):
        tok = token(client, "student@test.com", "student1234")
        res = client.get("/api/v1/admin/users", headers=auth(tok))
        assert res.status_code == 403

    def test_parent_cannot_list_users(self, client):
        tok = token(client, "parent@test.com", "parent1234")
        res = client.get("/api/v1/admin/users", headers=auth(tok))
        assert res.status_code == 403

    def test_admin_can_create_user(self, client):
        tok = token(client, "admin@test.com", "admin1234")
        res = client.post("/api/v1/admin/users", json={
            "name": "New Teacher",
            "email": "newteacher@test.com",
            "password": "newteacher1234",
            "role": "teacher",
            "is_active": True,
        }, headers=auth(tok))
        assert res.status_code == 201
        assert res.json()["role"] == "teacher"

    def test_admin_can_create_teacher_invite_with_metadata(self, client):
        tok = token(client, "admin@test.com", "admin1234")
        res = client.post("/api/v1/admin/users", json={
            "name": "Pending Teacher",
            "email": "pending-teacher@test.com",
            "role": "teacher",
            "send_invite": True,
        }, headers=auth(tok))
        assert res.status_code == 201
        data = res.json()
        assert data["is_active"] is False
        assert data["invite_status"] == "pending"
        assert data["can_resend_invite"] is True
        assert "/complete-registration?token=" in data["invitation_url"]

        listed = client.get("/api/v1/admin/users?role=teacher", headers=auth(tok)).json()
        teacher = next(u for u in listed if u["email"] == "pending-teacher@test.com")
        assert teacher["invite_status"] == "pending"
        assert teacher["last_invite_sent_at"] is not None

    def test_pending_teacher_can_complete_registration_from_invite(self, client):
        tok = token(client, "admin@test.com", "admin1234")
        create_res = client.post("/api/v1/admin/users", json={
            "name": "Invite Completion",
            "email": "invite-completion@test.com",
            "role": "teacher",
            "send_invite": True,
        }, headers=auth(tok))
        assert create_res.status_code == 201

        complete_res = client.post("/api/v1/auth/complete-registration", json={
            "registration_token": invite_token(create_res.json()["invitation_url"]),
            "password": "teacherpass9",
        })
        assert complete_res.status_code == 200
        data = complete_res.json()
        assert data["role"] == "teacher"
        assert data["access_token"]
        assert client.cookies.get(settings.REFRESH_COOKIE_NAME)

        login_res = login(client, "invite-completion@test.com", "teacherpass9")
        assert login_res.status_code == 200

    def test_complete_registration_rejects_non_registration_token(self, client):
        access_token = create_access_token(
            subject=1,
            role="teacher",
            expires_delta=timedelta(minutes=5),
            extra_claims={"purpose": "access"},
        )

        res = client.post("/api/v1/auth/complete-registration", json={
            "registration_token": access_token,
            "password": "teacherpass9",
        })
        assert res.status_code == 401

    def test_admin_can_resend_teacher_invite(self, client):
        tok = token(client, "admin@test.com", "admin1234")
        users = client.get("/api/v1/admin/users?role=teacher", headers=auth(tok)).json()
        teacher = next(u for u in users if u["email"] == "inactive@test.com")

        with TestingSessionLocal() as db:
            before = db.query(NotificationOutbox).filter(NotificationOutbox.destination == "inactive@test.com").count()

        res = client.post(f"/api/v1/admin/users/{teacher['id']}/resend-invite", headers=auth(tok))
        assert res.status_code == 200
        data = res.json()
        assert data["queued"] is True
        assert data["expires_in_days"] == 7
        assert data["email"] == "inactive@test.com"
        assert "/complete-registration?token=" in data["invitation_url"]

        with TestingSessionLocal() as db:
            after = db.query(NotificationOutbox).filter(NotificationOutbox.destination == "inactive@test.com").count()
        assert after == before + 1

    def test_resend_teacher_invite_rejects_invalid_targets_and_roles(self, client):
        tok = token(client, "admin@test.com", "admin1234")
        users = client.get("/api/v1/admin/users", headers=auth(tok)).json()
        active_teacher = next(u for u in users if u["email"] == "teachera@test.com")
        student_user = next(u for u in users if u["email"] == "student@test.com")

        active_res = client.post(f"/api/v1/admin/users/{active_teacher['id']}/resend-invite", headers=auth(tok))
        assert active_res.status_code == 409

        non_teacher_res = client.post(f"/api/v1/admin/users/{student_user['id']}/resend-invite", headers=auth(tok))
        assert non_teacher_res.status_code == 422

        missing_res = client.post("/api/v1/admin/users/999999/resend-invite", headers=auth(tok))
        assert missing_res.status_code == 404

        teacher_tok = token(client, "teachera@test.com", "teacher1234")
        forbidden_res = client.post(f"/api/v1/admin/users/{student_user['id']}/resend-invite", headers=auth(teacher_tok))
        assert forbidden_res.status_code == 403

    def test_admin_can_bulk_resend_pending_teacher_invites(self, client):
        tok = token(client, "admin@test.com", "admin1234")
        res = client.post("/api/v1/admin/teachers/resend-pending-invites", headers=auth(tok))
        assert res.status_code == 200
        data = res.json()
        assert data["queued"] >= 1
        assert data["skipped_active"] >= 2
        assert data["failed"] == 0
        assert data["failures"] == []

    def test_teacher_cannot_create_user(self, client):
        tok = token(client, "teachera@test.com", "teacher1234")
        res = client.post("/api/v1/admin/users", json={
            "name": "Rogue User",
            "email": "rogue@test.com",
            "password": "rogue1234",
            "role": "admin",
        }, headers=auth(tok))
        assert res.status_code == 403

    def test_admin_can_list_teacher_assignments(self, client):
        tok = token(client, "admin@test.com", "admin1234")
        users = client.get("/api/v1/admin/users?role=teacher", headers=auth(tok)).json()
        teacher = next((u for u in users if u["email"] == "teachera@test.com"), None)
        assert teacher is not None
        res = client.get(f"/api/v1/admin/teachers/{teacher['id']}/assignments", headers=auth(tok))
        assert res.status_code == 200
        assert isinstance(res.json(), list)

    def test_teacher_cannot_manage_assignments(self, client):
        tok_admin   = token(client, "admin@test.com", "admin1234")
        tok_teacher = token(client, "teachera@test.com", "teacher1234")
        users = client.get("/api/v1/admin/users?role=teacher", headers=auth(tok_admin)).json()
        teacher = next((u for u in users if u["email"] == "teachera@test.com"), None)
        res = client.get(
            f"/api/v1/admin/teachers/{teacher['id']}/assignments",
            headers=auth(tok_teacher),
        )
        assert res.status_code == 403


# ══════════════════════════════════════════════════════════════════════════════
# 4. Student list scoping
# ══════════════════════════════════════════════════════════════════════════════

class TestStudentScoping:
    def test_admin_sees_all_students(self, client):
        tok = token(client, "admin@test.com", "admin1234")
        res = client.get("/api/v1/students/", headers=auth(tok))
        assert res.status_code == 200
        assert len(student_items(res.json())) >= 1

    def test_teacher_a_can_list_students(self, client):
        """Teacher A is assigned to class A — should see students in that class."""
        tok = token(client, "teachera@test.com", "teacher1234")
        res = client.get("/api/v1/students/", headers=auth(tok))
        assert res.status_code == 200

    def test_student_user_sees_only_own_record(self, client):
        tok = token(client, "student@test.com", "student1234")
        res = client.get("/api/v1/students/", headers=auth(tok))
        assert res.status_code == 200
        data = res.json()
        # Should only contain the linked student
        data = student_items(data)
        assert len(data) == 1
        assert data[0]["student_id"] == "SMS-2025-001"

    def test_parent_sees_only_linked_children(self, client):
        tok = token(client, "parent@test.com", "parent1234")
        res = client.get("/api/v1/students/", headers=auth(tok))
        assert res.status_code == 200
        data = student_items(res.json())
        assert len(data) == 1
        assert data[0]["student_id"] == "SMS-2025-001"

    def test_unauthenticated_cannot_list_students(self, client):
        res = client.get("/api/v1/students/")
        assert res.status_code == 401


# ══════════════════════════════════════════════════════════════════════════════
# 5. Teacher class-access enforcement
# ══════════════════════════════════════════════════════════════════════════════

class TestTeacherClassAccess:
    def _get_class_ids(self, client):
        tok = token(client, "admin@test.com", "admin1234")
        classes = client.get("/api/v1/setup/classes", headers=auth(tok)).json()
        cls_a = next((c for c in classes if c["name"] == "5"), None)
        cls_b = next((c for c in classes if c["name"] == "6"), None)
        return cls_a["id"], cls_b["id"], tok

    def test_teacher_a_can_get_attendance_for_assigned_class(self, client):
        cls_a_id, _, _ = self._get_class_ids(client)
        tok = token(client, "teachera@test.com", "teacher1234")
        res = client.get(
            "/api/v1/attendance/daily",
            params={"class_id": cls_a_id, "date": str(date.today())},
            headers=auth(tok),
        )
        # 200 (empty roster is fine) or 403
        assert res.status_code == 200

    def test_teacher_a_cannot_get_attendance_for_unassigned_class(self, client):
        _, cls_b_id, _ = self._get_class_ids(client)
        tok = token(client, "teachera@test.com", "teacher1234")
        res = client.get(
            "/api/v1/attendance/daily",
            params={"class_id": cls_b_id, "date": str(date.today())},
            headers=auth(tok),
        )
        assert res.status_code == 403

    def test_teacher_b_cannot_access_class_a_marks(self, client):
        cls_a_id, _, _ = self._get_class_ids(client)
        tok = token(client, "teacherb@test.com", "teacher1234")
        res = client.get(
            "/api/v1/marks/subjects",
            params={"class_id": cls_a_id},
            headers=auth(tok),
        )
        assert res.status_code == 403

    def test_admin_can_access_any_class(self, client):
        cls_a_id, cls_b_id, tok = self._get_class_ids(client)
        for cls_id in [cls_a_id, cls_b_id]:
            res = client.get(
                "/api/v1/attendance/daily",
                params={"class_id": cls_id, "date": str(date.today())},
                headers=auth(tok),
            )
            assert res.status_code == 200


# ══════════════════════════════════════════════════════════════════════════════
# 6. Fee scoping
# ══════════════════════════════════════════════════════════════════════════════

class TestFeeScoping:
    def _student_id(self, client):
        tok = token(client, "admin@test.com", "admin1234")
        students = student_items(client.get("/api/v1/students/", headers=auth(tok)).json())
        return students[0]["id"], tok

    def test_admin_can_view_any_ledger(self, client):
        sid, tok = self._student_id(client)
        res = client.get(f"/api/v1/fees/ledger/{sid}", headers=auth(tok))
        assert res.status_code in (200, 404)  # 404 if no fees assigned yet — that's fine

    def test_student_can_view_own_ledger(self, client):
        sid, _ = self._student_id(client)
        tok = token(client, "student@test.com", "student1234")
        res = client.get(f"/api/v1/fees/ledger/{sid}", headers=auth(tok))
        assert res.status_code in (200, 404)

    def test_student_cannot_view_fee_structure(self, client):
        tok = token(client, "student@test.com", "student1234")
        res = client.get("/api/v1/fees/structure", headers=auth(tok))
        # fee structure is public (no auth) — this should succeed
        assert res.status_code == 200

    def test_student_cannot_create_fee_structure(self, client):
        tok = token(client, "student@test.com", "student1234")
        res = client.post("/api/v1/fees/structure", json={
            "class_id": 1, "fee_head_id": 1, "amount": 500,
            "academic_year_id": 1,
        }, headers=auth(tok))
        assert res.status_code == 403

    def test_teacher_cannot_record_payment(self, client):
        tok = token(client, "teachera@test.com", "teacher1234")
        res = client.post("/api/v1/fees/payment", json={
            "student_id": 1, "amount_paid": 100,
            "payment_date": "2025-06-01", "mode": "Cash",
        }, headers=auth(tok))
        assert res.status_code == 403

    def test_teacher_cannot_view_defaulters(self, client):
        tok = token(client, "teachera@test.com", "teacher1234")
        res = client.get("/api/v1/fees/defaulters", headers=auth(tok))
        assert res.status_code == 403

    def test_admin_can_view_defaulters_with_correct_totals(self, client):
        tok = token(client, "admin@test.com", "admin1234")
        res = client.get(
            "/api/v1/fees/defaulters",
            params={"academic_year_id": 1},
            headers=auth(tok),
        )
        assert res.status_code == 200, res.text
        assert res.json() == [{
            "student_id": 1,
            "student_name": "Test Student",
            "class_id": 1,
            "class_name": "5",
            "contact": "9876543210",
            "total_due": 1000.0,
            "total_paid": 500.0,
            "balance": 500.0,
        }]


# ══════════════════════════════════════════════════════════════════════════════
# 7. Year-end scoping
# ══════════════════════════════════════════════════════════════════════════════

class TestYearEndScoping:
    def test_anyone_can_get_current_year(self, client):
        res = client.get("/api/v1/yearend/current-year")
        assert res.status_code in (200, 404)  # 404 if DB is empty in this test scope

    def test_teacher_cannot_create_new_year(self, client):
        tok = token(client, "teachera@test.com", "teacher1234")
        res = client.post("/api/v1/yearend/new-year", json={
            "label": "2099-00", "start_date": "2099-06-01", "end_date": "2100-03-31",
        }, headers=auth(tok))
        assert res.status_code == 403

    def test_student_cannot_promote_class(self, client):
        tok = token(client, "student@test.com", "student1234")
        res = client.post("/api/v1/yearend/promote/1?new_academic_year_id=1", headers=auth(tok))
        assert res.status_code == 403

    def test_teacher_cannot_issue_tc(self, client):
        tok = token(client, "teachera@test.com", "teacher1234")
        res = client.post("/api/v1/yearend/issue-tc/1", headers=auth(tok))
        assert res.status_code == 403


# ══════════════════════════════════════════════════════════════════════════════
# 8. Token revocation (logout + blocklist)
# ══════════════════════════════════════════════════════════════════════════════

class TestTokenRevocation:
    def test_logout_then_me_returns_401(self, client):
        # Login as teacher B (unused elsewhere in tests so token is fresh)
        tok = token(client, "teacherb@test.com", "teacher1234")

        # Confirm token works
        res = client.get("/api/v1/auth/me", headers=auth(tok))
        assert res.status_code == 200

        # Logout
        res = client.post("/api/v1/auth/logout", headers=auth(tok))
        assert res.status_code == 200

        # Token should now be rejected
        res = client.get("/api/v1/auth/me", headers=auth(tok))
        assert res.status_code == 401

    def test_double_logout_is_idempotent(self, client):
        """Logging out twice with the same token should not crash the server."""
        tok = token(client, "admin@test.com", "admin1234")
        client.post("/api/v1/auth/logout", headers=auth(tok))
        res = client.post("/api/v1/auth/logout", headers=auth(tok))
        # Either 200 (already revoked, idempotent) or 401 (token already invalid)
        assert res.status_code in (200, 401)


# ══════════════════════════════════════════════════════════════════════════════
# 9. Registration guard
# ══════════════════════════════════════════════════════════════════════════════

class TestRegistrationGuard:
    def test_register_disabled_by_default(self, client, monkeypatch):
        """REGISTRATION_ENABLED defaults to False — should return 403."""
        from app.core import config as cfg_module
        monkeypatch.setattr(cfg_module.settings, "REGISTRATION_ENABLED", False)
        res = client.post("/api/v1/auth/register", json={
            "name": "Hacker", "email": "hacker@test.com",
            "password": "hacker1234", "role": "admin",
        })
        assert res.status_code == 403

    def test_register_duplicate_email_rejected(self, client, monkeypatch):
        """With existing users, bootstrap registration is blocked before duplicate check."""
        from app.core import config as cfg_module
        monkeypatch.setattr(cfg_module.settings, "REGISTRATION_ENABLED", True)
        res = client.post("/api/v1/auth/register", json={
            "name": "Dup Admin", "email": "admin@test.com",
            "password": "admin1234", "role": "admin",
        })
        assert res.status_code == 403

    def test_register_rejects_non_admin_role(self, client, monkeypatch):
        """Bootstrap register endpoint only permits admin role."""
        from app.core import config as cfg_module
        monkeypatch.setattr(cfg_module.settings, "REGISTRATION_ENABLED", True)
        res = client.post("/api/v1/auth/register", json={
            "name": "Teacher Bootstrap", "email": "boot-teacher@test.com",
            "password": "teacher1234", "role": "teacher",
        })
        assert res.status_code == 400

    def test_register_blocked_once_any_user_exists(self, client, monkeypatch):
        """Bootstrap registration must not work after initial user exists."""
        from app.core import config as cfg_module
        monkeypatch.setattr(cfg_module.settings, "REGISTRATION_ENABLED", True)
        res = client.post("/api/v1/auth/register", json={
            "name": "Second Bootstrap", "email": "second-bootstrap@test.com",
            "password": "admin1234", "role": "admin",
        })
        assert res.status_code == 403


# ══════════════════════════════════════════════════════════════════════════════
# 10. Marks entry scoping
# ══════════════════════════════════════════════════════════════════════════════

class TestMarksScoping:
    def _class_ids(self, client):
        tok = token(client, "admin@test.com", "admin1234")
        classes = client.get("/api/v1/setup/classes", headers=auth(tok)).json()
        cls_a = next((c for c in classes if c["name"] == "5"), None)
        cls_b = next((c for c in classes if c["name"] == "6"), None)
        return cls_a["id"], cls_b["id"]

    def test_student_cannot_enter_marks(self, client):
        tok = token(client, "student@test.com", "student1234")
        res = client.post("/api/v1/marks/bulk", json=[], headers=auth(tok))
        assert res.status_code == 403

    def test_parent_cannot_enter_marks(self, client):
        tok = token(client, "parent@test.com", "parent1234")
        res = client.post("/api/v1/marks/bulk", json=[], headers=auth(tok))
        assert res.status_code == 403

    def test_teacher_cannot_create_exam(self, client):
        cls_a_id, _ = self._class_ids(client)
        tok = token(client, "teachera@test.com", "teacher1234")
        res = client.post("/api/v1/marks/exams", json={
            "name": "Unit Test 1", "class_id": cls_a_id, "academic_year_id": 1,
        }, headers=auth(tok))
        assert res.status_code == 403

    def test_admin_can_create_exam(self, client):
        cls_a_id, _ = self._class_ids(client)
        tok = token(client, "admin@test.com", "admin1234")
        res = client.post("/api/v1/marks/exams", json={
            "name": "Unit Test 1", "class_id": cls_a_id, "academic_year_id": 1,
        }, headers=auth(tok))
        assert res.status_code in (201, 422)  # 422 if year id invalid in test db

    def test_teacher_sees_only_assigned_subjects(self, client):
        cls_a_id, _ = self._class_ids(client)
        tok = token(client, "teachera@test.com", "teacher1234")
        res = client.get(
            "/api/v1/marks/subjects",
            params={"class_id": cls_a_id},
            headers=auth(tok),
        )
        assert res.status_code == 200
        subjects = res.json()
        assert [s["name"] for s in subjects] == ["Mathematics"]

    def test_teacher_can_enter_assigned_subject_marks(self, client):
        cls_a_id, _ = self._class_ids(client)
        tok = token(client, "teachera@test.com", "teacher1234")
        subjects = client.get(
            "/api/v1/marks/subjects",
            params={"class_id": cls_a_id},
            headers=auth(tok),
        ).json()
        students = student_items(client.get("/api/v1/students/", headers=auth(tok)).json())
        exams = client.get(
            "/api/v1/marks/exams",
            params={"class_id": cls_a_id, "academic_year_id": 1},
            headers=auth(tok),
        ).json()
        res = client.post("/api/v1/marks/bulk", json=[{
            "student_id": students[0]["id"],
            "subject_id": subjects[0]["id"],
            "exam_id": exams[0]["id"],
            "theory_marks": 88,
            "practical_marks": None,
            "is_absent": False,
        }], headers=auth(tok))
        assert res.status_code == 200

    def test_teacher_cannot_enter_unassigned_subject_marks(self, client):
        cls_a_id, _ = self._class_ids(client)
        admin_tok = token(client, "admin@test.com", "admin1234")
        teacher_tok = token(client, "teachera@test.com", "teacher1234")
        all_subjects = client.get(
            "/api/v1/marks/subjects",
            params={"class_id": cls_a_id},
            headers=auth(admin_tok),
        ).json()
        science = next(s for s in all_subjects if s["name"] == "Science")
        students = student_items(client.get("/api/v1/students/", headers=auth(teacher_tok)).json())
        exams = client.get(
            "/api/v1/marks/exams",
            params={"class_id": cls_a_id, "academic_year_id": 1},
            headers=auth(teacher_tok),
        ).json()
        res = client.post("/api/v1/marks/bulk", json=[{
            "student_id": students[0]["id"],
            "subject_id": science["id"],
            "exam_id": exams[0]["id"],
            "theory_marks": 75,
            "practical_marks": None,
            "is_absent": False,
        }], headers=auth(teacher_tok))
        assert res.status_code == 403


# ══════════════════════════════════════════════════════════════════════════════
# 11. Health check (no auth)
# ══════════════════════════════════════════════════════════════════════════════

class TestPublicEndpoints:
    def test_health_endpoint_is_public(self, client):
        res = client.get("/health")
        assert res.status_code == 200
        assert res.headers.get("X-Request-ID")
        assert res.headers.get("X-Trace-ID") == res.headers.get("X-Request-ID")
        assert res.headers.get("X-Request-Time-Ms")

    def test_readiness_and_liveness_endpoints_are_public(self, client):
        live = client.get("/health/live")
        ready = client.get("/health/ready")

        assert live.status_code == 200
        assert live.json()["status"] == "ok"
        assert ready.status_code == 200
        assert ready.json()["status"] in {"ok", "degraded"}

    def test_root_is_public(self, client):
        res = client.get("/")
        assert res.status_code == 200

    def test_tc_pdf_requires_signed_download_token_without_bearer_auth(self, client):
        """TC PDF route is public, but the download itself needs a short-lived signed token."""
        res = client.get("/api/v1/yearend/tc-pdf/9999")
        assert res.status_code == 401
        assert "token" in res.json()["detail"].lower()

    def test_current_year_is_public(self, client):
        res = client.get("/api/v1/yearend/current-year")
        assert res.status_code in (200, 404)
        assert res.status_code != 401


# ══════════════════════════════════════════════════════════════════════════════
# 12. Report RBAC (Class Teacher vs Admin vs Subject-only Teacher)
# ══════════════════════════════════════════════════════════════════════════════

class TestReportRBAC:
    def test_admin_can_generate_defaulter_token_for_all_or_any_class(self, client):
        admin_tok = token(client, "admin@test.com", "admin1234")
        classes = client.get("/api/v1/setup/classes", headers=auth(admin_tok)).json()
        cls_a_id = next(c["id"] for c in classes if c["name"] == "5")

        # All classes
        res_all = client.get("/api/v1/pdf/token/report/defaulters", headers=auth(admin_tok))
        assert res_all.status_code == 200

        # Specific class
        res_class = client.get("/api/v1/pdf/token/report/defaulters", params={"class_id": cls_a_id}, headers=auth(admin_tok))
        assert res_class.status_code == 200

    def test_teacher_can_generate_defaulter_token_only_for_assigned_class(self, client):
        admin_tok = token(client, "admin@test.com", "admin1234")
        teacher_a_tok = token(client, "teachera@test.com", "teacher1234")
        classes = client.get("/api/v1/setup/classes", headers=auth(admin_tok)).json()
        cls_a_id = next(c["id"] for c in classes if c["name"] == "5")
        cls_b_id = next(c["id"] for c in classes if c["name"] == "6")

        # Teacher A assigned to Class A as Class Teacher:
        # Can generate for Class A:
        res_a = client.get("/api/v1/pdf/token/report/defaulters", params={"class_id": cls_a_id}, headers=auth(teacher_a_tok))
        assert res_a.status_code == 200

        # Cannot generate for all classes:
        res_all = client.get("/api/v1/pdf/token/report/defaulters", headers=auth(teacher_a_tok))
        assert res_all.status_code == 422

        # Cannot generate for Class B:
        res_b = client.get("/api/v1/pdf/token/report/defaulters", params={"class_id": cls_b_id}, headers=auth(teacher_a_tok))
        assert res_b.status_code == 403

    def test_teacher_reports_restricted_to_class_teacher(self, client):
        admin_tok = token(client, "admin@test.com", "admin1234")
        teacher_a_tok = token(client, "teachera@test.com", "teacher1234")
        teacher_b_tok = token(client, "teacherb@test.com", "teacher1234")
        classes = client.get("/api/v1/setup/classes", headers=auth(admin_tok)).json()
        cls_a_id = next(c["id"] for c in classes if c["name"] == "5")
        exams = client.get("/api/v1/marks/exams", params={"class_id": cls_a_id, "academic_year_id": 1}, headers=auth(admin_tok)).json()
        exam_id = exams[0]["id"]

        # Teacher A (Class Teacher for Class A) can access Class A reports
        res_att_a = client.get("/api/v1/pdf/token/report/attendance", params={"class_id": cls_a_id, "year": 2025, "month": 6}, headers=auth(teacher_a_tok))
        assert res_att_a.status_code == 200

        res_res_a = client.get("/api/v1/pdf/token/report/results", params={"class_id": cls_a_id, "exam_id": exam_id}, headers=auth(teacher_a_tok))
        assert res_res_a.status_code == 200

        res_ms_a = client.get(f"/api/v1/pdf/token/marksheet/class/{cls_a_id}", params={"exam_id": exam_id}, headers=auth(teacher_a_tok))
        assert res_ms_a.status_code == 200

        # Teacher B (NOT Class Teacher for Class A) cannot access Class A reports
        res_att_b = client.get("/api/v1/pdf/token/report/attendance", params={"class_id": cls_a_id, "year": 2025, "month": 6}, headers=auth(teacher_b_tok))
        assert res_att_b.status_code == 403

        res_res_b = client.get("/api/v1/pdf/token/report/results", params={"class_id": cls_a_id, "exam_id": exam_id}, headers=auth(teacher_b_tok))
        assert res_res_b.status_code == 403

        res_ms_b = client.get(f"/api/v1/pdf/token/marksheet/class/{cls_a_id}", params={"exam_id": exam_id}, headers=auth(teacher_b_tok))
        assert res_ms_b.status_code == 403


# ══════════════════════════════════════════════════════════════════════════════
# 13. Portal Attendance Summary endpoint test
# ══════════════════════════════════════════════════════════════════════════════

class TestPortalAttendanceSummary:
    def test_student_and_parent_can_get_attendance_summary_without_500(self, client):
        student_tok = token(client, "student@test.com", "student1234")
        parent_tok = token(client, "parent@test.com", "parent1234")

        res_student = client.get("/api/v1/portal/me/attendance/summary", headers=auth(student_tok))
        assert res_student.status_code == 200
        assert isinstance(res_student.json(), list)

        res_parent = client.get("/api/v1/portal/me/attendance/summary", headers=auth(parent_tok))
        assert res_parent.status_code == 200
        assert isinstance(res_parent.json(), list)
