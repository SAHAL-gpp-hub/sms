from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.core.database import Base, get_db
from app.core.security import get_password_hash
from app.main import app
from app.models.base_models import (
    AcademicYear,
    Class,
    Enrollment,
    EnrollmentStatusEnum,
    Exam,
    ExamSubjectConfig,
    FeeHead,
    FeeStructure,
    GenderEnum,
    Homework,
    HomeworkAttachment,
    HomeworkCompletion,
    Student,
    StudentFee,
    StudentStatusEnum,
    Subject,
    TeacherClassAssignment,
    User,
)
from app.services.file_storage_service import file_storage_service


@pytest.fixture(scope="module")
def rbac_matrix_env(tmp_path_factory):
    db_file = tmp_path_factory.mktemp("rbac_matrix_db") / "rbac_matrix.db"
    upload_dir = tmp_path_factory.mktemp("rbac_matrix_uploads")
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

    subj_math = Subject(name="Math", code="M1", class_id=cls_1a.id)
    subj_sci = Subject(name="Science", code="S1", class_id=cls_1a.id)
    subj_1b = Subject(name="Hindi", code="H1", class_id=cls_1b.id)
    db.add_all([subj_math, subj_sci, subj_1b])
    db.flush()

    exam = Exam(
        name="Midterm",
        class_id=cls_1a.id,
        academic_year_id=year.id,
    )
    db.add(exam)
    db.flush()
    db.add_all([
        ExamSubjectConfig(exam_id=exam.id, subject_id=subj_math.id, max_theory=100, max_practical=0),
        ExamSubjectConfig(exam_id=exam.id, subject_id=subj_sci.id, max_theory=100, max_practical=0),
    ])

    users = {
        "admin": User(name="Admin", email="mtx-admin@test.com", password_hash=get_password_hash("Pass123!"), role="admin", is_active=True),
        "class_teacher": User(name="Class Teacher 1A", email="mtx-ct@test.com", password_hash=get_password_hash("Pass123!"), role="teacher", is_active=True),
        "subject_teacher": User(name="Subject Teacher Math", email="mtx-st@test.com", password_hash=get_password_hash("Pass123!"), role="teacher", is_active=True),
        "other_teacher": User(name="Class Teacher 1B", email="mtx-ot@test.com", password_hash=get_password_hash("Pass123!"), role="teacher", is_active=True),
        "linked_parent": User(name="Parent 1A", email="mtx-lp@test.com", password_hash=get_password_hash("Pass123!"), role="parent", is_active=True),
        "unlinked_parent": User(name="Parent 1B", email="mtx-up@test.com", password_hash=get_password_hash("Pass123!"), role="parent", is_active=True),
    }
    db.add_all(users.values())
    db.flush()

    db.add_all([
        TeacherClassAssignment(teacher_id=users["class_teacher"].id, class_id=cls_1a.id, academic_year_id=year.id, subject_id=None),
        TeacherClassAssignment(teacher_id=users["subject_teacher"].id, class_id=cls_1a.id, academic_year_id=year.id, subject_id=subj_math.id),
        TeacherClassAssignment(teacher_id=users["other_teacher"].id, class_id=cls_1b.id, academic_year_id=year.id, subject_id=None),
    ])

    stu_1a = Student(
        student_id="SMS-MTX-1A", name_en="Matrix Child A", name_gu="એ", dob=date(2018, 1, 1),
        gender=GenderEnum.M, class_id=cls_1a.id, father_name="FA", contact="9876541001",
        admission_date=date(2026, 6, 1), academic_year_id=year.id, status=StudentStatusEnum.Active,
        parent_user_id=users["linked_parent"].id,
    )
    stu_1b = Student(
        student_id="SMS-MTX-1B", name_en="Matrix Child B", name_gu="બી", dob=date(2018, 2, 1),
        gender=GenderEnum.F, class_id=cls_1b.id, father_name="FB", contact="9876541002",
        admission_date=date(2026, 6, 1), academic_year_id=year.id, status=StudentStatusEnum.Active,
        parent_user_id=users["unlinked_parent"].id,
    )
    db.add_all([stu_1a, stu_1b])
    db.flush()

    enr_1a = Enrollment(student_id=stu_1a.id, class_id=cls_1a.id, academic_year_id=year.id, status=EnrollmentStatusEnum.active)
    enr_1b = Enrollment(student_id=stu_1b.id, class_id=cls_1b.id, academic_year_id=year.id, status=EnrollmentStatusEnum.active)
    db.add_all([enr_1a, enr_1b])
    db.flush()

    fh = FeeHead(name="Tuition", frequency="Annual", is_active=True)
    db.add(fh)
    db.flush()
    fs = FeeStructure(class_id=cls_1a.id, fee_head_id=fh.id, academic_year_id=year.id, amount=Decimal("5000.00"))
    db.add(fs)
    db.flush()
    db.add(StudentFee(
        student_id=stu_1a.id, enrollment_id=enr_1a.id, fee_structure_id=fs.id, academic_year_id=year.id,
        concession=Decimal("0.00"), net_amount=Decimal("5000.00"),
    ))

    hw_1a = Homework(
        teacher_id=users["class_teacher"].id, class_id=cls_1a.id, subject_id=subj_math.id, academic_year_id=year.id,
        title="Matrix HW", due_date=date.today() + timedelta(days=2), status="published",
    )
    db.add(hw_1a)
    db.flush()

    att_dir = Path(upload_dir) / str(hw_1a.id)
    att_dir.mkdir(parents=True, exist_ok=True)
    (att_dir / "mtx.pdf").write_bytes(b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n")
    att_1a = HomeworkAttachment(
        homework_id=hw_1a.id, file_name="mtx.pdf", file_path=f"{hw_1a.id}/mtx.pdf",
        file_size=64, mime_type="application/pdf", scan_status="clean",
    )
    db.add(att_1a)
    db.add(HomeworkCompletion(
        homework_id=hw_1a.id, student_id=stu_1a.id, completed_by_user_id=users["linked_parent"].id,
        ip_address="198.51.100.42",
    ))
    db.commit()

    ctx = {
        "year_id": year.id,
        "cls_1a_id": cls_1a.id,
        "cls_1b_id": cls_1b.id,
        "subj_math_id": subj_math.id,
        "subj_sci_id": subj_sci.id,
        "exam_id": exam.id,
        "stu_1a_id": stu_1a.id,
        "stu_1b_id": stu_1b.id,
        "enr_1a_id": enr_1a.id,
        "hw_1a_id": hw_1a.id,
        "att_1a_id": att_1a.id,
        "emails": {k: u.email for k, u in users.items()},
    }
    db.close()

    with TestClient(app) as client:
        tokens = {}
        for role_key, email in ctx["emails"].items():
            res = client.post("/api/v1/auth/login", data={"username": email, "password": "Pass123!"})
            assert res.status_code == 200, f"Login failed for {role_key}: {res.text}"
            tokens[role_key] = res.json()["access_token"]
        yield client, ctx, tokens

    file_storage_service.base_dir = previous_base_dir
    Base.metadata.drop_all(bind=engine)
    if previous_override is None:
        app.dependency_overrides.pop(get_db, None)
    else:
        app.dependency_overrides[get_db] = previous_override
    engine.dispose()


SECTION_6_MATRIX = [
    # 1. POST /auth/register (after bootstrap -> 403 even with REGISTRATION_ENABLED=True)
    ("post_auth_register", "admin", 403),
    ("post_auth_register", "class_teacher", 403),
    ("post_auth_register", "unauth", 403),

    # 2. GET /students/
    ("get_students_list", "admin", 200),
    ("get_students_list", "class_teacher", 200),
    ("get_students_list", "subject_teacher", 200),
    ("get_students_list", "other_teacher", 200),
    ("get_students_list", "linked_parent", 200),
    ("get_students_list", "unlinked_parent", 200),
    ("get_students_list", "unauth", 401),

    # 3. GET /students/{id} (Class 1A student) — SEC-02
    ("get_student_1a", "admin", 200),
    ("get_student_1a", "class_teacher", 200),
    ("get_student_1a", "subject_teacher", 200),
    ("get_student_1a", "other_teacher", 403),
    ("get_student_1a", "linked_parent", 200),
    ("get_student_1a", "unlinked_parent", 403),
    ("get_student_1a", "unauth", 401),

    # 4. GET /students/{id}/tc (Class 1A student)
    ("get_student_1a_tc", "admin", 200),
    ("get_student_1a_tc", "class_teacher", 200),
    ("get_student_1a_tc", "subject_teacher", 200),
    ("get_student_1a_tc", "other_teacher", 403),
    ("get_student_1a_tc", "linked_parent", 403),
    ("get_student_1a_tc", "unlinked_parent", 403),
    ("get_student_1a_tc", "unauth", 401),

    # 5. GET /enrollments/ — SEC-03
    ("get_enrollments_list", "admin", 200),
    ("get_enrollments_list", "class_teacher", 200),
    ("get_enrollments_list", "subject_teacher", 200),
    ("get_enrollments_list", "other_teacher", 200),
    ("get_enrollments_list", "linked_parent", 403),
    ("get_enrollments_list", "unlinked_parent", 403),
    ("get_enrollments_list", "unauth", 401),

    # 6. POST /attendance/bulk (enr_1a with class_1b spoof when other_teacher; enr_1a+class_1a for class_teacher) — SEC-04
    ("post_attendance_bulk_enr1a_cls1a", "admin", 200),
    ("post_attendance_bulk_enr1a_cls1a", "class_teacher", 200),
    ("post_attendance_bulk_enr1a_cls1a", "subject_teacher", 403),
    ("post_attendance_bulk_enr1a_cls1b_spoof", "other_teacher", 403),
    ("post_attendance_bulk_enr1a_cls1b_spoof", "linked_parent", 403),
    ("post_attendance_bulk_enr1a_cls1b_spoof", "unlinked_parent", 403),
    ("post_attendance_bulk_enr1a_cls1b_spoof", "unauth", 401),

    # 7. POST /marks/bulk (unassigned Science subject in Class 1A)
    ("post_marks_unassigned_subject", "admin", 200),
    ("post_marks_unassigned_subject", "class_teacher", 200),
    ("post_marks_unassigned_subject", "subject_teacher", 403),
    ("post_marks_unassigned_subject", "other_teacher", 403),
    ("post_marks_unassigned_subject", "linked_parent", 403),
    ("post_marks_unassigned_subject", "unlinked_parent", 403),
    ("post_marks_unassigned_subject", "unauth", 401),

    # 8. GET /fees/structure
    ("get_fees_structure", "admin", 200),
    ("get_fees_structure", "class_teacher", 200),
    ("get_fees_structure", "linked_parent", 200),
    ("get_fees_structure", "unauth", 401),

    # 9. GET /fees/defaulters — SEC-07
    ("get_fees_defaulters", "admin", 200),
    ("get_fees_defaulters", "class_teacher", 403),
    ("get_fees_defaulters", "subject_teacher", 403),
    ("get_fees_defaulters", "other_teacher", 403),
    ("get_fees_defaulters", "linked_parent", 403),
    ("get_fees_defaulters", "unlinked_parent", 403),
    ("get_fees_defaulters", "unauth", 401),

    # 10. GET /pdf/token/report/defaulters — SEC-07 (must align with /fees/defaulters)
    ("get_pdf_token_defaulters", "admin", 200),
    ("get_pdf_token_defaulters", "class_teacher", 403),
    ("get_pdf_token_defaulters", "subject_teacher", 403),
    ("get_pdf_token_defaulters", "other_teacher", 403),
    ("get_pdf_token_defaulters", "linked_parent", 403),
    ("get_pdf_token_defaulters", "unlinked_parent", 403),
    ("get_pdf_token_defaulters", "unauth", 401),

    # 11. GET /fees/ledger/{stu_1a} & /portal/me/children/{stu_1a}/results
    ("get_fees_ledger_1a", "admin", 200),
    ("get_fees_ledger_1a", "class_teacher", 403),
    ("get_fees_ledger_1a", "other_teacher", 403),
    ("get_fees_ledger_1a", "linked_parent", 200),
    ("get_fees_ledger_1a", "unlinked_parent", 403),
    ("get_fees_ledger_1a", "unauth", 401),

    ("get_portal_results_1a", "admin", 403),
    ("get_portal_results_1a", "class_teacher", 403),
    ("get_portal_results_1a", "other_teacher", 403),
    ("get_portal_results_1a", "linked_parent", 200),
    ("get_portal_results_1a", "unlinked_parent", 403),
    ("get_portal_results_1a", "unauth", 401),

    # 12. GET /homework/{hw_1a} & /completions & /attachments/{att_1a}/download — SEC-03
    ("get_homework_1a", "admin", 200),
    ("get_homework_1a", "class_teacher", 200),
    ("get_homework_1a", "subject_teacher", 200),
    ("get_homework_1a", "other_teacher", 403),
    ("get_homework_1a", "linked_parent", 200),
    ("get_homework_1a", "unlinked_parent", 403),
    ("get_homework_1a", "unauth", 401),

    ("get_homework_1a_completions", "admin", 200),
    ("get_homework_1a_completions", "class_teacher", 200),
    ("get_homework_1a_completions", "subject_teacher", 200),
    ("get_homework_1a_completions", "other_teacher", 403),
    ("get_homework_1a_completions", "linked_parent", 403),
    ("get_homework_1a_completions", "unlinked_parent", 403),
    ("get_homework_1a_completions", "unauth", 401),

    ("get_homework_att_1a", "admin", 200),
    ("get_homework_att_1a", "class_teacher", 200),
    ("get_homework_att_1a", "subject_teacher", 200),
    ("get_homework_att_1a", "other_teacher", 403),
    ("get_homework_att_1a", "linked_parent", 200),
    ("get_homework_att_1a", "unlinked_parent", 403),
    ("get_homework_att_1a", "unauth", 401),

    # 13. POST /admin/users with role="admin" after bootstrap
    ("post_admin_create_admin", "admin", 403),
    ("post_admin_create_admin", "class_teacher", 403),
    ("post_admin_create_admin", "linked_parent", 403),
    ("post_admin_create_admin", "unauth", 401),
]


def _execute_case(client: TestClient, ctx: dict, headers: dict, case_id: str, monkeypatch):
    if case_id == "post_auth_register":
        monkeypatch.setattr(settings, "REGISTRATION_ENABLED", True)
        return client.post(
            "/api/v1/auth/register",
            json={"name": "Rogue", "email": "rogue@test.com", "password": "Password123!", "role": "admin"},
            headers=headers,
        )
    if case_id == "get_students_list":
        return client.get("/api/v1/students/", headers=headers)
    if case_id == "get_student_1a":
        return client.get(f"/api/v1/students/{ctx['stu_1a_id']}", headers=headers)
    if case_id == "get_student_1a_tc":
        return client.get(f"/api/v1/students/{ctx['stu_1a_id']}/tc", headers=headers)
    if case_id == "get_enrollments_list":
        return client.get("/api/v1/enrollments/", headers=headers)
    if case_id == "post_attendance_bulk_enr1a_cls1a":
        return client.post(
            "/api/v1/attendance/bulk",
            json=[{"enrollment_id": ctx["enr_1a_id"], "class_id": ctx["cls_1a_id"], "date": "2026-07-20", "status": "P"}],
            headers=headers,
        )
    if case_id == "post_attendance_bulk_enr1a_cls1b_spoof":
        return client.post(
            "/api/v1/attendance/bulk",
            json=[{"enrollment_id": ctx["enr_1a_id"], "class_id": ctx["cls_1b_id"], "date": "2026-07-21", "status": "A"}],
            headers=headers,
        )
    if case_id == "post_marks_unassigned_subject":
        return client.post(
            "/api/v1/marks/bulk",
            json=[{
                "student_id": ctx["stu_1a_id"],
                "exam_id": ctx["exam_id"],
                "subject_id": ctx["subj_sci_id"],
                "theory_marks": 82,
            }],
            headers=headers,
        )
    if case_id == "get_fees_structure":
        return client.get("/api/v1/fees/structure", headers=headers)
    if case_id == "get_fees_defaulters":
        return client.get("/api/v1/fees/defaulters", headers=headers)
    if case_id == "get_pdf_token_defaulters":
        return client.get(
            "/api/v1/pdf/token/report/defaulters",
            params={"class_id": ctx["cls_1a_id"]},
            headers=headers,
        )
    if case_id == "get_fees_ledger_1a":
        return client.get(f"/api/v1/fees/ledger/{ctx['stu_1a_id']}", headers=headers)
    if case_id == "get_portal_results_1a":
        return client.get(f"/api/v1/portal/me/children/{ctx['stu_1a_id']}/results", headers=headers)
    if case_id == "get_homework_1a":
        return client.get(f"/api/v1/homework/{ctx['hw_1a_id']}", headers=headers)
    if case_id == "get_homework_1a_completions":
        return client.get(f"/api/v1/homework/{ctx['hw_1a_id']}/completions", headers=headers)
    if case_id == "get_homework_att_1a":
        return client.get(f"/api/v1/homework/attachments/{ctx['att_1a_id']}/download", headers=headers)
    if case_id == "post_admin_create_admin":
        return client.post(
            "/api/v1/admin/users",
            json={"name": "Second Admin", "email": "admin2@test.com", "password": "Password123!", "role": "admin"},
            headers=headers,
        )
    raise AssertionError(f"Unknown matrix case: {case_id}")


@pytest.mark.parametrize("case_id,role_key,expected_status", SECTION_6_MATRIX)
def test_section6_rbac_matrix(rbac_matrix_env, monkeypatch, case_id, role_key, expected_status):
    client, ctx, tokens = rbac_matrix_env
    headers = {} if role_key == "unauth" else {"Authorization": f"Bearer {tokens[role_key]}"}

    res = _execute_case(client, ctx, headers, case_id, monkeypatch)
    assert res.status_code == expected_status, (
        f"RBAC matrix mismatch for ({case_id}, {role_key}): "
        f"expected {expected_status}, got {res.status_code} ({res.text})"
    )

    if case_id == "get_enrollments_list" and role_key in ("class_teacher", "subject_teacher"):
        student_ids = {row["student_id"] for row in res.json()}
        assert ctx["stu_1b_id"] not in student_ids, (
            f"Teacher {role_key} leaked Class 1B student via GET /enrollments/: {student_ids}"
        )
        assert student_ids == {ctx["stu_1a_id"]}

    if case_id == "get_homework_1a_completions" and role_key in ("class_teacher", "subject_teacher"):
        for row in res.json().get("completions", []):
            assert "ip_address" not in row and row.get("ip_address") is None, (
                f"Teacher completions response leaked ip_address: {row}"
            )
