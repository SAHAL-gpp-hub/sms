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


@pytest.fixture(scope="module")
def dash_anl_env(tmp_path_factory):
    db_file = tmp_path_factory.mktemp("dash_anl_db") / "dash_anl.db"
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
    ay = AcademicYear(
        label="2026-27", start_date=date(2026, 6, 1), end_date=date(2027, 3, 31),
        is_current=True, status=YearStatusEnum.active,
    )
    db.add(ay)
    db.flush()

    cls = Class(name="1", division="A", academic_year_id=ay.id)
    db.add(cls)
    db.flush()

    admin = User(name="Admin", email="anl01-admin@test.com", password_hash=get_password_hash("Pass123!"), role="admin", is_active=True)
    db.add(admin)
    db.flush()

    stu_paid_two = Student(
        student_id="SMS-ANL-1", name_en="Two Installments Paid", name_gu="અ", dob=date(2019, 1, 1),
        gender=GenderEnum.M, class_id=cls.id, father_name="F1", contact="9876545001",
        admission_date=date(2026, 6, 1), academic_year_id=ay.id, status=StudentStatusEnum.Active,
    )
    stu_unpaid = Student(
        student_id="SMS-ANL-2", name_en="True Defaulter", name_gu="બ", dob=date(2019, 2, 1),
        gender=GenderEnum.F, class_id=cls.id, father_name="F2", contact="9876545002",
        admission_date=date(2026, 6, 1), academic_year_id=ay.id, status=StudentStatusEnum.Active,
    )
    db.add_all([stu_paid_two, stu_unpaid])
    db.flush()

    enr1 = Enrollment(student_id=stu_paid_two.id, class_id=cls.id, academic_year_id=ay.id, status=EnrollmentStatusEnum.active)
    enr2 = Enrollment(student_id=stu_unpaid.id, class_id=cls.id, academic_year_id=ay.id, status=EnrollmentStatusEnum.active)
    db.add_all([enr1, enr2])
    db.flush()

    fh = FeeHead(name="Tuition", frequency="Annual", is_active=True)
    db.add(fh)
    db.flush()
    fs = FeeStructure(class_id=cls.id, fee_head_id=fh.id, academic_year_id=ay.id, amount=Decimal("8600.00"))
    db.add(fs)
    db.flush()

    for enr, stu in [(enr1, stu_paid_two), (enr2, stu_unpaid)]:
        db.add(StudentFee(
            student_id=stu.id,
            enrollment_id=enr.id,
            fee_structure_id=fs.id,
            concession=Decimal("0.00"),
            net_amount=Decimal("8600.00"),
            academic_year_id=ay.id,
            invoice_type="regular",
        ))
    db.commit()
    ids = {"year_id": ay.id, "stu_paid_two_id": stu_paid_two.id, "stu_unpaid_id": stu_unpaid.id}
    db.close()

    with TestClient(app) as client:
        tok = client.post("/api/v1/auth/login", data={"username": "anl01-admin@test.com", "password": "Pass123!"}).json()["access_token"]
        hdrs = {"Authorization": f"Bearer {tok}"}

        # Pay 100% of stu_paid_two across TWO ₹4,300.00 installments
        for p_date in ("2026-07-01", "2026-10-01"):
            r = client.post(
                "/api/v1/fees/payment",
                json={
                    "student_id": stu_paid_two.id,
                    "amount_paid": 4300.00,
                    "payment_date": p_date,
                    "mode": "Cash",
                    "months_to_cover": 6,
                },
                headers=hdrs,
            )
            assert r.status_code == 201, r.text

        yield client, hdrs, ids

    Base.metadata.drop_all(bind=engine)
    if previous_override is None:
        app.dependency_overrides.pop(get_db, None)
    else:
        app.dependency_overrides[get_db] = previous_override
    engine.dispose()


def test_dashboard_defaulter_count_matches_fees_defaulters_with_multi_installments(dash_anl_env):
    client, hdrs, ids = dash_anl_env
    dash = client.get("/api/v1/attendance/dashboard-stats", params={"academic_year_id": ids["year_id"]}, headers=hdrs)
    assert dash.status_code == 200, dash.text
    defaulters = client.get("/api/v1/fees/defaulters", params={"academic_year_id": ids["year_id"]}, headers=hdrs)
    assert defaulters.status_code == 200, defaulters.text

    assert dash.json()["defaulter_count"] == len(defaulters.json()) == 1, (
        f"Dashboard defaulter_count={dash.json()['defaulter_count']} != true defaulters={len(defaulters.json())}"
    )


def test_analytics_fee_collection_and_summary_work_on_sqlite_without_cartesian_inflation(dash_anl_env):
    client, hdrs, ids = dash_anl_env

    anl_fee = client.get(
        "/api/v1/analytics/fee-collection",
        params={"academic_year_id": ids["year_id"], "months": 12},
        headers=hdrs,
    )
    assert anl_fee.status_code == 200, f"SQLite /analytics/fee-collection failed: {anl_fee.status_code} {anl_fee.text}"
    body = anl_fee.json()

    # True due = 2 * 8600 = 17200; paid = 8600 -> outstanding = 8600, collection_rate = 50.0%
    assert body["summary"]["total_collected"] == 8600.0
    assert body["summary"]["outstanding"] == 8600.0, f"Cartesian net_due inflated outstanding: {body['summary']}"
    assert body["summary"]["collection_rate"] == 50.0
    assert len(body["trend"]) >= 1

    anl_sum = client.get(
        "/api/v1/analytics/summary",
        params={"academic_year_id": ids["year_id"]},
        headers=hdrs,
    )
    assert anl_sum.status_code == 200, anl_sum.text
    s_body = anl_sum.json()
    assert s_body["total_collected"] == 8600.0
    assert s_body["outstanding"] == 8600.0, f"Summary net_due cartesian inflation: {s_body}"
    assert s_body["collection_rate"] == 50.0
