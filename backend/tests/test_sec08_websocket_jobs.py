import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from starlette.websockets import WebSocketDisconnect

import app.main as main_module
from app.core.database import Base, get_db
from app.core.security import create_access_token, get_password_hash
from app.main import app
from app.models.base_models import OperationJob, OperationJobStatusEnum, User


@pytest.fixture()
def ws_env():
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

    prev_db = app.dependency_overrides.get(get_db)
    prev_session_local = main_module.SessionLocal
    app.dependency_overrides[get_db] = _override_db
    main_module.SessionLocal = TestingSessionLocal
    Base.metadata.create_all(bind=engine)

    db = TestingSessionLocal()
    owner = User(
        name="Owner Teacher",
        email="ws-owner@test.com",
        password_hash=get_password_hash("Pass123!"),
        role="teacher",
        is_active=True,
        auth_version=1,
    )
    other = User(
        name="Other Teacher",
        email="ws-other@test.com",
        password_hash=get_password_hash("Pass123!"),
        role="teacher",
        is_active=True,
        auth_version=1,
    )
    admin = User(
        name="Principal",
        email="ws-admin@test.com",
        password_hash=get_password_hash("Pass123!"),
        role="admin",
        is_active=True,
        auth_version=1,
    )
    db.add_all([owner, other, admin])
    db.flush()

    job = OperationJob(
        job_type="yearend-promotion",
        status=OperationJobStatusEnum.completed,
        actor_user_id=owner.id,
        progress=100,
        result={"promoted": 5, "retained": 1},
    )
    db.add(job)
    db.commit()

    ids = {
        "owner_id": owner.id,
        "other_id": other.id,
        "admin_id": admin.id,
        "job_id": job.id,
    }
    db.close()

    with TestClient(app) as client:
        yield client, TestingSessionLocal, ids

    Base.metadata.drop_all(bind=engine)
    main_module.SessionLocal = prev_session_local
    if prev_db is None:
        app.dependency_overrides.pop(get_db, None)
    else:
        app.dependency_overrides[get_db] = prev_db
    engine.dispose()


def test_websocket_streams_job_progress_enforces_ownership_and_checks_auth_version(ws_env):
    client, SessionLocal, ids = ws_env

    owner_token = create_access_token(ids["owner_id"], role="teacher", extra_claims={"av": 1})
    other_token = create_access_token(ids["other_id"], role="teacher", extra_claims={"av": 1})
    admin_token = create_access_token(ids["admin_id"], role="admin", extra_claims={"av": 1})

    # 1. Owner receives streamed progress and completed result cleanly
    with client.websocket_connect(f"/ws/jobs/{ids['job_id']}?token={owner_token}") as ws:
        payload = ws.receive_json()
        assert payload["id"] == ids["job_id"]
        assert payload["progress"] == 100
        assert payload["status"] == "completed"

    # 2. Admin can also watch job stream
    with client.websocket_connect(f"/ws/jobs/{ids['job_id']}?token={admin_token}") as ws:
        payload = ws.receive_json()
        assert payload["status"] == "completed"

    # 3. Unrelated non-admin user is denied (not_found / close 1008)
    with client.websocket_connect(f"/ws/jobs/{ids['job_id']}?token={other_token}") as ws:
        msg = ws.receive_json()
        assert msg["status"] == "not_found"

    # 4. Stale auth_version token after password reset / role change MUST be rejected
    with SessionLocal() as db:
        owner = db.query(User).filter_by(id=ids["owner_id"]).one()
        owner.auth_version = 2
        db.commit()

    rejected = False
    try:
        with client.websocket_connect(f"/ws/jobs/{ids['job_id']}?token={owner_token}") as ws:
            ws.receive_json()
    except WebSocketDisconnect:
        rejected = True
    assert rejected is True, "Stale auth_version JWT was accepted by /ws/jobs websocket!"
