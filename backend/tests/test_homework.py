import pytest
from datetime import date, timedelta
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.core.database import Base
from app.models.base_models import (
    User, AcademicYear, Class, Subject, TeacherClassAssignment, Student, Enrollment, Homework, HomeworkCompletion
)
from app.services.homework_service import homework_service
from app.schemas.homework import HomeworkCreate, HomeworkUpdate

TEST_DB_URL = "sqlite:///./test_homework_db.db"
engine = create_engine(TEST_DB_URL, connect_args={"check_same_thread": False})
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


@pytest.fixture(scope="module")
def db():
    Base.metadata.create_all(bind=engine)
    session = TestingSessionLocal()
    yield session
    session.close()
    Base.metadata.drop_all(bind=engine)


def test_create_and_list_homework(db):
    # Setup baseline data
    year = AcademicYear(label="2026-2027", start_date=date(2026, 6, 1), end_date=date(2027, 4, 30), status="active")
    teacher = User(name="Teacher Smith", email="teacher.smith@test.com", password_hash="hash", role="teacher")
    cls = Class(name="5", division="A", academic_year_id=year.id)
    db.add_all([year, teacher, cls])
    db.flush()

    subj = Subject(name="Mathematics", code="MATH5", class_id=cls.id)
    db.add(subj)
    db.flush()

    assignment = TeacherClassAssignment(
        teacher_id=teacher.id, class_id=cls.id, academic_year_id=year.id, subject_id=subj.id
    )
    db.add(assignment)
    db.commit()

    # Test assignment verification
    assert homework_service.verify_teacher_assignment(db, teacher.id, cls.id, subj.id, year.id) is True
    assert homework_service.verify_teacher_assignment(db, teacher.id, cls.id, 9999, year.id) is False

    # Create homework
    create_data = HomeworkCreate(
        class_id=cls.id,
        subject_id=subj.id,
        academic_year_id=year.id,
        title="Fractions Worksheet",
        description="Solve problems 1 to 15",
        instructions="Show all work clearly",
        due_date=date.today() + timedelta(days=3),
        priority="normal",
        estimated_minutes=30,
        status="published"
    )

    homework = homework_service.create_homework(db, user_id=teacher.id, user_role="teacher", data=create_data)
    assert homework.id is not None
    assert homework.title == "Fractions Worksheet"
    assert homework.status == "published"

    # List homework for teacher
    items, _, _, total = homework_service.list_homework_for_teacher(
        db, user_id=teacher.id, user_role="teacher", academic_year_id=year.id
    )
    assert total == 1
    assert items[0].id == homework.id


def test_portal_homework_completion(db):
    year = db.query(AcademicYear).filter_by(status="active").first()
    teacher = db.query(User).filter_by(role="teacher").first()
    cls = db.query(Class).first()
    subj = db.query(Subject).first()

    # Create student & enrollment
    student = Student(student_id="STU001", name_en="Alice Johnson", name_gu="Alice Johnson", father_name="Robert Johnson", mother_name="Mary Johnson", contact="9876543210", gender="F", dob=date(2015, 1, 1), admission_date=date(2025, 6, 1), academic_year_id=year.id, class_id=cls.id)
    parent = User(name="Parent Johnson", email="parent.johnson@test.com", password_hash="hash", role="parent")
    db.add_all([student, parent])
    db.flush()

    enrollment = Enrollment(student_id=student.id, academic_year_id=year.id, class_id=cls.id, status="active")
    db.add(enrollment)
    db.commit()

    # Create homework
    create_data = HomeworkCreate(
        class_id=cls.id,
        subject_id=subj.id,
        academic_year_id=year.id,
        title="Science Experiment Report",
        due_date=date.today() + timedelta(days=2),
        priority="high",
        status="published"
    )
    hw = homework_service.create_homework(db, user_id=teacher.id, user_role="teacher", data=create_data)

    # List for portal
    portal_list = homework_service.list_homework_for_portal(db, student_id=student.id, academic_year_id=year.id)
    assert len(portal_list) >= 1
    target = next(item for item in portal_list if item["id"] == hw.id)
    assert target["is_completed_by_me"] is False

    # Mark as completed by parent
    comp = homework_service.mark_completed(db, homework_id=hw.id, student_id=student.id, user_id=parent.id)
    assert comp.id is not None

    # Check stats
    stats = homework_service.get_completion_stats_for_homework(db, hw.id)
    assert stats["completed_count"] == 1
    assert stats["total_students"] == 1
    assert stats["completion_rate"] == 100.0


def test_soft_delete_and_archive(db):
    teacher = db.query(User).filter_by(role="teacher").first()
    hw = db.query(Homework).first()

    # Archive
    homework_service.archive_homework(db, hw.id, user_id=teacher.id, user_role="teacher")
    assert homework_service.get_homework_by_id(db, hw.id).status == "archived"

    # Reopen
    homework_service.reopen_homework(db, hw.id, user_id=teacher.id, user_role="teacher")
    assert homework_service.get_homework_by_id(db, hw.id).status == "published"

    # Soft Delete
    homework_service.delete_homework(db, hw.id, user_id=teacher.id, user_role="admin")
    with pytest.raises(Exception):
        homework_service.get_homework_by_id(db, hw.id)
