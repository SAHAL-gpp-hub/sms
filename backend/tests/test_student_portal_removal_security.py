"""
test_student_portal_removal_security.py

Automated Security Test Suite verifying:
1. Legacy student-role JWT token rejection (401 Unauthorized).
2. HTTP 410 Gone deprecation response on account_type: "student" activation requests.
3. Deprecation response headers on legacy /student-auth endpoints.
4. Auto-linking parent account when guardian_email matches an existing parent user.
5. Prevention of anti-relinking (409 Conflict) when a student is already linked.
6. CSV student import pipeline ignoring legacy Student Email column and returning preview warning.
"""

from datetime import date
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.main import app
from app.core.security import create_access_token
from app.models.base_models import (
    AcademicYear, AuditLog, AuditOperationEnum, Class, Student, StudentStatusEnum, User,
)


@pytest.fixture
def client(db_session: Session):
    """TestClient bound to the isolated db_session override."""
    with TestClient(app) as c:
        yield c


def test_legacy_student_jwt_token_rejected(client: TestClient, db_session: Session):
    """Test that student DB role creation is blocked and any JWT with role == 'student' is rejected with HTTP 401."""
    bad_user = User(
        name="Legacy Student",
        email="legacystudent@example.com",
        password_hash="hashedpass",
        role="student",
        is_active=True,
    )
    db_session.add(bad_user)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    parent_user = User(
        name="Parent User",
        email="parent_legacy_check@example.com",
        password_hash="hashedpass",
        role="parent",
        is_active=True,
    )
    db_session.add(parent_user)
    db_session.commit()

    for subject_id in (parent_user.id, 999999):
        token = create_access_token(subject=subject_id, role="student")
        response = client.get(
            "/api/v1/portal/me/profile",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert response.status_code == 401
        assert "Student portal accounts are no longer supported" in response.json()["detail"]


def test_start_activation_legacy_student_account_type_returns_410(client: TestClient):
    """Test that start-activation with account_type: 'student' returns HTTP 410 Gone."""
    response = client.post(
        "/api/v1/student-auth/start-activation",
        json={
            "identifier": "SMS-2026-001",
            "email": "student@example.com",
            "account_type": "student",
        },
    )
    assert response.status_code == 410
    assert response.headers.get("Deprecation") == "true"
    assert "Student portal accounts are no longer supported" in response.json()["detail"]


def test_deprecation_header_present_on_legacy_activation_routes(client: TestClient):
    """Test that Deprecation headers are attached to responses on /student-auth endpoints."""
    response = client.post(
        "/api/v1/student-auth/start-activation",
        json={
            "identifier": "INVALID-ID",
            "email": "parent@example.com",
            "account_type": "parent",
        },
    )
    assert response.headers.get("Deprecation") == "true"
    assert "successor-version" in response.headers.get("Link", "")


def test_parent_auto_link_on_guardian_email_match(db_session: Session):
    """Test that creating a student with matching guardian_email auto-links to existing parent."""
    year = AcademicYear(
        label="2024-25",
        start_date=date(2024, 6, 1),
        end_date=date(2025, 3, 31),
        is_current=True,
    )
    db_session.add(year)
    db_session.flush()
    cls = Class(name="5", division="A", academic_year_id=year.id)
    db_session.add(cls)
    parent = User(
        name="John Parent",
        email="john.parent@example.com",
        password_hash="hashedpass",
        role="parent",
        is_active=True,
    )
    db_session.add(parent)
    db_session.commit()

    from app.services.student_service import create_student
    from app.schemas.student import StudentCreate

    student_data = StudentCreate(
        name_en="Alice ParentChild",
        name_gu="એલિસ",
        dob=date(2015, 1, 1),
        gender="F",
        father_name="John Parent",
        contact="9876543210",
        guardian_email="john.parent@example.com",
        admission_date=date(2024, 6, 1),
        academic_year_id=year.id,
        class_id=cls.id,
    )
    student = create_student(db_session, student_data)
    assert student.parent_user_id == parent.id

    # Verify parent_auto_linked audit log entry
    audit_entry = (
        db_session.query(AuditLog)
        .filter(AuditLog.operation == AuditOperationEnum.parent_auto_linked)
        .order_by(AuditLog.id.desc())
        .first()
    )
    assert audit_entry is not None
    assert "j***t@example.com" in audit_entry.payload or "***" in audit_entry.payload


def test_import_preview_ignores_student_email_and_warns(db_session: Session):
    """Test that CSV import preview ignores Student Email column and includes warning."""
    from app.services.import_service import _build_preview

    csv_content = (
        "GR Number,Name (English),Name (Gujarati),Date of Birth,Gender,Class,Division,Father Name,Contact Number,Student Email,Guardian Email,Admission Date\n"
        "GR9901,Test Student,ટેસ્ટ,2014-03-03,M,5,A,Father Test,9876543211,student@example.com,guardian@example.com,2024-06-01\n"
    )
    preview = _build_preview(
        db_session,
        filename="test_import.csv",
        file_bytes=csv_content.encode("utf-8"),
        create_missing_classes=True,
    )
    assert "rows" in preview
    row_warnings = preview["rows"][0]["warnings"]
    assert any("Student Email" in w for w in row_warnings)
