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
def yr02_env():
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

    admin = User(
        name="Principal", email="yr02-admin@test.com",
        password_hash=get_password_hash("Pass123!"), role="admin", is_active=True,
    )
    db.add(admin)
    db.flush()

    class_ids = {}
    students_by_std = {}
    for std in range(1, 11):
        cls = Class(name=str(std), division="A", academic_year_id=ay25.id)
        db.add(cls)
        db.flush()
        class_ids[std] = cls.id

        stu_prom = Student(
            student_id=f"YR02-{std}-1", name_en=f"Std{std} Pass", name_gu="અ", dob=date(2016, 1, 1),
            gender=GenderEnum.M, class_id=cls.id, father_name=f"F{std}", contact=f"987650{std:04d}",
            admission_date=date(2025, 6, 1), academic_year_id=ay25.id, status=StudentStatusEnum.Active,
        )
        stu_ret = Student(
            student_id=f"YR02-{std}-2", name_en=f"Std{std} Retain", name_gu="બ", dob=date(2016, 2, 1),
            gender=GenderEnum.F, class_id=cls.id, father_name=f"G{std}", contact=f"987660{std:04d}",
            admission_date=date(2025, 6, 1), academic_year_id=ay25.id, status=StudentStatusEnum.Active,
        )
        db.add_all([stu_prom, stu_ret])
        db.flush()
        db.add_all([
            Enrollment(student_id=stu_prom.id, class_id=cls.id, academic_year_id=ay25.id, roll_number="1", status=EnrollmentStatusEnum.active),
            Enrollment(student_id=stu_ret.id, class_id=cls.id, academic_year_id=ay25.id, roll_number="2", status=EnrollmentStatusEnum.active),
        ])
        students_by_std[std] = (stu_prom.id, stu_ret.id)

    db.commit()
    ids = {"ay25_id": ay25.id, "ay26_id": ay26.id, "class_ids": class_ids, "students_by_std": students_by_std}
    db.close()

    with TestClient(app) as client:
        yield client, ids

    Base.metadata.drop_all(bind=engine)
    if prev is None:
        app.dependency_overrides.pop(get_db, None)
    else:
        app.dependency_overrides[get_db] = prev
    engine.dispose()


def test_ascending_std1_to_10_promotion_never_false_blocks_and_still_blocks_duplicate_run(yr02_env):
    client, ids = yr02_env
    tok = client.post("/api/v1/auth/login", data={"username": "yr02-admin@test.com", "password": "Pass123!"}).json()["access_token"]
    hdrs = {"Authorization": f"Bearer {tok}"}

    ay26_id = ids["ay26_id"]
    for std in range(1, 10):
        cid = ids["class_ids"][std]
        val = client.get(
            f"/api/v1/yearend/promote/{cid}/validate",
            params={"new_academic_year_id": ay26_id},
            headers=hdrs,
        )
        assert val.status_code == 200, val.text
        vjson = val.json()
        assert vjson["can_proceed"] is True, f"Std {std}->Std {std+1} falsely blocked: {vjson['errors']}"

        s_prom, s_ret = ids["students_by_std"][std]
        prom = client.post(
            f"/api/v1/yearend/promote/{cid}",
            json={
                "new_academic_year_id": ay26_id,
                "student_actions": {s_prom: "promoted", s_ret: "retained"},
                "roll_strategy": "sequential",
                "force": False,
            },
            headers=hdrs,
        )
        assert prom.status_code == 200, f"Promotion Std {std} failed: {prom.text}"
        assert prom.json()["promoted"] == 1
        assert prom.json()["retained"] == 1

    # Std 10 graduation also succeeds sequentially when force=True (since Std 10 is terminal per test_validation_blocks_std10)
    s10_a, s10_b = ids["students_by_std"][10]
    grad = client.post(
        f"/api/v1/yearend/promote/{ids['class_ids'][10]}",
        json={
            "new_academic_year_id": ay26_id,
            "student_actions": {s10_a: "graduated", s10_b: "graduated"},
            "roll_strategy": "sequential",
            "force": True,
        },
        headers=hdrs,
    )
    assert grad.status_code == 200, grad.text
    assert grad.json()["graduated"] == 2

    # Idempotency still blocks re-promoting Std 1 into Std 2 twice
    dup_val = client.get(
        f"/api/v1/yearend/promote/{ids['class_ids'][1]}/validate",
        params={"new_academic_year_id": ay26_id},
        headers=hdrs,
    ).json()
    assert dup_val["can_proceed"] is False
    assert any("already been promoted" in err.lower() for err in dup_val["errors"])
