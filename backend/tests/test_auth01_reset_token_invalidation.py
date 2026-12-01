from datetime import date
from urllib.parse import parse_qs, urlparse

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import sessionmaker

from app.core.database import Base, get_db
from app.core.security import get_password_hash
from app.main import BACKEND_ROOT, app
from app.models.base_models import NotificationOutbox, PasswordResetToken, User


SQLALCHEMY_TEST_URL = "sqlite:///./test_auth01_reset.db"
engine = create_engine(SQLALCHEMY_TEST_URL, connect_args={"check_same_thread": False})
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def _override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture(scope="module", autouse=True)
def setup_database():
    previous_override = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = _override_get_db
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)

    db = TestingSessionLocal()
    user = User(
        name="Reset Test User",
        email="reset.user@test.com",
        password_hash=get_password_hash("InitialPass123!"),
        role="teacher",
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.close()

    yield

    Base.metadata.drop_all(bind=engine)
    if previous_override is None:
        app.dependency_overrides.pop(get_db, None)
    else:
        app.dependency_overrides[get_db] = previous_override
    engine.dispose()


@pytest.fixture
def client():
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c


def _extract_reset_token_from_outbox(db, email: str) -> str:
    row = (
        db.query(NotificationOutbox)
        .filter_by(destination=email)
        .order_by(NotificationOutbox.id.desc())
        .first()
    )
    assert row is not None, "Expected password reset notification outbox entry"
    payload = row.payload or {}
    link = payload.get("reset_link") or ""
    if "token=" not in link and row.body and "token=" in row.body:
        for part in row.body.split():
            if "token=" in part:
                link = part
                break
    parsed = urlparse(link)
    token = parse_qs(parsed.query).get("token", [None])[0]
    assert token, f"Could not extract reset token from outbox row: link={link!r}"
    return token


def test_forgot_and_reset_password_returns_200_and_invalidates_old_sessions(client: TestClient):
    # 1. Login before password reset to obtain old JWT + refresh cookie
    login_res = client.post(
        "/api/v1/auth/login",
        data={"username": "reset.user@test.com", "password": "InitialPass123!"},
    )
    assert login_res.status_code == 200, login_res.text
    old_token = login_res.json()["access_token"]
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {old_token}"}).status_code == 200

    # 2. Request password reset
    forgot_res = client.post(
        "/api/v1/auth/forgot-password",
        json={"username_or_email": "reset.user@test.com"},
    )
    assert forgot_res.status_code == 202, forgot_res.text

    db = TestingSessionLocal()
    try:
        reset_row = db.query(PasswordResetToken).order_by(PasswordResetToken.id.desc()).first()
        assert reset_row is not None
        raw_reset_token = _extract_reset_token_from_outbox(db, "reset.user@test.com")
    finally:
        db.close()

    # 3. Reset password must return 200 (fails with 500 on naive vs aware datetime comparison)
    reset_res = client.post(
        "/api/v1/auth/reset-password",
        json={"token": raw_reset_token, "new_password": "UpdatedPass456!"},
    )
    assert reset_res.status_code == 200, reset_res.text

    # 4. Pre-reset access JWT AND old refresh cookie must both return 401
    old_me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {old_token}"})
    assert old_me.status_code == 401, f"Old JWT should be rejected after reset, got {old_me.status_code}"

    old_refresh = client.post("/api/v1/auth/refresh")
    assert old_refresh.status_code == 401, f"Old refresh cookie should be rejected after reset, got {old_refresh.status_code}"

    # 5. Re-login with new password must succeed immediately (even in same second)
    new_login = client.post(
        "/api/v1/auth/login",
        data={"username": "reset.user@test.com", "password": "UpdatedPass456!"},
    )
    assert new_login.status_code == 200, new_login.text
    new_token = new_login.json()["access_token"]
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {new_token}"}).status_code == 200


def test_alembic_upgrade_head_on_sqlite_adds_auth_version(tmp_path):
    from sqlalchemy import text

    db_file = tmp_path / "alembic_auth01.db"
    seed_engine = create_engine(f"sqlite:///{db_file}")
    try:
        with seed_engine.begin() as conn:
            conn.execute(text(
                """
                CREATE TABLE users (
                    id INTEGER PRIMARY KEY,
                    name VARCHAR(100) NOT NULL,
                    email VARCHAR(100) NOT NULL UNIQUE,
                    password_hash VARCHAR(255) NOT NULL,
                    role VARCHAR(20),
                    is_active BOOLEAN
                )
                """
            ))
            conn.execute(text(
                "INSERT INTO users (id, name, email, password_hash, role, is_active) VALUES (1, 'Seed User', 'seed@test.com', 'hash', 'admin', 1)"
            ))
    finally:
        seed_engine.dispose()

    alembic_cfg = Config(str(BACKEND_ROOT / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(BACKEND_ROOT / "migrations"))
    alembic_cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_file}")
    command.stamp(alembic_cfg, "2f325efca3fe")
    command.upgrade(alembic_cfg, "head")

    check_engine = create_engine(f"sqlite:///{db_file}")
    try:
        cols = {c["name"] for c in inspect(check_engine).get_columns("users")}
        assert "auth_version" in cols, f"Expected auth_version column on users table, got {sorted(cols)}"
        with check_engine.connect() as conn:
            val = conn.execute(text("SELECT auth_version FROM users WHERE id=1")).scalar()
            assert val == 1
    finally:
        check_engine.dispose()

    # Verify downgrade + re-upgrade on SQLite works cleanly
    command.downgrade(alembic_cfg, "2f325efca3fe")
    check_engine2 = create_engine(f"sqlite:///{db_file}")
    try:
        cols_after_down = {c["name"] for c in inspect(check_engine2).get_columns("users")}
        assert "auth_version" not in cols_after_down
    finally:
        check_engine2.dispose()
    command.upgrade(alembic_cfg, "head")

    # Verify PostgreSQL offline DDL compiles cleanly
    import contextlib
    import io

    pg_sql = io.StringIO()
    pg_cfg = Config(str(BACKEND_ROOT / "alembic.ini"))
    pg_cfg.set_main_option("script_location", str(BACKEND_ROOT / "migrations"))
    pg_cfg.set_main_option("sqlalchemy.url", "postgresql://sms_user:sms_pass@localhost:5432/school_sms")
    with contextlib.redirect_stdout(pg_sql):
        command.upgrade(pg_cfg, "2f325efca3fe:w5x6y7z8a9b0", sql=True)
    rendered_pg = pg_sql.getvalue()
    assert "ALTER TABLE users ADD COLUMN auth_version" in rendered_pg
