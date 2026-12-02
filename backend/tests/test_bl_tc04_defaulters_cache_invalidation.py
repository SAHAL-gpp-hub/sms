"""
Regression test for BL-TC-04: Warm response_cache / pdf_cache invalidation when
students leave via TC issuance, soft-delete, enrollment change, or year-end promotion.
"""

from datetime import date
from decimal import Decimal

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
    FeeHead,
    FeeStructure,
    GenderEnum,
    Student,
    StudentFee,
    StudentStatusEnum,
    User,
    YearStatusEnum,
)
from app.pdf import pdf_cache


@pytest.fixture()
def cached_lifecycle_env():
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
        label="2025-26",
        start_date=date(2025, 6, 1),
        end_date=date(2026, 3, 31),
        is_current=True,
        status=YearStatusEnum.active,
    )
    next_ay = AcademicYear(
        label="2026-27",
        start_date=date(2026, 6, 1),
        end_date=date(2027, 3, 31),
        is_current=False,
        is_upcoming=True,
        status=YearStatusEnum.draft,
    )
    db.add_all([ay, next_ay])
    db.flush()

    cls1 = Class(name="1", division="A", academic_year_id=ay.id)
    cls2_next = Class(name="2", division="A", academic_year_id=next_ay.id)
    db.add_all([cls1, cls2_next])
    db.flush()

    admin = User(
        name="Principal",
        email="tc04-cache-admin@test.com",
        password_hash=get_password_hash("Pass123!"),
        role="admin",
        is_active=True,
    )
    db.add(admin)
    db.flush()

    s_keep = Student(
        student_id="CACHE-KEEP",
        name_en="Active Stay",
        name_gu="અ",
        dob=date(2019, 1, 1),
        gender=GenderEnum.M,
        class_id=cls1.id,
        father_name="F1",
        contact="9876543201",
        admission_date=date(2025, 6, 1),
        academic_year_id=ay.id,
        status=StudentStatusEnum.Active,
    )
    s_tc = Student(
        student_id="CACHE-TC",
        name_en="TC Leaver",
        name_gu="બ",
        dob=date(2019, 2, 1),
        gender=GenderEnum.F,
        class_id=cls1.id,
        father_name="F2",
        contact="9876543202",
        admission_date=date(2025, 6, 1),
        academic_year_id=ay.id,
        status=StudentStatusEnum.Active,
    )
    s_del = Student(
        student_id="CACHE-DEL",
        name_en="Soft Deleted",
        name_gu="ક",
        dob=date(2019, 3, 1),
        gender=GenderEnum.M,
        class_id=cls1.id,
        father_name="F3",
        contact="9876543203",
        admission_date=date(2025, 6, 1),
        academic_year_id=ay.id,
        status=StudentStatusEnum.Active,
    )
    db.add_all([s_keep, s_tc, s_del])
    db.flush()

    for idx, stu in enumerate([s_keep, s_tc, s_del], start=1):
        enr = Enrollment(
            student_id=stu.id,
            class_id=cls1.id,
            academic_year_id=ay.id,
            roll_number=str(idx),
            status=EnrollmentStatusEnum.active,
        )
        db.add(enr)
        db.flush()
        stu._enr_id = enr.id

    fh = FeeHead(name="Tuition", frequency="Annual", is_active=True)
    db.add(fh)
    db.flush()
    fs = FeeStructure(
        class_id=cls1.id,
        fee_head_id=fh.id,
        academic_year_id=ay.id,
        amount=Decimal("5000.00"),
    )
    db.add(fs)
    db.flush()

    for stu in [s_keep, s_tc, s_del]:
        db.add(
            StudentFee(
                student_id=stu.id,
                enrollment_id=stu._enr_id,
                fee_structure_id=fs.id,
                concession=Decimal("0.00"),
                net_amount=Decimal("5000.00"),
                academic_year_id=ay.id,
            )
        )
    db.commit()

    ids = {
        "ay_id": ay.id,
        "next_ay_id": next_ay.id,
        "cls_id": cls1.id,
        "keep_id": s_keep.id,
        "tc_id": s_tc.id,
        "del_id": s_del.id,
    }
    db.close()

    with TestClient(app) as client:
        yield client, ids

    Base.metadata.drop_all(bind=engine)
    if prev is None:
        app.dependency_overrides.pop(get_db, None)
    else:
        app.dependency_overrides[get_db] = prev
    engine.dispose()


def _login_headers(client: TestClient) -> dict[str, str]:
    tok = client.post(
        "/api/v1/auth/login",
        data={"username": "tc04-cache-admin@test.com", "password": "Pass123!"},
    ).json()["access_token"]
    return {"Authorization": f"Bearer {tok}"}


