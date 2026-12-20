"""
calendar_service.py

Manages the academic_calendar table.
Provides holiday-aware working day calculation for attendance denominators.
Previously attendance used a hardcoded "exclude Sundays" rule —
now it uses the actual school calendar.
"""

from datetime import date, timedelta
from typing import Optional

from sqlalchemy.orm import Session

from app.models.base_models import AcademicCalendar, AcademicYear


# ─────────────────────────────────────────────────────────────────────────────
# CRUD
# ─────────────────────────────────────────────────────────────────────────────

def create_event(
    db: Session,
    academic_year_id: int,
    event_type: str,
    title: str,
    start_date: date,
    end_date: date,
    description: Optional[str] = None,
    affects_attendance: bool = True,
) -> AcademicCalendar:
    effective_affects = False if str(event_type) == "exam_period" else affects_attendance
    event = AcademicCalendar(
        academic_year_id   = academic_year_id,
        event_type         = event_type,
        title              = title,
        start_date         = start_date,
        end_date           = end_date,
        description        = description,
        affects_attendance = effective_affects,
    )
    db.add(event)
    db.commit()
    db.refresh(event)
    return event


def list_events(
    db: Session,
    academic_year_id: int,
    event_type: Optional[str] = None,
) -> list[AcademicCalendar]:
    q = db.query(AcademicCalendar).filter_by(academic_year_id=academic_year_id)
    if event_type:
        q = q.filter(AcademicCalendar.event_type == event_type)
    return q.order_by(AcademicCalendar.start_date).all()


def update_event(
    db: Session,
    event_id: int,
    **kwargs,
) -> Optional[AcademicCalendar]:
    event = db.query(AcademicCalendar).filter_by(id=event_id).first()
    if not event:
        return None
    for key, value in kwargs.items():
        if hasattr(event, key) and value is not None:
            setattr(event, key, value)
    if str(event.event_type) == "exam_period":
        event.affects_attendance = False
    db.commit()
    db.refresh(event)
    return event


def delete_event(db: Session, event_id: int) -> bool:
    event = db.query(AcademicCalendar).filter_by(id=event_id).first()
    if not event:
        return False
    db.delete(event)
    db.commit()
    return True


# ─────────────────────────────────────────────────────────────────────────────
# Working day calculation (the key fix for attendance denominators)
# ─────────────────────────────────────────────────────────────────────────────

def get_holiday_dates(db: Session, academic_year_id: int) -> set[date]:
    """
    Returns all dates that are marked as holidays / affect attendance
    for a given academic year.
    """
    events = db.query(AcademicCalendar).filter(
        AcademicCalendar.academic_year_id   == academic_year_id,
        AcademicCalendar.affects_attendance == True,    # noqa: E712
    ).all()

    holiday_dates: set[date] = set()
    for event in events:
        current = event.start_date
        while current <= event.end_date:
            holiday_dates.add(current)
            current += timedelta(days=1)

    return holiday_dates


def count_working_days(
    db: Session,
    academic_year_id: int,
    from_date: date,
    to_date: date,
) -> int:
    """
    Counts working days between from_date and to_date (inclusive).
    Excludes: Sundays + all calendar holidays that affect attendance.

    Falls back to Sunday-exclusion-only if academic_year_id is not provided
    or calendar is empty (backwards compat).
    """
    if to_date < from_date:
        return 0

    holiday_dates = get_holiday_dates(db, academic_year_id) if academic_year_id else set()

    count   = 0
    current = from_date
    while current <= to_date:
        if current.weekday() != 6 and current not in holiday_dates:  # not Sunday, not holiday
            count += 1
        current += timedelta(days=1)

    return count


def count_working_days_for_month(
    db: Session,
    academic_year_id: int,
    year: int,
    month: int,
) -> int:
    """
    Convenience wrapper for the attendance monthly summary.
    """
    from calendar import monthrange
    _, days_in_month = monthrange(year, month)
    return count_working_days(
        db,
        academic_year_id,
        date(year, month, 1),
        date(year, month, days_in_month),
    )


# ─────────────────────────────────────────────────────────────────────────────
# Seed: Common Gujarat school holidays
# ─────────────────────────────────────────────────────────────────────────────

def _standard_holidays_for_year(y1: int, y2: int) -> list[tuple[str, date, date, str, str]]:
    """Derive standard Gujarat school calendar entries from academic year start/end years.

    Note: Lunar/variable festival dates are approximate placeholders derived from
    the academic year and marked tentative so admins verify them before finalizing
    attendance denominators.
    """
    tentative = "Tentative date — verify against the official school/GSEB calendar."
    return [
        # (title, start_date, end_date, event_type, description)
        ("Summer Vacation",    date(y1, 4, 15), date(y1, 6, 10), "holiday",     "Approximate window — adjust to school schedule."),
        ("Independence Day",   date(y1, 8, 15), date(y1, 8, 15), "holiday",     "Fixed national holiday."),
        ("Janmashtami",        date(y1, 8, 16), date(y1, 8, 16), "holiday",     tentative),
        ("Gandhi Jayanti",     date(y1, 10, 2), date(y1, 10, 2), "holiday",     "Fixed national holiday."),
        ("Navratri",           date(y1, 10, 2), date(y1, 10, 11), "holiday",    tentative),
        ("Diwali Vacation",    date(y1, 10, 20), date(y1, 10, 25), "holiday",   tentative),
        ("Republic Day",       date(y2, 1, 26), date(y2, 1, 26), "holiday",     "Fixed national holiday."),
        ("Maha Shivratri",     date(y2, 2, 26), date(y2, 2, 26), "holiday",     tentative),
        ("Holi",               date(y2, 3, 3),  date(y2, 3, 4),  "holiday",     tentative),
        ("Annual Exam Period", date(y2, 3, 1),  date(y2, 3, 31), "exam_period", "Approximate exam period — adjust to school schedule."),
        ("Term 1",             date(y1, 6, 11), date(y1, 10, 18), "term_start", "Approximate term boundary."),
        ("Term 2",             date(y1, 11, 1), date(y2, 3, 31), "term_start",  "Approximate term boundary."),
    ]


def seed_standard_holidays(db: Session, academic_year_id: int) -> int:
    """Seeds standard Gujarat school holidays derived from the target academic year dates."""
    year = db.query(AcademicYear).filter_by(id=academic_year_id).first()
    if not year or not year.start_date:
        raise ValueError(f"Academic year {academic_year_id} not found or missing start_date")
    y1 = year.start_date.year
    y2 = year.end_date.year if year.end_date and year.end_date.year > y1 else y1 + 1

    existing = {
        row[0]
        for row in db.query(AcademicCalendar.title)
        .filter(AcademicCalendar.academic_year_id == academic_year_id)
        .all()
    }
    created = 0
    for title, start, end, etype, description in _standard_holidays_for_year(y1, y2):
        if title not in existing:
            db.add(AcademicCalendar(
                academic_year_id   = academic_year_id,
                event_type         = etype,
                title              = title,
                start_date         = start,
                end_date           = end,
                description        = description,
                affects_attendance = (etype == "holiday"),
            ))
            created += 1
    db.commit()
    return created
