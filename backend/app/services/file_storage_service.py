import os
import secrets
import mimetypes
from pathlib import Path
from typing import Tuple
from fastapi import HTTPException, UploadFile, status

# Configuration
UPLOAD_DIR = os.getenv("HOMEWORK_UPLOAD_DIR", "uploads/homework")
MAX_FILE_SIZE = 20 * 1024 * 1024  # 20 MB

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
    def __init__(self, base_dir: str = UPLOAD_DIR):
        self.base_dir = Path(base_dir)
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def validate_file(self, file: UploadFile, content: bytes) -> Tuple[str, str]:
        if len(content) > MAX_FILE_SIZE:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail=f"File size exceeds maximum permitted limit of {MAX_FILE_SIZE // (1024*1024)}MB."
            )

        mime_type = file.content_type or mimetypes.guess_type(file.filename)[0] or "application/octet-stream"
        if mime_type not in ALLOWED_MIME_TYPES:
            raise HTTPException(
                status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
                detail=f"File type '{mime_type}' is not allowed. Supported formats: PDF, images (JPEG, PNG, WebP), Word, Excel, ZIP, Text."
            )

        return file.filename, mime_type

    def save_file(self, homework_id: int, file: UploadFile, content: bytes) -> Tuple[str, str, int, str]:
        file_name, mime_type = self.validate_file(file, content)
        
        # Create unique stored filename to prevent collisions & directory traversal
        ext = Path(file_name).suffix
        safe_token = secrets.token_hex(12)
        target_dir = self.base_dir / str(homework_id)
        target_dir.mkdir(parents=True, exist_ok=True)
        
        relative_path = f"{homework_id}/{safe_token}{ext}"
        full_path = self.base_dir / relative_path

        with open(full_path, "wb") as f:
            f.write(content)

        return file_name, relative_path, len(content), mime_type

    def get_full_path(self, relative_path: str) -> Path:
        full_path = (self.base_dir / relative_path).resolve()
        # Security: Prevent path traversal
        if not str(full_path).startswith(str(self.base_dir.resolve())):
            raise HTTPException(status_code=400, detail="Invalid file path.")
        if not full_path.exists():
            raise HTTPException(status_code=404, detail="Attachment file not found on disk.")
        return full_path

    def delete_file(self, relative_path: str) -> bool:
        try:
            full_path = self.get_full_path(relative_path)
            if full_path.exists():
                full_path.unlink()
                return True
        except Exception:
            pass
        return False

file_storage_service = FileStorageService()
