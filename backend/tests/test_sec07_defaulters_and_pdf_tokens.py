from datetime import date
from decimal import Decimal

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
    FeeHead,
    FeePayment,
    FeeStructure,
    GenderEnum,
    Student,
    StudentFee,
    StudentStatusEnum,
    TeacherClassAssignment,
    User,
)
from app.routers.pdf import create_receipt_download_token


@pytest.fixture(scope="module")
def sec07_env(tmp_path_factory):
    db_file = tmp_path_factory.mktemp("sec07_db") / "sec07.db"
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
    db.add(cls_1a)
    db.flush()

    admin = User(name="Admin", email="sec07-admin@test.com", password_hash=get_password_hash("Pass123!"), role="admin", is_active=True)
    teacher_1a = User(name="Teacher 1A", email="sec07-t1a@test.com", password_hash=get_password_hash("Pass123!"), role="teacher", is_active=True)
    parent_1a = User(name="Parent 1A", email="sec07-p1a@test.com", password_hash=get_password_hash("Pass123!"), role="parent", is_active=True)
    db.add_all([admin, teacher_1a, parent_1a])
    db.flush()

    db.add(TeacherClassAssignment(teacher_id=teacher_1a.id, class_id=cls_1a.id, academic_year_id=year.id, subject_id=None))

    stu = Student(
        student_id="SMS-SEC07-1", name_en="Defaulter Stu", name_gu="ડેફ", dob=date(2018, 1, 1),
        gender=GenderEnum.M, class_id=cls_1a.id, father_name="FA", contact="9876530001",
        admission_date=date(2026, 6, 1), academic_year_id=year.id, status=StudentStatusEnum.Active, parent_user_id=parent_1a.id,
    )
    db.add(stu)
    db.flush()
    enr = Enrollment(student_id=stu.id, class_id=cls_1a.id, academic_year_id=year.id, status=EnrollmentStatusEnum.active)
    db.add(enr)
    db.flush()

    fh_tuition = FeeHead(name="Tuition", frequency="Annual", is_active=True)
    fh_exam = FeeHead(name="Exam Fee", frequency="Annual", is_active=True)
    db.add_all([fh_tuition, fh_exam])
    db.flush()

    fs_unpaid = FeeStructure(class_id=cls_1a.id, fee_head_id=fh_tuition.id, academic_year_id=year.id, amount=Decimal("5000.00"))
    fs_paid = FeeStructure(class_id=cls_1a.id, fee_head_id=fh_exam.id, academic_year_id=year.id, amount=Decimal("1000.00"))
    db.add_all([fs_unpaid, fs_paid])
    db.flush()

    sf_unpaid = StudentFee(
        student_id=stu.id, enrollment_id=enr.id, fee_structure_id=fs_unpaid.id, academic_year_id=year.id,
        concession=Decimal("0.00"), net_amount=Decimal("5000.00"),
    )
    sf_paid = StudentFee(
        student_id=stu.id, enrollment_id=enr.id, fee_structure_id=fs_paid.id, academic_year_id=year.id,
        concession=Decimal("0.00"), net_amount=Decimal("1000.00"),
    )
    db.add_all([sf_unpaid, sf_paid])
    db.flush()

    payment = FeePayment(
        student_fee_id=sf_paid.id,
        amount_paid=Decimal("1000.00"),
        payment_date=date(2026, 6, 15),
        mode="Cash",
        receipt_number="REC-SEC07-001",
        collected_by=admin.name,
    )
    db.add(payment)
    db.commit()

    ids = {"year_id": year.id, "cls_1a_id": cls_1a.id, "stu_id": stu.id, "payment_id": payment.id}
    db.close()

    with TestClient(app) as client:
        yield client, ids

    Base.metadata.drop_all(bind=engine)
    if previous_override is None:
        app.dependency_overrides.pop(get_db, None)
    else:
        app.dependency_overrides[get_db] = previous_override
    engine.dispose()


def _login(client: TestClient, email: str) -> str:
    res = client.post("/api/v1/auth/login", data={"username": email, "password": "Pass123!"})
    assert res.status_code == 200, res.text
    return res.json()["access_token"]


