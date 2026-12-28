from datetime import date
from fastapi import APIRouter, Depends, Query, HTTPException
from sqlalchemy.orm import Session
from typing import Optional
from pydantic import BaseModel
from app.core.database import get_db
from app.core.config import settings
from app.core.cache import response_cache
from app.core.constants import CLASS_ORDER
from app.models.base_models import AcademicYear, Class, YearStatusEnum
from app.routers.auth import CurrentUser, require_role
from app.services.yearend_service import normalize_class_name

_CLASS_ORDER_INDEX = {name.lower(): idx for idx, name in enumerate(CLASS_ORDER)}


def _class_sort_key(cls: Class) -> tuple[int, str, str, int]:
    norm = normalize_class_name(cls.name or "")
    idx = _CLASS_ORDER_INDEX.get(norm.lower(), len(CLASS_ORDER))
    return (idx, norm.lower(), (cls.division or "").upper(), cls.id or 0)

router = APIRouter(prefix="/api/v1/setup", tags=["Setup"])

class ClassCreate(BaseModel):
    name: Optional[str] = None
    standard: Optional[int] = None
    division: str = "A"
    academic_year_id: int
    branch_id: Optional[int] = None

@router.post("/seed")
def seed_data(
    db: Session = Depends(get_db),
    _: CurrentUser = Depends(require_role("admin")),
):
    year = db.query(AcademicYear).filter_by(is_current=True).first()
    if not year:
        today = date.today()
        start_year = today.year if today.month >= 4 else today.year - 1
        end_year = start_year + 1
        label = f"{start_year}-{str(end_year)[-2:]}"
        year = db.query(AcademicYear).filter_by(label=label).first()
        if not year:
            year = AcademicYear(
                label=label,
                start_date=date(start_year, 6, 1),
                end_date=date(end_year, 5, 31),
                is_current=True,
                status=YearStatusEnum.active,
                branch_id=settings.DEFAULT_BRANCH_ID,
            )
            db.add(year)
            db.commit()
            db.refresh(year)

    class_names = ["Nursery", "LKG", "Balvatika", "1", "2", "3", "4", "5", "6", "7", "8", "9", "10"]
    for name in class_names:
        existing = db.query(Class).filter_by(name=name, academic_year_id=year.id).first()
        if not existing:
            db.add(Class(name=name, division="A", academic_year_id=year.id, branch_id=settings.DEFAULT_BRANCH_ID))
    db.commit()
    response_cache.invalidate_prefix("setup:")

    classes = db.query(Class).filter_by(academic_year_id=year.id).all()
    return {
        "message": "Seed data created",
        "academic_year": year.label,
        "classes": [{"id": c.id, "name": c.name} for c in classes]
    }

@router.get("/classes")
def get_classes(
    academic_year_id: Optional[int] = Query(None),
    db: Session = Depends(get_db)
):
    cache_key = f"setup:classes:{academic_year_id or 'all'}"
    cached = response_cache.get(cache_key)
    if cached is not None:
        return cached
    if academic_year_id:
        classes = db.query(Class).filter_by(academic_year_id=academic_year_id).all()
    else:
        classes = db.query(Class).all()   # ← was filtering by current year
    classes.sort(key=_class_sort_key)
    payload = [{"id": c.id, "name": c.name, "division": c.division, "academic_year_id": c.academic_year_id, "branch_id": c.branch_id} for c in classes]
    response_cache.set(cache_key, payload, ttl_seconds=300)
    return payload

@router.post("/classes", status_code=201)
def create_class(
    data: ClassCreate,
    db: Session = Depends(get_db),
    _: CurrentUser = Depends(require_role("admin")),
):
    class_name = normalize_class_name(data.name or str(data.standard))
    # Check for duplicate
    existing = db.query(Class).filter_by(
        name=class_name,
        division=data.division,
        academic_year_id=data.academic_year_id
    ).first()
    if existing:
        raise HTTPException(status_code=409, detail="Class with this name, division and academic year already exists")
    cls = Class(
        name=class_name,
        division=data.division,
        academic_year_id=data.academic_year_id,
        branch_id=data.branch_id if data.branch_id is not None else settings.DEFAULT_BRANCH_ID,
    )
    db.add(cls)
    db.commit()
    db.refresh(cls)
    response_cache.invalidate_prefix("setup:classes:")
    return {"id": cls.id, "name": cls.name, "division": cls.division, "academic_year_id": cls.academic_year_id, "branch_id": cls.branch_id}

@router.delete("/classes/{class_id}")
def delete_class(
    class_id: int,
    db: Session = Depends(get_db),
    _: CurrentUser = Depends(require_role("admin")),
):
    cls = db.query(Class).filter_by(id=class_id).first()
    if not cls:
        raise HTTPException(status_code=404, detail="Class not found")
    db.delete(cls)
    db.commit()
    response_cache.invalidate_prefix("setup:classes:")
    return {"message": "Deleted"}

@router.get("/academic-years")
def get_academic_years(db: Session = Depends(get_db)):
    cached = response_cache.get("setup:academic-years")
    if cached is not None:
        return cached
    years = db.query(AcademicYear).order_by(AcademicYear.id.desc()).all()
    payload = [{"id": y.id, "label": y.label, "is_current": y.is_current} for y in years]
    response_cache.set("setup:academic-years", payload, ttl_seconds=300)
    return payload
