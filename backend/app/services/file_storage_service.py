import os
import secrets
import mimetypes
from pathlib import Path
from typing import Tuple

import httpx
from fastapi import HTTPException, UploadFile, status

from app.core.config import settings

# Configuration
UPLOAD_DIR = os.getenv("HOMEWORK_UPLOAD_DIR", "uploads/homework")
MAX_FILE_SIZE = 20 * 1024 * 1024  # 20 MB
BLOB_API_BASE = "https://blob.vercel-storage.com"
BLOB_API_VERSION = "7"

ALLOWED_MIME_TYPES = {
    "application/pdf",
    "image/jpeg",
    "image/jpg",
    "image/png",
    "image/webp",
    "application/msword",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/vnd.ms-excel",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "application/zip",
    "application/x-zip-compressed",
    "text/plain",
}


class FileStorageService:
    """Stores homework attachments in Vercel Blob (private) when configured, else local disk."""

    def __init__(self, base_dir: str = UPLOAD_DIR):
        self._default_base_dir = Path(base_dir)
        self.base_dir = self._default_base_dir
        self.base_dir.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def is_remote_path(path_or_url: str) -> bool:
        return bool(path_or_url and path_or_url.startswith(("https://", "http://")))

    def _blob_token(self) -> str | None:
        # Tests that override `base_dir` expect local filesystem storage.
        if self.base_dir != self._default_base_dir:
            return None
        return settings.BLOB_READ_WRITE_TOKEN or os.getenv("BLOB_READ_WRITE_TOKEN")

    def validate_file(self, file: UploadFile, content: bytes) -> Tuple[str, str]:
        if len(content) > MAX_FILE_SIZE:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail=f"File size exceeds maximum permitted limit of {MAX_FILE_SIZE // (1024*1024)}MB.",
            )

        file_name = file.filename or "upload"
        mime_type = file.content_type or mimetypes.guess_type(file_name)[0] or "application/octet-stream"
        if mime_type not in ALLOWED_MIME_TYPES:
            raise HTTPException(
                status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
                detail=f"File type '{mime_type}' is not allowed. Supported formats: PDF, images (JPEG, PNG, WebP), Word, Excel, ZIP, Text.",
            )

        return file_name, mime_type

    def save_file(self, homework_id: int, file: UploadFile, content: bytes) -> Tuple[str, str, int, str]:
        file_name, mime_type = self.validate_file(file, content)

        ext = Path(file_name).suffix
        safe_token = secrets.token_hex(12)
        relative_path = f"{homework_id}/{safe_token}{ext}"

        token = self._blob_token()
        if token:
            blob_pathname = f"homework/{relative_path}"
            resp = httpx.put(
                f"{BLOB_API_BASE}/{blob_pathname}",
                headers={
                    "Authorization": f"Bearer {token}",
                    "x-api-version": BLOB_API_VERSION,
                    "x-vercel-blob-access": "private",
                    "x-add-random-suffix": "0",
                    "Content-Type": mime_type,
                },
                content=content,
                timeout=30.0,
            )
            if resp.status_code >= 400:
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail="Failed to store attachment in Vercel Blob.",
                )
            blob_url = resp.json().get("url")
            if not blob_url:
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail="Invalid response from Vercel Blob storage.",
                )
            return file_name, blob_url, len(content), mime_type

        target_dir = self.base_dir / str(homework_id)
        target_dir.mkdir(parents=True, exist_ok=True)
        full_path = self.base_dir / relative_path

        with open(full_path, "wb") as f:
            f.write(content)

        return file_name, relative_path, len(content), mime_type

    def get_full_path(self, relative_path: str) -> Path:
        base_resolved = self.base_dir.resolve()
        full_path = (base_resolved / relative_path).resolve()
        # Security: Prevent path traversal (handles sibling-prefix bypasses like homework_evil/)
        if not full_path.is_relative_to(base_resolved):
            raise HTTPException(status_code=400, detail="Invalid file path.")
        if not full_path.exists():
            raise HTTPException(status_code=404, detail="Attachment file not found on disk.")
        return full_path

    def read_remote_bytes(self, blob_url: str) -> bytes:
        token = settings.BLOB_READ_WRITE_TOKEN or os.getenv("BLOB_READ_WRITE_TOKEN")
        if not token:
            raise HTTPException(status_code=500, detail="Blob storage token is not configured.")
        resp = httpx.get(
            blob_url,
            headers={"Authorization": f"Bearer {token}"},
            timeout=30.0,
        )
        if resp.status_code == 404:
            raise HTTPException(status_code=404, detail="Attachment file not found in Blob storage.")
        if resp.status_code >= 400:
            raise HTTPException(status_code=502, detail="Failed to retrieve attachment from Blob storage.")
        return resp.content

    def delete_file(self, relative_path: str) -> bool:
        if self.is_remote_path(relative_path):
            token = settings.BLOB_READ_WRITE_TOKEN or os.getenv("BLOB_READ_WRITE_TOKEN")
            if not token:
                return False
            try:
                resp = httpx.post(
                    f"{BLOB_API_BASE}/delete",
                    headers={
                        "Authorization": f"Bearer {token}",
                        "x-api-version": BLOB_API_VERSION,
                    },
                    json={"urls": [relative_path]},
                    timeout=15.0,
                )
                return resp.status_code < 400
            except Exception:
                return False

        try:
            full_path = self.get_full_path(relative_path)
            if full_path.exists():
                full_path.unlink()
                return True
        except Exception:
            pass
        return False


file_storage_service = FileStorageService()
