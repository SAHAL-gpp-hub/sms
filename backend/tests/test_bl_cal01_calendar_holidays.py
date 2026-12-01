from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base, get_db
from app.core.security import get_password_hash
from app.main import app
from app.models.base_models import AcademicYear, Class, Enrollment, EnrollmentStatusEnum, GenderEnum, Student, StudentStatusEnum, User, YearStatusEnum


@pytest.fixture()
def cal01_env():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    def _override_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    prev = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = _override_db
    Base.metadata.create_all(bind=engine)

    db = TestingSessionLocal()
    ay25 = AcademicYear(
        label="2025-26", start_date=date(2025, 6, 1), end_date=date(2026, 3, 31),
        is_current=True, status=YearStatusEnum.active,
    )
    ay26 = AcademicYear(
        label="2026-27", start_date=date(2026, 6, 1), end_date=date(2027, 3, 31),
        is_current=False, is_upcoming=True, status=YearStatusEnum.draft,
    )
    db.add_all([ay25, ay26])
    db.flush()

    cls25 = Class(name="1", division="A", academic_year_id=ay25.id)
    db.add(cls25)
    db.flush()

    stu = Student(
        student_id="CAL01-1", name_en="Calendar Student", name_gu="અ", dob=date(2019, 1, 1),
        gender=GenderEnum.M, class_id=cls25.id, father_name="CF1", contact="9876542222",
        admission_date=date(2025, 6, 1), academic_year_id=ay25.id, status=StudentStatusEnum.Active,
    )
    db.add(stu)
    db.flush()
    db.add(Enrollment(
        student_id=stu.id, class_id=cls25.id, academic_year_id=ay25.id,
        roll_number="1", enrolled_on=date(2025, 6, 1), status=EnrollmentStatusEnum.active,
    ))

    admin = User(
        name="Principal", email="cal01-admin@test.com",
        password_hash=get_password_hash("Pass123!"), role="admin", is_active=True,
    )
    db.add(admin)
    db.commit()

    ids = {"ay25_id": ay25.id, "ay26_id": ay26.id, "cls25_id": cls25.id}
    db.close()

    with TestClient(app) as client:
        yield client, ids

    Base.metadata.drop_all(bind=engine)
    if prev is None:
        app.dependency_overrides.pop(get_db, None)
    else:
        app.dependency_overrides[get_db] = prev
    engine.dispose()


def test_seed_holidays_keeps_exam_periods_working_and_derives_dates_from_academic_year(cal01_env):
    client, ids = cal01_env
    tok = client.post("/api/v1/auth/login", data={"username": "cal01-admin@test.com", "password": "Pass123!"}).json()["access_token"]
    hdrs = {"Authorization": f"Bearer {tok}"}

    s1 = client.post(f"/api/v1/yearend/calendar/{ids['ay25_id']}/seed-holidays", headers=hdrs)
    assert s1.status_code == 200, s1.text

    ev25 = client.get(f"/api/v1/yearend/calendar/{ids['ay25_id']}", headers=hdrs).json()
    exam_periods_25 = [e for e in ev25 if e["event_type"] == "exam_period"]
    assert exam_periods_25, "Expected Annual Exam Period event"
    assert all(e["affects_attendance"] is False for e in exam_periods_25), exam_periods_25

    wd = client.get(
        "/api/v1/attendance/monthly",
        params={"class_id": ids["cls25_id"], "year": 2026, "month": 3},
        headers=hdrs,
    )
    assert wd.status_code == 200, wd.text
    rows = wd.json()
    assert rows and rows[0]["total_working_days"] > 0, f"March 2026 working days collapsed to 0: {rows}"

    # Seed AY 2026-27 -> dates must be derived from 2026-06-01 (not hardcoded 2025-26)
    s2 = client.post(f"/api/v1/yearend/calendar/{ids['ay26_id']}/seed-holidays", headers=hdrs)
    assert s2.status_code == 200, s2.text
    ev26 = client.get(f"/api/v1/yearend/calendar/{ids['ay26_id']}", headers=hdrs).json()
    by_title = {e["title"]: e for e in ev26}
    assert by_title["Independence Day"]["start_date"].startswith("2026-08-15"), by_title["Independence Day"]
    assert by_title["Republic Day"]["start_date"].startswith("2027-01-26"), by_title["Republic Day"]
    assert by_title["Annual Exam Period"]["start_date"].startswith("2027-03-"), by_title["Annual Exam Period"]
    assert by_title["Annual Exam Period"]["affects_attendance"] is False
