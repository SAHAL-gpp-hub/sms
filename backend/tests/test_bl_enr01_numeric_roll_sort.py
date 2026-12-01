from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base, get_db
from app.core.security import get_password_hash
from app.main import app
from app.models.base_models import (
    AcademicYear,
    Class,
    Enrollment,
    EnrollmentStatusEnum,
    GenderEnum,
    Student,
    StudentStatusEnum,
    User,
    YearStatusEnum,
)


@pytest.fixture()
def enr01_env():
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
    ay = AcademicYear(
        label="2026-27", start_date=date(2026, 6, 1), end_date=date(2027, 3, 31),
        is_current=True, status=YearStatusEnum.active,
    )
    db.add(ay)
    db.flush()

    cls = Class(name="2", division="A", academic_year_id=ay.id)
    db.add(cls)
    db.flush()

    admin = User(
        name="Principal", email="enr01-admin@test.com",
        password_hash=get_password_hash("Pass123!"), role="admin", is_active=True,
    )
    db.add(admin)
    db.flush()

    # Insert 12 students with string roll numbers "1".."12" (plus reversed insertion to ensure explicit sort)
    for roll in reversed(range(1, 13)):
        stu = Student(
            student_id=f"ENR01-{roll:02d}", name_en=f"Student {roll:02d}", name_gu="અ", dob=date(2018, 1, 1),
            gender=GenderEnum.M, class_id=cls.id, father_name=f"F{roll}", contact=f"98765450{roll:02d}",
            admission_date=date(2026, 6, 1), academic_year_id=ay.id, roll_number=roll, status=StudentStatusEnum.Active,
        )
        db.add(stu)
        db.flush()
        db.add(Enrollment(
            student_id=stu.id, class_id=cls.id, academic_year_id=ay.id,
            roll_number=str(roll), status=EnrollmentStatusEnum.active,
        ))
    db.commit()

    ids = {"ay_id": ay.id, "cls_id": cls.id}
    db.close()

    with TestClient(app) as client:
        yield client, ids

    Base.metadata.drop_all(bind=engine)
    if prev is None:
        app.dependency_overrides.pop(get_db, None)
    else:
        app.dependency_overrides[get_db] = prev
    engine.dispose()


def test_class_roll_list_sorts_numerically_1_through_12(enr01_env):
    client, ids = enr01_env
    tok = client.post("/api/v1/auth/login", data={"username": "enr01-admin@test.com", "password": "Pass123!"}).json()["access_token"]
    hdrs = {"Authorization": f"Bearer {tok}"}

    res = client.get(
        f"/api/v1/enrollments/class/{ids['cls_id']}/roll-list",
        params={"academic_year_id": ids["ay_id"]},
        headers=hdrs,
    )
    assert res.status_code == 200, res.text
    rolls = [str(row["roll_number"]) for row in res.json()]
    assert rolls == [str(i) for i in range(1, 13)], f"Expected numeric 1..12 sort, got {rolls}"
