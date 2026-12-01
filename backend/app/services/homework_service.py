from datetime import date, datetime, timezone
from typing import Dict, List, Optional, Tuple
from sqlalchemy import func, select, update, and_, or_
from sqlalchemy.orm import Session, joinedload
from fastapi import HTTPException, status

from app.models.base_models import (
    Homework,
    HomeworkAttachment,
    HomeworkCompletion,
    HomeworkActivityLog,
    TeacherClassAssignment,
    Enrollment,
    Student,
    User,
    Class,
    Subject,
    AcademicYear,
)
from app.schemas.homework import HomeworkCreate, HomeworkUpdate
from app.services.file_storage_service import file_storage_service


class HomeworkService:

    # ── Scope Verification ──────────────────────────────────────────────────

    def verify_teacher_assignment(
        self,
        db: Session,
        teacher_id: int,
        class_id: int,
        subject_id: int,
        academic_year_id: int,
    ) -> bool:
        """
        Verify server-side that the teacher is assigned to the class + subject + year.
        Admin bypasses assignment checks.
        """
        stmt = select(TeacherClassAssignment).where(
            TeacherClassAssignment.teacher_id == teacher_id,
            TeacherClassAssignment.class_id == class_id,
            TeacherClassAssignment.academic_year_id == academic_year_id,
            or_(
                TeacherClassAssignment.subject_id == subject_id,
                TeacherClassAssignment.subject_id.is_(None),  # Class Teacher access
            ),
        )
        assignment = db.execute(stmt).scalars().first()
        return assignment is not None

    def _log_activity(
        self,
        db: Session,
        homework_id: int,
        user_id: int,
        action: str,
        details: Optional[dict] = None,
        ip_address: Optional[str] = None,
    ):
        log = HomeworkActivityLog(
            homework_id=homework_id,
            user_id=user_id,
            action=action,
            details=details,
            ip_address=ip_address,
        )
        db.add(log)

    # ── Teacher CRUD ─────────────────────────────────────────────────────────

    def create_homework(
        self,
        db: Session,
        user_id: int,
        user_role: str,
        data: HomeworkCreate,
        ip_address: Optional[str] = None,
    ) -> Homework:
        # Validate teacher scope unless admin
        if user_role != "admin":
            if not self.verify_teacher_assignment(
                db, user_id, data.class_id, data.subject_id, data.academic_year_id
            ):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="You are not assigned to this class and subject for the active academic year.",
                )

        homework = Homework(
            teacher_id=user_id,
            class_id=data.class_id,
            subject_id=data.subject_id,
            academic_year_id=data.academic_year_id,
            title=data.title.strip(),
            description=data.description,
            instructions=data.instructions,
            due_date=data.due_date,
            priority=data.priority,
            estimated_minutes=data.estimated_minutes,
            reference_links=data.reference_links,
            status=data.status,
        )
        db.add(homework)
        db.flush()

        self._log_activity(
            db,
            homework.id,
            user_id,
            "created",
            details={"title": homework.title, "status": homework.status},
            ip_address=ip_address,
        )

        db.commit()
        db.refresh(homework)
        return homework

    @staticmethod
    def _attach_display_names(homework: Homework) -> Homework:
        """Populate subject_name / class_name from the already-joinedloaded
        relationships so the response schema (which reads these as plain
        attributes) doesn't fall back to raw IDs on the frontend."""
        homework.subject_name = homework.subject.name if homework.subject else None
        if homework.class_ref:
            division = getattr(homework.class_ref, "division", None)
            homework.class_name = (
                f"{homework.class_ref.name}-{division}" if division else homework.class_ref.name
            )
        else:
            homework.class_name = None
        return homework

    def get_homework_by_id(
        self, db: Session, homework_id: int, include_deleted: bool = False
    ) -> Homework:
        stmt = (
            select(Homework)
            .options(
                joinedload(Homework.attachments),
                joinedload(Homework.teacher),
                joinedload(Homework.class_ref),
                joinedload(Homework.subject),
            )
            .where(Homework.id == homework_id)
        )
        if not include_deleted:
            stmt = stmt.where(Homework.is_deleted.is_(False))

        homework = db.execute(stmt).scalars().first()
        if not homework:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Homework not found."
            )
        return self._attach_display_names(homework)

    def list_homework_for_teacher(
        self,
        db: Session,
        user_id: int,
        user_role: str,
        academic_year_id: int,
        class_id: Optional[int] = None,
        subject_id: Optional[int] = None,
        status_filter: Optional[str] = None,
        due_date_from: Optional[date] = None,
        due_date_to: Optional[date] = None,
        cursor: Optional[int] = None,
        limit: int = 20,
    ) -> Tuple[List[Homework], Optional[int], bool, int]:
        stmt = select(Homework).options(
            joinedload(Homework.attachments),
            joinedload(Homework.teacher),
            joinedload(Homework.class_ref),
            joinedload(Homework.subject),
        ).where(
            Homework.academic_year_id == academic_year_id,
            Homework.is_deleted.is_(False),
        )

        if user_role == "teacher":
            # Scoped to teacher's assigned classes
            assigned_stmt = select(TeacherClassAssignment.class_id).where(
                TeacherClassAssignment.teacher_id == user_id,
                TeacherClassAssignment.academic_year_id == academic_year_id,
            )
            assigned_class_ids = [r[0] for r in db.execute(assigned_stmt).all()]
            stmt = stmt.where(Homework.class_id.in_(assigned_class_ids or [-1]))

        if class_id:
            stmt = stmt.where(Homework.class_id == class_id)
        if subject_id:
            stmt = stmt.where(Homework.subject_id == subject_id)
        if status_filter:
            stmt = stmt.where(Homework.status == status_filter)
        if due_date_from:
            stmt = stmt.where(Homework.due_date >= due_date_from)
        if due_date_to:
            stmt = stmt.where(Homework.due_date <= due_date_to)

        # Count total
        count_stmt = select(func.count()).select_from(stmt.subquery())
        total = db.execute(count_stmt).scalar() or 0

        # Cursor pagination via homework ID
        if cursor:
            stmt = stmt.where(Homework.id < cursor)

        stmt = stmt.order_by(Homework.created_at.desc(), Homework.id.desc()).limit(limit + 1)
        results = db.execute(stmt).unique().scalars().all()

        has_more = len(results) > limit
        items = results[:limit]
        next_cursor = items[-1].id if items and has_more else None

        for item in items:
            self._attach_display_names(item)

        return items, next_cursor, has_more, total

    def update_homework(
        self,
        db: Session,
        homework_id: int,
        user_id: int,
        user_role: str,
        data: HomeworkUpdate,
        ip_address: Optional[str] = None,
    ) -> Homework:
        homework = self.get_homework_by_id(db, homework_id)

        if user_role != "admin" and homework.teacher_id != user_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You can only edit homework created by yourself.",
            )

        update_data = data.model_dump(exclude_unset=True)
        if not update_data:
            return homework

        for key, val in update_data.items():
            setattr(homework, key, val)

        homework.updated_at = datetime.now(timezone.utc)

        self._log_activity(
            db,
            homework.id,
            user_id,
            "updated",
            details=update_data,
            ip_address=ip_address,
        )

        db.commit()
        db.refresh(homework)
        return homework

    def archive_homework(
        self, db: Session, homework_id: int, user_id: int, user_role: str, ip_address: Optional[str] = None
    ) -> Homework:
        homework = self.get_homework_by_id(db, homework_id)
        if user_role != "admin" and homework.teacher_id != user_id:
            raise HTTPException(status_code=403, detail="Permission denied.")

        homework.status = "archived"
        self._log_activity(db, homework.id, user_id, "archived", ip_address=ip_address)
        db.commit()
        db.refresh(homework)
        return homework

    def reopen_homework(
        self, db: Session, homework_id: int, user_id: int, user_role: str, ip_address: Optional[str] = None
    ) -> Homework:
        homework = self.get_homework_by_id(db, homework_id)
        if user_role != "admin" and homework.teacher_id != user_id:
            raise HTTPException(status_code=403, detail="Permission denied.")

        homework.status = "published"
        self._log_activity(db, homework.id, user_id, "reopened", ip_address=ip_address)
        db.commit()
        db.refresh(homework)
        return homework

    def delete_homework(
        self, db: Session, homework_id: int, user_id: int, user_role: str, ip_address: Optional[str] = None
    ):
        homework = self.get_homework_by_id(db, homework_id)

        if user_role != "admin" and homework.teacher_id != user_id:
            raise HTTPException(status_code=403, detail="Permission denied.")

        # Check if completions exist
        active_completions = db.execute(
            select(func.count()).where(
                HomeworkCompletion.homework_id == homework_id,
                HomeworkCompletion.is_deleted.is_(False),
            )
        ).scalar() or 0

        if active_completions > 0 and user_role != "admin":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Homework with active student completions can only be deleted by an administrator.",
            )

        homework.is_deleted = True
        homework.deleted_at = datetime.now(timezone.utc)
        homework.deleted_by = user_id

        self._log_activity(db, homework.id, user_id, "deleted", ip_address=ip_address)
        db.commit()

    # ── Parent/Student Portal ───────────────────────────────────────────────

    def list_homework_for_portal(
        self,
        db: Session,
        student_id: int,
        academic_year_id: int,
        subject_id: Optional[int] = None,
        status_filter: Optional[str] = None,  # all / pending / completed / overdue
        limit: int = 20,
    ) -> List[dict]:
        # 1. Resolve student's class for the academic year
        enrollment = db.execute(
            select(Enrollment).where(
                Enrollment.student_id == student_id,
                Enrollment.academic_year_id == academic_year_id,
                Enrollment.status == "active",
            )
        ).scalars().first()

        if not enrollment:
            return []

        class_id = enrollment.class_id

        # 2. Fetch homework for class
        stmt = (
            select(Homework)
            .options(
                joinedload(Homework.attachments),
                joinedload(Homework.teacher),
                joinedload(Homework.subject),
            )
            .where(
                Homework.class_id == class_id,
                Homework.academic_year_id == academic_year_id,
                Homework.status == "published",
                Homework.is_deleted.is_(False),
            )
        )

        if subject_id:
            stmt = stmt.where(Homework.subject_id == subject_id)

        stmt = stmt.order_by(Homework.created_at.desc(), Homework.id.desc())
        homework_list = db.execute(stmt).unique().scalars().all()

        if not homework_list:
            return []

        # 3. Batch-fetch student's completions
        homework_ids = [h.id for h in homework_list]
        completions_stmt = select(HomeworkCompletion).where(
            HomeworkCompletion.homework_id.in_(homework_ids),
            HomeworkCompletion.student_id == student_id,
            HomeworkCompletion.is_deleted.is_(False),
        )
        completions = db.execute(completions_stmt).scalars().all()
        completion_map = {c.homework_id: c for c in completions}

        today = date.today()
        result = []
        for h in homework_list:
            comp = completion_map.get(h.id)
            is_completed = comp is not None
            is_overdue = not is_completed and h.due_date < today

            if status_filter == "pending" and is_completed:
                continue
            if status_filter == "completed" and not is_completed:
                continue
            if status_filter == "overdue" and not is_overdue:
                continue

            item = {
                "id": h.id,
                "teacher_id": h.teacher_id,
                "teacher_name": h.teacher.name if h.teacher else None,
                "class_id": h.class_id,
                "subject_id": h.subject_id,
                "subject_name": h.subject.name if h.subject else None,
                "academic_year_id": h.academic_year_id,
                "title": h.title,
                "description": h.description,
                "instructions": h.instructions,
                "due_date": h.due_date,
                "priority": h.priority,
                "estimated_minutes": h.estimated_minutes,
                "reference_links": h.reference_links,
                "status": h.status,
                "is_deleted": h.is_deleted,
                "created_at": h.created_at,
                "updated_at": h.updated_at,
                "attachments": [
                    {
                        "id": att.id,
                        "homework_id": att.homework_id,
                        "file_name": att.file_name,
                        "file_path": att.file_path,
                        "file_size": att.file_size,
                        "mime_type": att.mime_type,
                        "scan_status": att.scan_status,
                        "uploaded_at": att.uploaded_at,
                    }
                    for att in h.attachments
                ],
                "is_completed_by_me": is_completed,
                "my_completion": (
                    {
                        "id": comp.id,
                        "homework_id": comp.homework_id,
                        "student_id": comp.student_id,
                        "completed_by_user_id": comp.completed_by_user_id,
                        "completed_at": comp.completed_at,
                    }
                    if comp
                    else None
                ),
            }
            result.append(item)

        return result

    def mark_completed(
        self,
        db: Session,
        homework_id: int,
        student_id: int,
        user_id: int,
        ip_address: Optional[str] = None,
    ) -> HomeworkCompletion:
        homework = self.get_homework_by_id(db, homework_id)
        if homework.status != "published":
            raise HTTPException(
                status_code=400, detail="Cannot mark unpublished homework as completed."
            )

        # Check existing
        existing = db.execute(
            select(HomeworkCompletion).where(
                HomeworkCompletion.homework_id == homework_id,
                HomeworkCompletion.student_id == student_id,
                HomeworkCompletion.is_deleted.is_(False),
            )
        ).scalars().first()

        if existing:
            return existing

        completion = HomeworkCompletion(
            homework_id=homework_id,
            student_id=student_id,
            completed_by_user_id=user_id,
            ip_address=ip_address,
        )
        db.add(completion)
        db.flush()

        self._log_activity(
            db,
            homework_id,
            user_id,
            "completed",
            details={"student_id": student_id},
            ip_address=ip_address,
        )

        db.commit()
        db.refresh(completion)
        return completion

    def get_completion_stats_for_homework(
        self,
        db: Session,
        homework_id: int,
        *,
        include_ip: bool = False,
        homework: Optional[Homework] = None,
    ) -> dict:
        if homework is None:
            homework = self.get_homework_by_id(db, homework_id)

        # Total enrolled students in class
        total_students = db.execute(
            select(func.count()).where(
                Enrollment.class_id == homework.class_id,
                Enrollment.academic_year_id == homework.academic_year_id,
                Enrollment.status == "active",
            )
        ).scalar() or 0

        # Completed count
        completed_count = db.execute(
            select(func.count()).where(
                HomeworkCompletion.homework_id == homework_id,
                HomeworkCompletion.is_deleted.is_(False),
            )
        ).scalar() or 0

        # Completion details list
        completions_stmt = (
            select(HomeworkCompletion)
            .options(
                joinedload(HomeworkCompletion.student),
                joinedload(HomeworkCompletion.completed_by_user),
            )
            .where(
                HomeworkCompletion.homework_id == homework_id,
                HomeworkCompletion.is_deleted.is_(False),
            )
        )
        completions = db.execute(completions_stmt).scalars().all()

        items = []
        for c in completions:
            item = {
                "id": c.id,
                "homework_id": c.homework_id,
                "student_id": c.student_id,
                "student_name": c.student.name_en if c.student else None,
                "completed_by_user_id": c.completed_by_user_id,
                "completed_by_name": c.completed_by_user.name if c.completed_by_user else None,
                "completed_at": c.completed_at,
            }
            if include_ip:
                item["ip_address"] = c.ip_address
            items.append(item)

        return {
            "homework_id": homework_id,
            "total_students": total_students,
            "completed_count": completed_count,
            "pending_count": max(0, total_students - completed_count),
            "completion_rate": (completed_count / total_students * 100) if total_students > 0 else 0,
            "completions": items,
        }

    # ── Summary Analytics for Teacher Dashboard ──────────────────────────────

    def get_teacher_homework_summary(
        self, db: Session, teacher_id: int, user_role: str, academic_year_id: int
    ) -> dict:
        stmt = select(Homework).where(
            Homework.academic_year_id == academic_year_id,
            Homework.is_deleted.is_(False),
        )

        if user_role == "teacher":
            assigned_stmt = select(TeacherClassAssignment.class_id).where(
                TeacherClassAssignment.teacher_id == teacher_id,
                TeacherClassAssignment.academic_year_id == academic_year_id,
            )
            assigned_class_ids = [r[0] for r in db.execute(assigned_stmt).all()]
            stmt = stmt.where(Homework.class_id.in_(assigned_class_ids or [-1]))

        homeworks = db.execute(stmt).scalars().all()
        total_assigned = len(homeworks)

        if total_assigned == 0:
            return {
                "total_assigned": 0,
                "total_completed": 0,
                "total_pending": 0,
                "total_overdue": 0,
                "completion_rate": 0.0,
                "by_class": [],
                "by_subject": [],
            }

        homework_ids = [h.id for h in homeworks]
        today = date.today()

        # Count completions
        completed_stmt = select(HomeworkCompletion.homework_id, func.count()).where(
            HomeworkCompletion.homework_id.in_(homework_ids),
            HomeworkCompletion.is_deleted.is_(False),
        ).group_by(HomeworkCompletion.homework_id)

        completion_counts = dict(db.execute(completed_stmt).all())

        total_completed = sum(completion_counts.values())
        overdue_count = sum(1 for h in homeworks if h.due_date < today and completion_counts.get(h.id, 0) == 0)

        return {
            "total_assigned": total_assigned,
            "total_completed": total_completed,
            "total_pending": max(0, total_assigned - total_completed),
            "total_overdue": overdue_count,
            "completion_rate": round((total_completed / total_assigned * 100), 1) if total_assigned > 0 else 0.0,
        }


homework_service = HomeworkService()