from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal
import threading

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, func
from sqlalchemy.orm import sessionmaker

from app.core.cache import response_cache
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
    User,
    YearStatusEnum,
)
from app.services import fee_service


@pytest.fixture(scope="module")
def conc_env(tmp_path_factory):
    db_file = tmp_path_factory.mktemp("conc_db") / "conc.db"
    engine = create_engine(
        f"sqlite:///{db_file}",
        connect_args={"check_same_thread": False, "timeout": 15},
    )

    @event.listens_for(engine, "connect")
    def _sqlite_pragma(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA busy_timeout=15000")
        cursor.close()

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

    admin = User(name="Admin", email="conc-admin@test.com", password_hash=get_password_hash("Pass123!"), role="admin", is_active=True)
    db.add(admin)
    db.flush()

    stu = Student(
        student_id="SMS-CONC-1", name_en="Concurrent Payer", name_gu="ક", dob=date(2019, 1, 1),
        gender=GenderEnum.M, class_id=cls.id, father_name="F1", contact="9876546001",
        admission_date=date(2026, 6, 1), academic_year_id=ay.id, status=StudentStatusEnum.Active,
    )
    db.add(stu)
    db.flush()
    enr = Enrollment(student_id=stu.id, class_id=cls.id, academic_year_id=ay.id, status=EnrollmentStatusEnum.active)
    db.add(enr)
    db.flush()

    fh = FeeHead(name="Tuition", frequency="Annual", is_active=True)
    db.add(fh)
    db.flush()
    fs = FeeStructure(class_id=cls.id, fee_head_id=fh.id, academic_year_id=ay.id, amount=Decimal("8600.00"))
    db.add(fs)
    db.flush()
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
    stu_id = stu.id
    year_id = ay.id
    db.close()

    yield engine, TestingSessionLocal, stu_id, year_id

    Base.metadata.drop_all(bind=engine)
    if previous_override is None:
        app.dependency_overrides.pop(get_db, None)
    else:
        app.dependency_overrides[get_db] = previous_override
    engine.dispose()


def test_five_concurrent_cash_payments_return_single_201_and_409_never_500(conc_env):
    _engine, SessionLocal, stu_id, _year_id = conc_env
    with TestClient(app) as c:
        tok = c.post("/api/v1/auth/login", data={"username": "conc-admin@test.com", "password": "Pass123!"}).json()["access_token"]
    hdrs = {"Authorization": f"Bearer {tok}"}

    barrier = threading.Barrier(5)

    def _fire(_idx: int) -> int:
        local_client = TestClient(app, raise_server_exceptions=False)
        barrier.wait(timeout=10)
        res = local_client.post(
            "/api/v1/fees/payment",
            json={
                "student_id": stu_id,
                "amount_paid": 8600.00,
                "payment_date": "2026-07-01",
                "mode": "Cash",
            },
            headers=hdrs,
        )
        return res.status_code

    with ThreadPoolExecutor(max_workers=5) as pool:
        statuses = list(pool.map(_fire, range(5)))

    assert statuses.count(201) == 1, f"Expected exactly 1x201, got {statuses}"
    assert statuses.count(409) == 4, f"Expected 4x409 conflicts, got {statuses}"
    assert 500 not in statuses, f"Concurrent burst produced 500: {statuses}"

    with SessionLocal() as db:
        paid = Decimal(str(db.query(func.coalesce(func.sum(FeePayment.amount_paid), 0)).scalar()))
        due = Decimal(str(db.query(func.coalesce(func.sum(StudentFee.net_amount), 0)).scalar()))
        assert paid == Decimal("8600.00")
        assert paid <= due


def test_defaulters_cache_fill_uses_single_flight_lock(conc_env, monkeypatch):
    _engine, _SessionLocal, _stu_id, year_id = conc_env
    with TestClient(app) as c:
        tok = c.post("/api/v1/auth/login", data={"username": "conc-admin@test.com", "password": "Pass123!"}).json()["access_token"]
    hdrs = {"Authorization": f"Bearer {tok}"}

    response_cache.invalidate_prefix("defaulters:")
    call_count = 0
    count_lock = threading.Lock()
    orig_get_defaulters = fee_service.get_defaulters

    def _counting_get_defaulters(db, class_id=None, academic_year_id=None, link_legacy=True):
        nonlocal call_count
        with count_lock:
            call_count += 1
        threading.Event().wait(0.05)  # widen race window to guarantee stampede if unguarded
        return orig_get_defaulters(db, class_id, academic_year_id, link_legacy=link_legacy)

    monkeypatch.setattr(fee_service, "get_defaulters", _counting_get_defaulters)

    barrier = threading.Barrier(12)

    def _hit(_idx: int) -> int:
        local_client = TestClient(app, raise_server_exceptions=False)
        barrier.wait(timeout=10)
        res = local_client.get(
            "/api/v1/fees/defaulters",
            params={"academic_year_id": year_id},
            headers=hdrs,
        )
        return res.status_code

    with ThreadPoolExecutor(max_workers=12) as pool:
        statuses = list(pool.map(_hit, range(12)))

    assert all(s == 200 for s in statuses), statuses
    assert call_count == 1, f"Single-flight lock violated: get_defaulters ran {call_count} times concurrently!"
