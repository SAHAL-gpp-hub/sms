from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app
from app.services.file_storage_service import FileStorageService


def test_heartbeat_requires_cron_secret_and_runs_tasks(monkeypatch):
    client = TestClient(app)

    monkeypatch.setattr(settings, "CRON_SECRET", None)
    resp = client.get("/api/v1/internal/heartbeat")
    assert resp.status_code == 503

    monkeypatch.setattr(settings, "CRON_SECRET", "super-secret-cron-token")
    resp = client.get("/api/v1/internal/heartbeat")
    assert resp.status_code == 401

    resp = client.get(
        "/api/v1/internal/heartbeat",
        headers={"Authorization": "Bearer wrong-token"},
    )
    assert resp.status_code == 401

    monkeypatch.setattr("app.main.check_db_connection", lambda: True)
    monkeypatch.setattr("app.main._cleanup_expired_tokens_once", lambda: (2, 1))
    called = []
    monkeypatch.setattr("app.main.process_pending_notifications_once", lambda limit=20: called.append(limit))

    resp = client.get(
        "/api/v1/internal/heartbeat",
        headers={"Authorization": "Bearer super-secret-cron-token"},
    )
    assert resp.status_code == 200
    assert resp.json() == {
        "status": "ok",
        "db_connected": True,
        "cleaned_blocklist": 2,
        "cleaned_resets": 1,
    }
    assert called == [20]


def test_file_storage_service_blob_put_read_delete(monkeypatch, tmp_path):
    service = FileStorageService(base_dir=str(tmp_path / "hw"))
    monkeypatch.setattr(settings, "BLOB_READ_WRITE_TOKEN", "vercel_blob_rw_test_token")

    put_resp = MagicMock(status_code=200)
    put_resp.json.return_value = {"url": "https://store.private.blob.vercel-storage.com/homework/9/abc.pdf"}
    put_mock = MagicMock(return_value=put_resp)
    monkeypatch.setattr("app.services.file_storage_service.httpx.put", put_mock)

    upload = SimpleNamespace(filename="sheet.pdf", content_type="application/pdf")
    name, stored_url, size, mime = service.save_file(9, upload, b"%PDF-1.4")
    assert name == "sheet.pdf"
    assert stored_url == "https://store.private.blob.vercel-storage.com/homework/9/abc.pdf"
    assert size == 8
    assert mime == "application/pdf"
    assert service.is_remote_path(stored_url) is True
    assert put_mock.call_args.kwargs["headers"]["x-vercel-blob-access"] == "private"

    get_resp = MagicMock(status_code=200, content=b"%PDF-1.4")
    get_mock = MagicMock(return_value=get_resp)
    monkeypatch.setattr("app.services.file_storage_service.httpx.get", get_mock)
    assert service.read_remote_bytes(stored_url) == b"%PDF-1.4"
    assert get_mock.call_args.kwargs["headers"]["Authorization"] == "Bearer vercel_blob_rw_test_token"

    del_resp = MagicMock(status_code=200)
    del_mock = MagicMock(return_value=del_resp)
    monkeypatch.setattr("app.services.file_storage_service.httpx.post", del_mock)
    assert service.delete_file(stored_url) is True
    assert del_mock.call_args.kwargs["json"] == {"urls": [stored_url]}

    # Overriding base_dir forces local disk fallback (preserving test fixtures)
    service.base_dir = Path(tmp_path / "override")
    assert service._blob_token() is None
