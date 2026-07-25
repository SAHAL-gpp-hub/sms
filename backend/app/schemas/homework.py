from datetime import date, datetime
from typing import List, Optional
from pydantic import BaseModel, Field, HttpUrl, field_validator


class AttachmentResponse(BaseModel):
    id: int
    homework_id: int
    file_name: str
    file_path: str
    file_size: int
    mime_type: str
    scan_status: str
    uploaded_at: datetime
    download_url: Optional[str] = None

    class Config:
        from_attributes = True


class CompletionResponse(BaseModel):
    id: int
    homework_id: int
    student_id: int
    student_name: Optional[str] = None
    completed_by_user_id: int
    completed_by_name: Optional[str] = None
    completed_at: datetime
    ip_address: Optional[str] = None

    class Config:
        from_attributes = True


class HomeworkCreate(BaseModel):
    class_id: int
    subject_id: int
    academic_year_id: int
    title: str = Field(..., min_length=3, max_length=200)
    description: Optional[str] = None
    instructions: Optional[str] = None
    due_date: date
    priority: str = Field("normal", pattern="^(low|normal|high|urgent)$")
    estimated_minutes: Optional[int] = Field(None, ge=1, le=480)
    reference_links: Optional[List[str]] = None
    status: str = Field("published", pattern="^(draft|published|archived)$")

    @field_validator("due_date")
    @classmethod
    def validate_due_date(cls, v: date) -> date:
        # Avoid past due dates unless creating draft
        return v


class HomeworkUpdate(BaseModel):
    title: Optional[str] = Field(None, min_length=3, max_length=200)
    description: Optional[str] = None
    instructions: Optional[str] = None
    due_date: Optional[date] = None
    priority: Optional[str] = Field(None, pattern="^(low|normal|high|urgent)$")
    estimated_minutes: Optional[int] = Field(None, ge=1, le=480)
    reference_links: Optional[List[str]] = None
    status: Optional[str] = Field(None, pattern="^(draft|published|archived)$")


class HomeworkResponse(BaseModel):
    id: int
    teacher_id: int
    teacher_name: Optional[str] = None
    class_id: int
    class_name: Optional[str] = None
    subject_id: int
    subject_name: Optional[str] = None
    academic_year_id: int
    title: str
    description: Optional[str] = None
    instructions: Optional[str] = None
    due_date: date
    priority: str
    estimated_minutes: Optional[int] = None
    reference_links: Optional[List[str]] = None
    status: str
    is_deleted: bool
    created_at: datetime
    updated_at: datetime
    attachments: List[AttachmentResponse] = []
    total_students: Optional[int] = 0
    completed_count: Optional[int] = 0
    is_completed_by_me: Optional[bool] = False
    my_completion: Optional[CompletionResponse] = None

    class Config:
        from_attributes = True


class HomeworkListResponse(BaseModel):
    items: List[HomeworkResponse]
    next_cursor: Optional[str] = None
    has_more: bool = False
    total: int


class HomeworkCompletionCreate(BaseModel):
    student_id: Optional[int] = None


class HomeworkSummaryResponse(BaseModel):
    total_assigned: int
    total_completed: int
    total_pending: int
    total_overdue: int
    completion_rate: float
    by_class: List[dict] = []
    by_subject: List[dict] = []