def test_issue_tc_invalidates_warm_defaulters_dashboard_and_pdf_caches(cached_lifecycle_env):
    client, ids = cached_lifecycle_env
    hdrs = _login_headers(client)

    # 1. Warm defaulters JSON, dashboard stats JSON, and defaulter report PDF caches
    warm_def = client.get(
        "/api/v1/fees/defaulters",
        params={"academic_year_id": ids["ay_id"]},
        headers=hdrs,
    )
    assert warm_def.status_code == 200
    warm_ids = [d["student_id"] for d in warm_def.json()]
    assert set(warm_ids) == {ids["keep_id"], ids["tc_id"], ids["del_id"]}

    warm_stats = client.get(
        "/api/v1/attendance/dashboard-stats",
        params={"academic_year_id": ids["ay_id"]},
        headers=hdrs,
    )
    assert warm_stats.status_code == 200
    assert warm_stats.json()["total_students"] == 3
    assert warm_stats.json()["defaulter_count"] == 3

    pdf_key = pdf_cache.defaulter_report_key(ids["ay_id"], None)
    pdf_cache.cache_set(pdf_key, b"%PDF-stale-defaulter-bytes")
    assert pdf_cache.cache_get(pdf_key) is not None

    # 2. Issue TC to s_tc
    tc_res = client.post(
        f"/api/v1/yearend/issue-tc/{ids['tc_id']}",
        json={"reason": "Relocation", "conduct": "Good", "force": True},
        headers=hdrs,
    )
    assert tc_res.status_code == 200, tc_res.text

    # 3. Cached endpoints must reflect the removal immediately
    after_def = client.get(
        "/api/v1/fees/defaulters",
        params={"academic_year_id": ids["ay_id"]},
        headers=hdrs,
    )
    assert after_def.status_code == 200
    after_ids = [d["student_id"] for d in after_def.json()]
    assert ids["tc_id"] not in after_ids, f"Stale cached defaulter returned TC student: {after_ids}"
    assert set(after_ids) == {ids["keep_id"], ids["del_id"]}

    after_stats = client.get(
        "/api/v1/attendance/dashboard-stats",
        params={"academic_year_id": ids["ay_id"]},
        headers=hdrs,
    )
    assert after_stats.status_code == 200
    assert after_stats.json()["total_students"] == 2
    assert after_stats.json()["defaulter_count"] == 2
    assert pdf_cache.cache_get(pdf_key) is None


def test_delete_student_invalidates_warm_defaulters_and_dashboard_caches(cached_lifecycle_env):
    client, ids = cached_lifecycle_env
    hdrs = _login_headers(client)

    warm_def = client.get(
        "/api/v1/fees/defaulters",
        params={"academic_year_id": ids["ay_id"]},
        headers=hdrs,
    )
    assert warm_def.status_code == 200
    assert ids["del_id"] in [d["student_id"] for d in warm_def.json()]

    warm_stats = client.get(
        "/api/v1/attendance/dashboard-stats",
        params={"academic_year_id": ids["ay_id"]},
        headers=hdrs,
    )
    assert warm_stats.status_code == 200
    assert warm_stats.json()["total_students"] == 3

    del_res = client.delete(f"/api/v1/students/{ids['del_id']}", headers=hdrs)
    assert del_res.status_code == 200, del_res.text

    after_def = client.get(
        "/api/v1/fees/defaulters",
        params={"academic_year_id": ids["ay_id"]},
        headers=hdrs,
    )
    assert after_def.status_code == 200
    after_ids = [d["student_id"] for d in after_def.json()]
    assert ids["del_id"] not in after_ids, f"Stale cached defaulter returned Left student: {after_ids}"

    after_stats = client.get(
        "/api/v1/attendance/dashboard-stats",
        params={"academic_year_id": ids["ay_id"]},
        headers=hdrs,
    )
    assert after_stats.status_code == 200
    assert after_stats.json()["total_students"] == 2
    assert after_stats.json()["defaulter_count"] == 2


def test_create_student_and_promotion_invalidate_warm_dashboard_cache(cached_lifecycle_env):
    client, ids = cached_lifecycle_env
    hdrs = _login_headers(client)

    warm_stats = client.get(
        "/api/v1/attendance/dashboard-stats",
        params={"academic_year_id": ids["ay_id"]},
        headers=hdrs,
    )
    assert warm_stats.status_code == 200
    assert warm_stats.json()["total_students"] == 3

    created = client.post(
        "/api/v1/students/",
        json={
            "name_en": "New Joiner",
            "name_gu": "ન",
            "dob": "2019-04-01",
            "gender": "M",
            "class_id": ids["cls_id"],
            "father_name": "Father Four",
            "contact": "9876543204",
            "admission_date": "2025-07-01",
            "academic_year_id": ids["ay_id"],
        },
        headers=hdrs,
    )
    assert created.status_code == 201, created.text

    after_create = client.get(
        "/api/v1/attendance/dashboard-stats",
        params={"academic_year_id": ids["ay_id"]},
        headers=hdrs,
    )
    assert after_create.status_code == 200
    assert after_create.json()["total_students"] == 4

    promote_res = client.post(
        f"/api/v1/yearend/promote/{ids['cls_id']}",
        json={"new_academic_year_id": ids["next_ay_id"], "force": True},
        headers=hdrs,
    )
    assert promote_res.status_code == 200, promote_res.text

    # Warm target-year defaulters after promotion carry-forward arrears, then undo
    warm_next_def = client.get(
        "/api/v1/fees/defaulters",
        params={"academic_year_id": ids["next_ay_id"]},
        headers=hdrs,
    )
    assert warm_next_def.status_code == 200
    assert len(warm_next_def.json()) >= 3

    undo_res = client.post(
        f"/api/v1/yearend/promote/{ids['cls_id']}/undo",
        json={"new_academic_year_id": ids["next_ay_id"]},
        headers=hdrs,
    )
    assert undo_res.status_code == 200, undo_res.text

    after_undo_def = client.get(
        "/api/v1/fees/defaulters",
        params={"academic_year_id": ids["next_ay_id"]},
        headers=hdrs,
    )
    assert after_undo_def.status_code == 200
    assert after_undo_def.json() == []
