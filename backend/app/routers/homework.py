from datetime import date, timedelta
from typing import List, Optional
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, Response, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import create_access_token
from app.routers.auth import (
    CurrentUser,
    _authenticate_token,
    get_current_user,
    oauth2_scheme_optional,
    require_role,
)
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
from app.models.base_models import (
    Enrollment,
    EnrollmentStatusEnum,
    HomeworkAttachment,
    TeacherClassAssignment,
)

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
    current_user: CurrentUser = Depends(require_role("admin", "teacher", "parent")),
):
    homework = homework_service.get_homework_by_id(db, homework_id)
    return _ensure_homework_access(db, current_user, homework)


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


_HOMEWORK_DOWNLOAD_TOKEN_TTL = 60


def _ensure_homework_access(
    db: Session,
    current_user: CurrentUser,
    homework,
):
    if current_user.role == "admin":
        return homework
    if current_user.role == "teacher":
        if homework.teacher_id == current_user.id:
            return homework
        assigned = (
            db.query(TeacherClassAssignment.id)
            .filter_by(
                teacher_id=current_user.id,
                class_id=homework.class_id,
                academic_year_id=homework.academic_year_id,
            )
            .first()
        )
        if assigned:
            return homework
    elif current_user.role == "parent":
        if homework.status == "published" and current_user.linked_student_ids:
            enrolled = (
                db.query(Enrollment.id)
                .filter(
                    Enrollment.student_id.in_(current_user.linked_student_ids),
                    Enrollment.class_id == homework.class_id,
                    Enrollment.academic_year_id == homework.academic_year_id,
                    Enrollment.status == EnrollmentStatusEnum.active,
                )
                .first()
            )
            if enrolled:
                return homework
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="You do not have access to this homework.",
    )


def _ensure_homework_attachment_access(
    db: Session,
    current_user: CurrentUser,
    attachment: HomeworkAttachment,
):
    homework = homework_service.get_homework_by_id(db, attachment.homework_id)
    return _ensure_homework_access(db, current_user, homework)


@router.get("/attachments/{attachment_id}/token")
def get_attachment_download_token(
    attachment_id: int,
    db: Session = Depends(get_db),
    current_user: CurrentUser = Depends(require_role("admin", "teacher", "parent")),
):
    attachment = db.query(HomeworkAttachment).filter(HomeworkAttachment.id == attachment_id).first()
    if not attachment:
        raise HTTPException(status_code=404, detail="Attachment not found.")

    _ensure_homework_attachment_access(db, current_user, attachment)
    resource = f"attachment:{attachment_id}"
    token = create_access_token(
        subject=current_user.id,
        role=current_user.role,
        expires_delta=timedelta(seconds=_HOMEWORK_DOWNLOAD_TOKEN_TTL),
        extra_claims={
            "typ": "homework-download",
            "resource": resource,
            "av": current_user.auth_version,
        },
    )
    return {"token": token, "expires_in": _HOMEWORK_DOWNLOAD_TOKEN_TTL, "resource": resource}


@router.get("/attachments/{attachment_id}/download")
def download_attachment(
    attachment_id: int,
    token_param: Optional[str] = Query(None, alias="token"),
    token_header: Optional[str] = Depends(oauth2_scheme_optional),
    db: Session = Depends(get_db),
):
    if token_header:
        current_user = _authenticate_token(token_header, db)
    elif token_param:
        current_user = _authenticate_token(
            token_param,
            db,
            expected_typ="homework-download",
            expected_resource=f"attachment:{attachment_id}",
        )
    else:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )

    attachment = db.query(HomeworkAttachment).filter(HomeworkAttachment.id == attachment_id).first()
    if not attachment:
        raise HTTPException(status_code=404, detail="Attachment not found.")

    _ensure_homework_attachment_access(db, current_user, attachment)
    if file_storage_service.is_remote_path(attachment.file_path):
        data = file_storage_service.read_remote_bytes(attachment.file_path)
        safe_name = attachment.file_name.replace('"', "").replace("\r", "").replace("\n", "")
        return Response(
            content=data,
            media_type=attachment.mime_type,
            headers={"Content-Disposition": f'attachment; filename="{safe_name}"'},
        )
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
    homework = homework_service.get_homework_by_id(db, homework_id)
    _ensure_homework_access(db, current_user, homework)
    return homework_service.get_completion_stats_for_homework(
        db,
        homework_id,
        include_ip=(current_user.role == "admin"),
        homework=homework,
    )
