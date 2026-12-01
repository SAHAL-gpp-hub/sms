from datetime import date
from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base, get_db
from app.core.security import get_password_hash
from app.main import app
from app.models.base_models import AcademicYear, Class, User, YearStatusEnum


@pytest.fixture()
def imp01_env():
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
        label="2025-26", start_date=date(2025, 6, 1), end_date=date(2026, 3, 31),
        is_current=True, status=YearStatusEnum.active,
    )
    db.add(ay)
    db.flush()
    cls = Class(name="4", division="A", academic_year_id=ay.id)
    db.add(cls)
    db.flush()
    admin = User(
        name="Principal", email="imp01-admin@test.com",
        password_hash=get_password_hash("Pass123!"), role="admin", is_active=True,
    )
    db.add(admin)
    db.commit()
    db.close()

    with TestClient(app) as client:
        yield client

    Base.metadata.drop_all(bind=engine)
    if prev is None:
        app.dependency_overrides.pop(get_db, None)
    else:
        app.dependency_overrides[get_db] = prev
    engine.dispose()


def _bannered_xlsx_bytes() -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.merge_cells("A1:J1")
    ws.append(["Iqra School — Student Bulk Import Template Banner (Row 1)"])
    ws.append(["gr_number", "name_en", "name_gu", "dob", "gender", "class_name", "division", "father_name", "contact", "admission_date"])
    ws.append(["GRIMP001", "Aarav Banner", "આરવ", "2016-05-12", "M", "4", "A", "Rakesh Banner", "9876549001", "2025-06-01"])
    ws.append(["GRIMP002", "Diya Banner", "દિયા", "2016-08-20", "F", "4", "A", "Mahesh Banner", "9876549002", "2025-06-01"])
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_bannered_xlsx_auto_detects_row2_headers_and_produces_ready_rows(imp01_env):
    client = imp01_env
    tok = client.post("/api/v1/auth/login", data={"username": "imp01-admin@test.com", "password": "Pass123!"}).json()["access_token"]
    hdrs = {"Authorization": f"Bearer {tok}"}

    res = client.post(
        "/api/v1/imports/students/preview",
        headers=hdrs,
        files={
            "file": (
                "bannered_students.xlsx",
                _bannered_xlsx_bytes(),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
        data={"create_missing_classes": "false"},
    )
    assert res.status_code == 200, res.text
    summary = res.json()["summary"]
    assert summary["ready_rows"] == 2, f"Bannered XLSX failed to detect row-2 headers: {res.json()}"
    assert summary["invalid_rows"] == 0, res.json()

    # Also verify built-in sample XLSX (Row 1 banner, Row 2 headers, Row 3 human hints, Row 4 sample) parses cleanly
    sample_res = client.get("/api/v1/imports/students/sample", headers=hdrs)
    assert sample_res.status_code == 200
    prev_sample = client.post(
        "/api/v1/imports/students/preview",
        headers=hdrs,
        files={
            "file": (
                "sample.xlsx",
                sample_res.content,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
        data={"create_missing_classes": "true"},
    )
    assert prev_sample.status_code == 200, prev_sample.text
    assert prev_sample.json()["summary"]["ready_rows"] >= 1, prev_sample.json()
