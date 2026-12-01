from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.base_models import AcademicYear, YearStatusEnum


def get_current_academic_year(db: Session) -> AcademicYear | None:
    return (
        db.query(AcademicYear)
        .filter(AcademicYear.is_current == True)  # noqa: E712
        .first()
        or db.query(AcademicYear)
        .filter(AcademicYear.status == YearStatusEnum.active)
        .order_by(AcademicYear.start_date.desc())
        .first()
    )


def require_current_academic_year(db: Session) -> AcademicYear:
    year = get_current_academic_year(db)
    if not year:
        raise HTTPException(status_code=422, detail="No active academic year is configured.")
    return year


def ensure_academic_year_open(db: Session, academic_year_id: int | None) -> None:
    """Reject mutations targeting an explicitly closed academic year."""
    if academic_year_id is None:
        return
    year = db.query(AcademicYear).filter(AcademicYear.id == academic_year_id).first()
    if year and year.status == YearStatusEnum.closed:
        raise ValueError(f"Academic year '{year.label}' is closed and cannot be modified.")
