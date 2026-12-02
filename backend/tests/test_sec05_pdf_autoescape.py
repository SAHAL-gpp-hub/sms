import io
from datetime import date
from decimal import Decimal

import pytest
from pypdf import PdfReader
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base
from app.models.base_models import (
    AcademicYear,
    Class,
    Enrollment,
    EnrollmentStatusEnum,
    Exam,
    FeeHead,
    FeeStructure,
    GenderEnum,
    Mark,
    Student,
    StudentFee,
    StudentStatusEnum,
    Subject,
    YearStatusEnum,
)
from app.pdf import marksheet_pdf, pdf_cache, report_pdf


@pytest.fixture()
def pdf_env():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()

    ay = AcademicYear(
        label="2026-27",
        start_date=date(2026, 6, 1),
        end_date=date(2027, 3, 31),
        is_current=True,
        status=YearStatusEnum.active,
    )
    db.add(ay)
    db.flush()

    cls = Class(name="5", division="A", academic_year_id=ay.id)
    db.add(cls)
    db.flush()

    stu = Student(
        student_id="XSS-5A-01",
        gr_number="GR-XSS-01",
        name_en="<b>x</b>",
        name_gu="અ",
        dob=date(2015, 4, 12),
        gender=GenderEnum.M,
        class_id=cls.id,
        roll_number=1,
        father_name="Parent <script>alert(1)</script>",
        contact="9876500111",
        admission_date=date(2026, 6, 1),
        academic_year_id=ay.id,
        status=StudentStatusEnum.Active,
    )
    db.add(stu)
    db.flush()

    enr = Enrollment(
        student_id=stu.id,
        class_id=cls.id,
        academic_year_id=ay.id,
        roll_number="1",
        status=EnrollmentStatusEnum.active,
    )
    db.add(enr)
    db.flush()

    subj = Subject(
        name="Mathematics",
        class_id=cls.id,
        max_theory=100,
        max_practical=0,
        passing_marks=35,
        subject_type="Theory",
        is_active=True,
    )
    db.add(subj)
    db.flush()

    exam = Exam(
        name="Annual",
        class_id=cls.id,
        academic_year_id=ay.id,
        exam_date=date(2027, 3, 15),
    )
    db.add(exam)
    db.flush()

    db.add(Mark(
        student_id=stu.id,
        enrollment_id=enr.id,
        subject_id=subj.id,
        exam_id=exam.id,
        theory_marks=88,
        practical_marks=0,
        is_absent=False,
    ))

    fh = FeeHead(name="Tuition Fee", frequency="Annual", is_active=True)
    db.add(fh)
    db.flush()
    fs = FeeStructure(
        class_id=cls.id,
        fee_head_id=fh.id,
        academic_year_id=ay.id,
        amount=Decimal("5000.00"),
    )
    db.add(fs)
    db.flush()
    db.add(StudentFee(
        student_id=stu.id,
        enrollment_id=enr.id,
        fee_structure_id=fs.id,
        concession=Decimal("0.00"),
        net_amount=Decimal("5000.00"),
        academic_year_id=ay.id,
    ))
    db.commit()

    yield db, {"ay_id": ay.id, "cls_id": cls.id, "exam_id": exam.id, "stu_id": stu.id}

    db.close()
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


def test_pdf_templates_escape_html_and_render_valid_pdfs(pdf_env, monkeypatch):
    db, ids = pdf_env
    pdf_cache.invalidate_prefix("pdf:")

    marksheet_htmls: list[str] = []
    report_htmls: list[str] = []

    orig_marksheet_renderer = marksheet_pdf._html_renderer
    orig_report_renderer = report_pdf._html_renderer

    def _capturing_marksheet_renderer():
        real_html = orig_marksheet_renderer()

        def _wrapper(*args, **kwargs):
            if "string" in kwargs:
                marksheet_htmls.append(kwargs["string"])
            elif args:
                marksheet_htmls.append(args[0])
            return real_html(*args, **kwargs)

        return _wrapper

    def _capturing_report_renderer():
        real_html = orig_report_renderer()

        def _wrapper(*args, **kwargs):
            if "string" in kwargs:
                report_htmls.append(kwargs["string"])
            elif args:
                report_htmls.append(args[0])
            return real_html(*args, **kwargs)

        return _wrapper

    monkeypatch.setattr(marksheet_pdf, "_html_renderer", _capturing_marksheet_renderer)
    monkeypatch.setattr(report_pdf, "_html_renderer", _capturing_report_renderer)

    ms_pdf = marksheet_pdf.render_marksheet_pdf(
        db, exam_id=ids["exam_id"], class_id=ids["cls_id"], student_id=ids["stu_id"]
    )
    assert marksheet_htmls, "Expected marksheet HTML to be captured"
    ms_html = marksheet_htmls[-1]
    assert "&lt;b&gt;x&lt;/b&gt;" in ms_html, "Marksheet HTML must escape <b>x</b>"
    assert "<b>x</b>" not in ms_html, "Marksheet HTML rendered raw unescaped <b>x</b>"
    assert ms_pdf.startswith(b"%PDF-") and len(ms_pdf) > 1000
    ms_reader = PdfReader(io.BytesIO(ms_pdf))
    assert len(ms_reader.pages) >= 1
    ms_text = "\n".join(page.extract_text() or "" for page in ms_reader.pages)
    assert "<b>x</b>" in ms_text, f"Real PDF must display escaped literal <b>x</b>, got: {ms_text!r}"

    def_pdf = report_pdf.render_defaulter_report(
        db, academic_year_id=ids["ay_id"], class_id=ids["cls_id"]
    )
    assert report_htmls, "Expected defaulter report HTML to be captured"
    def_html = report_htmls[-1]
    assert "&lt;b&gt;x&lt;/b&gt;" in def_html, "Report HTML must escape <b>x</b>"
    assert "<b>x</b>" not in def_html, "Report HTML rendered raw unescaped <b>x</b>"
    assert def_pdf.startswith(b"%PDF-") and len(def_pdf) > 1000
    def_reader = PdfReader(io.BytesIO(def_pdf))
    assert len(def_reader.pages) >= 1
    def_text = "\n".join(page.extract_text() or "" for page in def_reader.pages)
    assert "<b>x</b>" in def_text, f"Defaulter PDF must display literal <b>x</b>, got: {def_text!r}"
