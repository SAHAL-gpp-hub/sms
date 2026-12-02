import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base, get_db
from app.core.security import get_password_hash
from app.main import app
from app.models.base_models import DataAuditActionEnum, DataAuditLog, User


@pytest.fixture()
def admin_flow_env():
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
    primary_admin = User(
        name="Primary Principal",
        email="primary-admin@test.com",
        password_hash=get_password_hash("Principal@123"),
        role="admin",
        is_active=True,
        auth_version=1,
    )
    teacher = User(
        name="Teacher User",
        email="wf-teacher@test.com",
        password_hash=get_password_hash("Teacher@123"),
        role="teacher",
        is_active=True,
        auth_version=1,
    )
    db.add_all([primary_admin, teacher])
    db.commit()
    ids = {"admin_id": primary_admin.id, "teacher_id": teacher.id}
    db.close()

    with TestClient(app) as client:
        yield client, TestingSessionLocal, ids

    Base.metadata.drop_all(bind=engine)
    if prev is None:
        app.dependency_overrides.pop(get_db, None)
    else:
        app.dependency_overrides[get_db] = prev
    engine.dispose()


def test_secondary_admin_creation_is_admin_only_audited_and_preserves_generic_user_guard(admin_flow_env):
    client, SessionLocal, ids = admin_flow_env

    admin_tok = client.post(
        "/api/v1/auth/login",
        data={"username": "primary-admin@test.com", "password": "Principal@123"},
    ).json()["access_token"]
    teacher_tok = client.post(
        "/api/v1/auth/login",
        data={"username": "wf-teacher@test.com", "password": "Teacher@123"},
    ).json()["access_token"]

    admin_hdrs = {"Authorization": f"Bearer {admin_tok}"}
    teacher_hdrs = {"Authorization": f"Bearer {teacher_tok}"}

    # 1. Generic user creation still blocks role="admin"
    generic_admin = client.post(
        "/api/v1/admin/users",
        json={"name": "Bypass Admin", "email": "bypass@test.com", "password": "Password123!", "role": "admin"},
        headers=admin_hdrs,
    )
    assert generic_admin.status_code == 403, generic_admin.text

    # 2. Non-admin cannot call dedicated secondary-admin creation endpoint
    teacher_try = client.post(
        "/api/v1/admin/secondary-admins",
        json={"name": "Rogue Admin", "email": "rogue@test.com", "password": "Password123!", "reason": "Unauthorized"},
        headers=teacher_hdrs,
    )
    assert teacher_try.status_code == 403, teacher_try.text

    # 3. Admin creates a secondary admin via dedicated audited endpoint
    res = client.post(
        "/api/v1/admin/secondary-admins",
        json={
            "name": "Vice Principal",
            "email": "vice-principal@test.com",
            "password": "SecondaryAdmin@123",
            "reason": "Delegate fee & operations duties",
        },
        headers=admin_hdrs,
    )
    assert res.status_code == 201, res.text
    created = res.json()
    assert created["role"] == "admin"
    assert created["is_active"] is True

    # 4. DataAuditLog recorded actor -> created secondary admin
    with SessionLocal() as db:
        audit_row = (
            db.query(DataAuditLog)
            .filter_by(table_name="users", record_id=created["id"], action=DataAuditActionEnum.create)
            .first()
        )
        assert audit_row is not None, "Expected DataAuditLog create entry for secondary admin"
        assert audit_row.user_id == ids["admin_id"]

    # 5. Secondary admin can log in immediately
    sec_login = client.post(
        "/api/v1/auth/login",
        data={"username": "vice-principal@test.com", "password": "SecondaryAdmin@123"},
    )
    assert sec_login.status_code == 200, sec_login.text
    assert sec_login.json()["role"] == "admin"
