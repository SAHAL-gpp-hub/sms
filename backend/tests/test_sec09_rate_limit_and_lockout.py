import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.core.database import Base, get_db
from app.core.security import get_password_hash
from app.main import app
from app.models.base_models import User


SQLALCHEMY_TEST_URL = "sqlite:///./test_sec09_ratelimit.db"
engine = create_engine(SQLALCHEMY_TEST_URL, connect_args={"check_same_thread": False})
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def _override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture(autouse=True)
def disable_rate_limit():
    """Override conftest's disable_rate_limit so SlowAPI actively enforces limits here."""
    limiter = app.state.limiter
    prev_enabled = limiter.enabled
    limiter.enabled = True
    try:
        limiter.reset()
    except Exception:
        pass
    yield
    limiter.enabled = prev_enabled
    try:
        limiter.reset()
    except Exception:
        pass


@pytest.fixture(scope="module", autouse=True)
def setup_database():
    previous_override = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = _override_get_db
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)

    db = TestingSessionLocal()
    db.add_all([
        User(name="User A", email="usera.nat@test.com", password_hash=get_password_hash("UserAPass123!"), role="teacher", is_active=True),
        User(name="User B", email="userb.nat@test.com", password_hash=get_password_hash("UserBPass123!"), role="teacher", is_active=True),
    ])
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
def rate_limited_client():
    with TestClient(app) as c:
        yield c


def test_login_max_failures_is_five():
    assert settings.LOGIN_MAX_FAILURES == 5


def test_account_locks_out_after_five_failures(rate_limited_client: TestClient):
    statuses = []
    for _ in range(6):
        res = rate_limited_client.post(
            "/api/v1/auth/login",
            data={"username": "usera.nat@test.com", "password": "WrongPassword!"},
        )
        statuses.append(res.status_code)

    assert statuses[:5] == [401, 401, 401, 401, 401], f"First 5 wrong attempts must return 401: {statuses}"
    assert statuses[5] == 429, f"6th failed attempt must trigger account lockout (429): {statuses}"


def test_10_failed_logins_for_user_a_do_not_block_user_b_same_ip(rate_limited_client: TestClient):
    for _ in range(10):
        rate_limited_client.post(
            "/api/v1/auth/login",
            data={"username": "usera.nat@test.com", "password": "WrongPassword!"},
        )

    # User B behind the exact same IP (testclient) must NOT hit a shared 10/min IP cap!
    res_b = rate_limited_client.post(
        "/api/v1/auth/login",
        data={"username": "userb.nat@test.com", "password": "UserBPass123!"},
    )
    assert res_b.status_code == 200, f"User B behind same NAT was blocked: {res_b.status_code} {res_b.text}"