def test_defaulters_pdf_token_is_admin_only_same_as_json(sec07_env):
    client, ids = sec07_env
    admin_tok = _login(client, "sec07-admin@test.com")
    t1a_tok = _login(client, "sec07-t1a@test.com")
    p1a_tok = _login(client, "sec07-p1a@test.com")

    assert client.get("/api/v1/fees/defaulters", headers={"Authorization": f"Bearer {admin_tok}"}).status_code == 200
    assert client.get("/api/v1/pdf/token/report/defaulters", headers={"Authorization": f"Bearer {admin_tok}"}).status_code == 200

    # Teachers and parents must receive 403 on BOTH /fees/defaulters and /pdf/token/report/defaulters
    for bad_tok in (t1a_tok, p1a_tok):
        assert client.get("/api/v1/fees/defaulters", headers={"Authorization": f"Bearer {bad_tok}"}).status_code == 403
        assert client.get(
            "/api/v1/pdf/token/report/defaulters",
            params={"class_id": ids["cls_1a_id"]},
            headers={"Authorization": f"Bearer {bad_tok}"},
        ).status_code == 403
        assert client.get(
            "/api/v1/pdf/token/report/defaulters",
            headers={"Authorization": f"Bearer {bad_tok}"},
        ).status_code == 403


def test_financial_pdfs_send_no_store_and_signed_tokens_are_revoked_on_logout(sec07_env):
    client, ids = sec07_env
    admin_tok = _login(client, "sec07-admin@test.com")
    t1a_tok = _login(client, "sec07-t1a@test.com")

    # 1. Mint signed PDF tokens before logout
    def_tok_res = client.get(
        "/api/v1/pdf/token/report/defaulters",
        params={"academic_year_id": ids["year_id"], "class_id": ids["cls_1a_id"]},
        headers={"Authorization": f"Bearer {admin_tok}"},
    )
    assert def_tok_res.status_code == 200
    def_pdf_tok = def_tok_res.json()["token"]

    rec_tok_res = client.get(
        f"/api/v1/pdf/token/receipt/{ids['payment_id']}",
        headers={"Authorization": f"Bearer {admin_tok}"},
    )
    assert rec_tok_res.status_code == 200
    rec_pdf_tok = rec_tok_res.json()["token"]

    att_tok_res = client.get(
        "/api/v1/pdf/token/report/attendance",
        params={"class_id": ids["cls_1a_id"], "year": 2026, "month": 7},
        headers={"Authorization": f"Bearer {t1a_tok}"},
    )
    assert att_tok_res.status_code == 200
    att_pdf_tok = att_tok_res.json()["token"]

    # Pre-logout downloads succeed AND financial PDFs MUST use Cache-Control: no-store
    def_pdf_ok = client.get(
        "/api/v1/pdf/report/defaulters",
        params={"academic_year_id": ids["year_id"], "class_id": ids["cls_1a_id"], "token": def_pdf_tok},
    )
    assert def_pdf_ok.status_code == 200
    assert def_pdf_ok.headers.get("cache-control") == "no-store", (
        f"Financial defaulter PDF must send Cache-Control: no-store, got {def_pdf_ok.headers.get('cache-control')!r}"
    )

    rec_pdf_ok = client.get(f"/api/v1/pdf/receipt/{ids['payment_id']}", params={"token": rec_pdf_tok})
    assert rec_pdf_ok.status_code == 200
    assert rec_pdf_ok.headers.get("cache-control") == "no-store"

    # 2. Both callers log out -> session jtis enter TokenBlocklist
    assert client.post("/api/v1/auth/logout", headers={"Authorization": f"Bearer {admin_tok}"}).status_code == 200
    assert client.post("/api/v1/auth/logout", headers={"Authorization": f"Bearer {t1a_tok}"}).status_code == 200

    # 3. Pre-logout signed PDF tokens MUST now fail with 401
    assert client.get(
        "/api/v1/pdf/report/defaulters",
        params={"academic_year_id": ids["year_id"], "class_id": ids["cls_1a_id"], "token": def_pdf_tok},
    ).status_code == 401
    assert client.get(
        f"/api/v1/pdf/receipt/{ids['payment_id']}",
        params={"token": rec_pdf_tok},
    ).status_code == 401
    assert client.get(
        "/api/v1/pdf/report/attendance",
        params={"class_id": ids["cls_1a_id"], "year": 2026, "month": 7, "token": att_pdf_tok},
    ).status_code == 401

    # System-generated notification receipt link (no interactive user session) continues to work
    sys_receipt_tok = create_receipt_download_token(ids["payment_id"])
    assert client.get(
        f"/api/v1/pdf/receipt/{ids['payment_id']}",
        params={"token": sys_receipt_tok},
    ).status_code == 200
