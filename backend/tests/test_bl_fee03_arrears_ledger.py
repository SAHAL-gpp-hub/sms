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
    FeeStructure,
    GenderEnum,
    Student,
    StudentFee,
    StudentStatusEnum,
    User,
    YearStatusEnum,
)
from app.services import yearend_service


@pytest.fixture(scope="module")
def fee03_env(tmp_path_factory):
    db_file = tmp_path_factory.mktemp("fee03_db") / "fee03.db"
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
    ay25 = AcademicYear(
        label="2025-26", start_date=date(2025, 6, 1), end_date=date(2026, 3, 31),
        is_current=False, status=YearStatusEnum.active,
    )
    ay26 = AcademicYear(
        label="2026-27", start_date=date(2026, 6, 1), end_date=date(2027, 3, 31),
        is_current=True, status=YearStatusEnum.active,
    )
    db.add_all([ay25, ay26])
    db.flush()

    cls1a_25 = Class(name="1", division="A", academic_year_id=ay25.id)
    cls2a_26 = Class(name="2", division="A", academic_year_id=ay26.id)
    db.add_all([cls1a_25, cls2a_26])
    db.flush()

    admin = User(name="Admin", email="fee03-admin@test.com", password_hash=get_password_hash("Pass123!"), role="admin", is_active=True)
    parent1 = User(name="Parent 1", email="fee03-p1@test.com", password_hash=get_password_hash("Pass123!"), role="parent", is_active=True)
    parent2 = User(name="Parent 2", email="fee03-p2@test.com", password_hash=get_password_hash("Pass123!"), role="parent", is_active=True)
    db.add_all([admin, parent1, parent2])
    db.flush()

    stu_unpaid = Student(
        student_id="SMS-FEE03-1", name_en="Unpaid Promoted", name_gu="અ", dob=date(2018, 1, 1),
        gender=GenderEnum.M, class_id=cls1a_25.id, father_name="F1", contact="9876543001",
        admission_date=date(2025, 6, 1), academic_year_id=ay25.id, status=StudentStatusEnum.Active,
        parent_user_id=parent1.id,
    )
    stu_partial = Student(
        student_id="SMS-FEE03-2", name_en="Partial Promoted", name_gu="બ", dob=date(2018, 2, 1),
        gender=GenderEnum.F, class_id=cls1a_25.id, father_name="F2", contact="9876543002",
        admission_date=date(2025, 6, 1), academic_year_id=ay25.id, status=StudentStatusEnum.Active,
        parent_user_id=parent2.id,
    )
    db.add_all([stu_unpaid, stu_partial])
    db.flush()

    enr1 = Enrollment(student_id=stu_unpaid.id, class_id=cls1a_25.id, academic_year_id=ay25.id, status=EnrollmentStatusEnum.active)
    enr2 = Enrollment(student_id=stu_partial.id, class_id=cls1a_25.id, academic_year_id=ay25.id, status=EnrollmentStatusEnum.active)
    db.add_all([enr1, enr2])
    db.flush()

    fh_tuition = FeeHead(name="Tuition", frequency="Annual", is_active=True)
    fh_exam = FeeHead(name="Exam Fee", frequency="Annual", is_active=True)
    fh_act = FeeHead(name="Activity Fee", frequency="Annual", is_active=True)
    db.add_all([fh_tuition, fh_exam, fh_act])
    db.flush()

    fs1 = FeeStructure(class_id=cls1a_25.id, fee_head_id=fh_tuition.id, academic_year_id=ay25.id, amount=Decimal("7200.00"))
    fs2 = FeeStructure(class_id=cls1a_25.id, fee_head_id=fh_exam.id, academic_year_id=ay25.id, amount=Decimal("800.00"))
    fs3 = FeeStructure(class_id=cls1a_25.id, fee_head_id=fh_act.id, academic_year_id=ay25.id, amount=Decimal("600.00"))
    db.add_all([fs1, fs2, fs3])
    db.flush()

    for enr, stu in [(enr1, stu_unpaid), (enr2, stu_partial)]:
        for fs in (fs1, fs2, fs3):
            db.add(StudentFee(
                student_id=stu.id,
                enrollment_id=enr.id,
                fee_structure_id=fs.id,
                concession=Decimal("0.00"),
                net_amount=fs.amount,
                academic_year_id=ay25.id,
                invoice_type="regular",
            ))
    db.commit()

    # Record partial ₹2,150.00 payment for stu_partial BEFORE promotion
    from app.schemas.fee import PaymentCreate
    from app.services import fee_service
    fee_service.record_payment(
        db,
        PaymentCreate(
            student_id=stu_partial.id,
            amount_paid=Decimal("2150.00"),
            mode="Cash",
            payment_date=date(2025, 10, 1),
            academic_year_id=ay25.id,
        ),
        actor_user_id=admin.id,
    )

    # Promote Std 1-A from AY 2025-26 to Std 2-A in AY 2026-27 (carrying forward unpaid dues as arrears)
    yearend_service.bulk_promote_students(
        db,
        class_id=cls1a_25.id,
        new_academic_year_id=ay26.id,
        performed_by=admin.id,
        student_actions={
            stu_unpaid.id: "promoted",
            stu_partial.id: "promoted",
        },
        roll_strategy="carry_forward",
        force=True,
    )
    ids = {
        "ay25_id": ay25.id,
        "ay26_id": ay26.id,
        "cls1a_25_id": cls1a_25.id,
        "stu_unpaid_id": stu_unpaid.id,
        "stu_partial_id": stu_partial.id,
        "admin_id": admin.id,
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


def test_promoted_unpaid_student_ledger_shows_single_8600_not_17200(fee03_env):
    client, ids, _ = fee03_env
    admin_hdrs = _login(client, "fee03-admin@test.com")
    p1_hdrs = _login(client, "fee03-p1@test.com")

    res = client.get(f"/api/v1/fees/ledger/{ids['stu_unpaid_id']}", headers=admin_hdrs)
    assert res.status_code == 200, res.text
    data = res.json()
    assert Decimal(str(data["total_due"])) == Decimal("8600.00"), f"Double-counted due: {data}"
    assert Decimal(str(data["total_paid"])) == Decimal("0.00"), data
    assert Decimal(str(data["total_balance"])) == Decimal("8600.00"), f"Double-counted balance: {data}"
    # No AY25 regular items should coexist alongside carried-forward arrears
    assert all(item["invoice_type"] == "arrear" for item in data["items"]), data["items"]

    # Same on parent portal endpoint
    portal_res = client.get("/api/v1/portal/me/fees", headers=p1_hdrs)
    assert portal_res.status_code == 200, portal_res.text
    p_ledger = portal_res.json()
    assert Decimal(str(p_ledger["total_due"])) == Decimal("8600.00")
    assert Decimal(str(p_ledger["total_balance"])) == Decimal("8600.00")


def test_promoted_partial_student_balance_is_6450_and_payment_clears_ledger(fee03_env):
    client, ids, _ = fee03_env
    admin_hdrs = _login(client, "fee03-admin@test.com")

    res = client.get(f"/api/v1/fees/ledger/{ids['stu_partial_id']}", headers=admin_hdrs)
    assert res.status_code == 200, res.text
    partial = res.json()
    assert Decimal(str(partial["total_balance"])) == Decimal("6450.00"), f"Expected 6450.00 balance, got {partial}"

    # Paying exact ₹8,600.00 on unpaid student clears 100% balance to ₹0.00 (not ₹8,600 remaining)
    pay = client.post(
        "/api/v1/fees/payment",
        json={
            "student_id": ids["stu_unpaid_id"],
            "amount_paid": 8600.00,
            "payment_date": "2026-06-15",
            "mode": "Cash",
        },
        headers=admin_hdrs,
    )
    assert pay.status_code == 201, pay.text
    assert Decimal(str(pay.json()["total_balance_after"])) == Decimal("0.00"), pay.json()
