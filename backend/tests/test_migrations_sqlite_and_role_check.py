from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError


BACKEND_DIR = Path(__file__).resolve().parents[1]


def test_alembic_upgrade_head_on_blank_sqlite_and_tight_users_role_check(tmp_path, monkeypatch):
    db_path = tmp_path / "blank_migration_test.db"
    db_url = f"sqlite:///{db_path}"
    monkeypatch.setenv("DATABASE_URL", db_url)
    monkeypatch.setenv("SECRET_KEY", "test-secret-key-for-migrations-at-least-32-chars")

    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    cfg.set_main_option("sqlalchemy.url", db_url)

    command.upgrade(cfg, "head")

    engine = create_engine(db_url)
    with engine.begin() as conn:
        branches = conn.execute(text("SELECT name FROM branches")).fetchall()
        assert all("Iqra English Medium School" not in (row[0] or "") for row in branches), (
            f"Hardcoded school name found in seeded branches: {branches}"
        )

        # users_role_check must accept valid roles and reject removed 'student' role
        with pytest.raises(IntegrityError):
            conn.execute(
                text(
                    "INSERT INTO users (name, email, password_hash, role, is_active, two_factor_enabled, auth_version) "
                    "VALUES ('Bad Student User', 'badstudent@test.com', 'hash', 'student', 1, 0, 1)"
                )
            )
    engine.dispose()
