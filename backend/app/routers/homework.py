from datetime import date
from typing import List, Optional
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.routers.auth import get_current_user, get_current_user_flexible, require_role, CurrentUser
from app.schemas.homework import (
    AttachmentResponse,
    CompletionResponse,
    HomeworkCreate,
    HomeworkListResponse,
    HomeworkResponse,
    HomeworkSummaryResponse,
    HomeworkUpdate,
)
from app.services.homework_service import homework_service
from app.services.file_storage_service import file_storage_service
from app.models.base_models import HomeworkAttachment

router = APIRouter(prefix="/api/v1/homework", tags=["homework"])


@router.post("", response_model=HomeworkResponse, status_code=status.HTTP_201_CREATED)
def create_homework(
    data: HomeworkCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: CurrentUser = Depends(require_role("admin", "teacher")),
):
    ip_address = request.client.host if request.client else None
    return homework_service.create_homework(
        db=db,
        user_id=current_user.id,
        user_role=current_user.role,
        data=data,
        ip_address=ip_address,
    )


@router.get("", response_model=HomeworkListResponse)
def list_homework(
    academic_year_id: int = Query(...),
    class_id: Optional[int] = Query(None),
    subject_id: Optional[int] = Query(None),
    status: Optional[str] = Query(None),
    due_date_from: Optional[date] = Query(None),
    due_date_to: Optional[date] = Query(None),
    cursor: Optional[int] = Query(None),
    size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: CurrentUser = Depends(require_role("admin", "teacher")),
):
    items, next_cursor, has_more, total = homework_service.list_homework_for_teacher(
        db=db,
        user_id=current_user.id,
        user_role=current_user.role,
        academic_year_id=academic_year_id,
        class_id=class_id,
        subject_id=subject_id,
        status_filter=status,
        due_date_from=due_date_from,
        due_date_to=due_date_to,
        cursor=cursor,
        limit=size,
    )
    return {
        "items": items,
        "next_cursor": str(next_cursor) if next_cursor else None,
        "has_more": has_more,
        "total": total,
    }


@router.get("/summary", response_model=HomeworkSummaryResponse)
def get_homework_summary(
    academic_year_id: int = Query(...),
    db: Session = Depends(get_db),
    current_user: CurrentUser = Depends(require_role("admin", "teacher")),
):
    return homework_service.get_teacher_homework_summary(
        db=db,
        teacher_id=current_user.id,
        user_role=current_user.role,
        academic_year_id=academic_year_id,
    )


@router.get("/{homework_id}", response_model=HomeworkResponse)
def get_homework(
    homework_id: int,
    db: Session = Depends(get_db),
    current_user: CurrentUser = Depends(get_current_user),
):
    return homework_service.get_homework_by_id(db, homework_id)


@router.put("/{homework_id}", response_model=HomeworkResponse)
def update_homework(
    homework_id: int,
    data: HomeworkUpdate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: CurrentUser = Depends(require_role("admin", "teacher")),
):
    ip_address = request.client.host if request.client else None
    return homework_service.update_homework(
        db=db,
        homework_id=homework_id,
        user_id=current_user.id,
        user_role=current_user.role,
        data=data,
        ip_address=ip_address,
    )


@router.post("/{homework_id}/archive")
def archive_homework(
    homework_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: CurrentUser = Depends(require_role("admin", "teacher")),
):
    ip_address = request.client.host if request.client else None
    homework_service.archive_homework(
        db=db,
        homework_id=homework_id,
        user_id=current_user.id,
        user_role=current_user.role,
        ip_address=ip_address,
    )
    return {"status": "archived"}


@router.post("/{homework_id}/reopen")
def reopen_homework(
    homework_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: CurrentUser = Depends(require_role("admin", "teacher")),
):
    ip_address = request.client.host if request.client else None
    homework_service.reopen_homework(
        db=db,
        homework_id=homework_id,
        user_id=current_user.id,
        user_role=current_user.role,
        ip_address=ip_address,
    )
    return {"status": "published"}


@router.delete("/{homework_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_homework(
    homework_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: CurrentUser = Depends(require_role("admin", "teacher")),
):
    ip_address = request.client.host if request.client else None
    homework_service.delete_homework(
        db=db,
        homework_id=homework_id,
        user_id=current_user.id,
        user_role=current_user.role,
        ip_address=ip_address,
    )


@router.post("/{homework_id}/attachments", response_model=AttachmentResponse, status_code=status.HTTP_201_CREATED)
async def upload_attachment(
    homework_id: int,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: CurrentUser = Depends(require_role("admin", "teacher")),
):
    homework = homework_service.get_homework_by_id(db, homework_id)
    if current_user.role != "admin" and homework.teacher_id != current_user.id:
        raise HTTPException(status_code=403, detail="Permission denied.")

    content = await file.read()
    original_name, rel_path, file_size, mime_type = file_storage_service.save_file(
        homework_id=homework_id, file=file, content=content
    )

    attachment = HomeworkAttachment(
        homework_id=homework_id,
        file_name=original_name,
        file_path=rel_path,
        file_size=file_size,
        mime_type=mime_type,
        scan_status="clean",  # Default clean (async quarantine optional)
    )
    db.add(attachment)
    db.commit()
    db.refresh(attachment)

    return attachment


@router.get("/attachments/{attachment_id}/download")
def download_attachment(
    attachment_id: int,
    db: Session = Depends(get_db),
    current_user: CurrentUser = Depends(get_current_user_flexible),
):
    attachment = db.query(HomeworkAttachment).filter(HomeworkAttachment.id == attachment_id).first()
    if not attachment:
        raise HTTPException(status_code=404, detail="Attachment not found.")

    full_path = file_storage_service.get_full_path(attachment.file_path)
    return FileResponse(
        path=full_path,
        filename=attachment.file_name,
        media_type=attachment.mime_type,
    )


@router.get("/{homework_id}/completions")
def get_homework_completions(
    homework_id: int,
    db: Session = Depends(get_db),
    current_user: CurrentUser = Depends(require_role("admin", "teacher")),
):
    return homework_service.get_completion_stats_for_homework(db, homework_id)
