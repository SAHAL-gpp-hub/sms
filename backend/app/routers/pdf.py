"""PDF download routes guarded by short-lived signed URL tokens."""

import logging
from datetime import timedelta
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from sqlalchemy.orm import Session
from typing import Optional
from app.core.database import SessionLocal, get_db
from app.core.security import create_access_token, decode_access_token
from app.models.base_models import Enrollment, FeePayment, StudentFee, User
from app.routers.auth import (
    CurrentUser,
    ensure_class_access,
    ensure_class_teacher_access,
    ensure_student_access,
    is_jti_revoked,
    limiter,
    require_role,
)
from app.pdf import job_store
from app.pdf.marksheet_pdf import render_marksheet_pdf
from app.pdf.report_pdf import (
    render_fee_receipt_pdf,
    render_defaulter_report,
    render_attendance_report,
    render_result_report
)
from app.services import report_card_service

logger = logging.getLogger("sms.pdf.router")

router = APIRouter(prefix="/api/v1/pdf", tags=["PDF"])

# SEC-04 FIX: Reduced from 120s to 30s.
# Class marksheets render in well under 30s; the shorter window limits the
# replay risk if a signed URL is captured in browser history or proxy logs.
_PDF_TOKEN_TTL = 30  # seconds


def _pdf_response(
    pdf: bytes,
    filename: str,
    *,
    cacheable: bool = False,
) -> Response:
    """Build a PDF response with Content-Length and optional browser caching.

    Content-Length lets the browser display a download progress bar and render
    the PDF progressively instead of buffering the whole response first.

    cacheable=True adds a short Cache-Control: private, max-age=60 so the
    browser can serve an immediate repeat request (e.g. user clicks "Download"
    twice quickly) from its own cache without hitting the server again.
    Use only for reports that are read-only snapshots.
    """
    headers = {
        "Content-Disposition": f"inline; filename={filename}",
        "Content-Length": str(len(pdf)),
    }
    if cacheable:
        headers["Cache-Control"] = "private, max-age=60"
    else:
        headers["Cache-Control"] = "no-store"
    return Response(content=pdf, media_type="application/pdf", headers=headers)


def validate_pdf_download_token(token: str | None, resource: str, db: Session) -> dict:
    if not token:
        raise HTTPException(status_code=401, detail="PDF download token is required")
    try:
        payload = decode_access_token(token)
    except Exception as exc:
        raise HTTPException(status_code=401, detail="Invalid or expired PDF download token") from exc
    if payload.get("typ") != "pdf-download" or payload.get("resource") != resource:
        raise HTTPException(status_code=403, detail="PDF download token does not match this resource")

    # Offline notification links (WhatsApp/email) mint role="receipt" without an interactive session.
    if payload.get("role") != "receipt":
        sid = payload.get("sid")
        if not sid or is_jti_revoked(db, sid):
            raise HTTPException(
                status_code=401,
                detail="Session has been logged out. Please log in again.",
            )
        try:
            user_id = int(payload.get("sub"))
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=401, detail="Invalid PDF download token") from exc
        user = db.query(User).filter_by(id=user_id, is_active=True).first()
        if not user:
            raise HTTPException(status_code=401, detail="Session user is no longer active")
        current_av = int(getattr(user, "auth_version", 1) or 1)
        try:
            parsed_av = int(payload.get("av")) if payload.get("av") is not None else None
        except (TypeError, ValueError):
            parsed_av = None
        if parsed_av is None or parsed_av != current_av:
            raise HTTPException(
                status_code=401,
                detail="Session invalidated. Please log in again.",
            )
    return payload


def _require_pdf_token(token: str | None, resource: str, db: Session) -> dict:
    return validate_pdf_download_token(token, resource, db)


def _pdf_token(current_user: CurrentUser, resource: str, ttl: int = _PDF_TOKEN_TTL) -> dict:
    extra_claims: dict = {
        "typ": "pdf-download",
        "resource": resource,
        "av": current_user.auth_version,
    }
    if current_user.session_jti:
        extra_claims["sid"] = current_user.session_jti
    token = create_access_token(
        subject=current_user.id,
        role=current_user.role,
        expires_delta=timedelta(seconds=ttl),
        extra_claims=extra_claims,
    )
    return {"token": token, "expires_in": ttl, "resource": resource}


def create_receipt_download_token(payment_id: int, expires_seconds: int = 3600 * 24 * 30) -> str:
    return create_access_token(
        subject=f"payment:{payment_id}",
        role="receipt",
        expires_delta=timedelta(seconds=expires_seconds),
        extra_claims={"typ": "pdf-download", "resource": f"receipt:{payment_id}"},
    )


# ── Token endpoints ────────────────────────────────────────────────────────────

@router.get("/token/marksheet/student/{student_id}")
def student_marksheet_token(
    student_id: int,
    exam_id: int = Query(...),
    class_id: int = Query(...),
    db: Session = Depends(get_db),
    current_user: CurrentUser = Depends(require_role("admin", "teacher", "student", "parent")),
):
    ensure_student_access(db, current_user, student_id)
    if current_user.role == "teacher":
        ensure_class_teacher_access(current_user, class_id)
    return _pdf_token(current_user, f"marksheet:student:{student_id}:exam:{exam_id}:class:{class_id}")


@router.get("/token/marksheet/class/{class_id}")
def class_marksheet_token(
    class_id: int,
    exam_id: int = Query(...),
    current_user: CurrentUser = Depends(require_role("admin", "teacher")),
):
    if current_user.role == "teacher":
        ensure_class_teacher_access(current_user, class_id)
    return _pdf_token(current_user, f"marksheet:class:{class_id}:exam:{exam_id}")


@router.get("/token/report/defaulters")
def defaulter_report_token(
    academic_year_id: Optional[int] = Query(None),
    class_id: Optional[int] = Query(None),
    current_user: CurrentUser = Depends(require_role("admin")),
):
    return _pdf_token(
        current_user,
        f"report:defaulters:year={academic_year_id or 'all'}:class={class_id or 'all'}",
    )


@router.get("/token/report/attendance")
def attendance_report_token(
    class_id: int = Query(...),
    year: int = Query(...),
    month: int = Query(...),
    current_user: CurrentUser = Depends(require_role("admin", "teacher")),
):
    if current_user.role == "teacher":
        ensure_class_teacher_access(current_user, class_id)
    return _pdf_token(current_user, f"report:attendance:{class_id}:{year}:{month}")


@router.get("/token/report/results")
def result_report_token(
    exam_id: int = Query(...),
    class_id: int = Query(...),
    current_user: CurrentUser = Depends(require_role("admin", "teacher")),
):
    if current_user.role == "teacher":
        ensure_class_teacher_access(current_user, class_id)
    return _pdf_token(current_user, f"report:results:{exam_id}:{class_id}")


@router.get("/token/receipt/{payment_id}")
def fee_receipt_token(
    payment_id: int,
    db: Session = Depends(get_db),
    current_user: CurrentUser = Depends(require_role("admin", "student", "parent")),
):
    # Consolidate into a single joined query instead of 3 sequential ones.
    row = (
        db.query(FeePayment, StudentFee, Enrollment)
        .join(StudentFee, StudentFee.id == FeePayment.student_fee_id)
        .outerjoin(Enrollment, Enrollment.id == StudentFee.enrollment_id)
        .filter(FeePayment.id == payment_id)
        .first()
    )
    if not row:
        raise HTTPException(status_code=404, detail="Payment not found")
    payment, student_fee, enrollment = row
    if not student_fee:
        raise HTTPException(status_code=404, detail="Payment record is invalid")
    student_id = student_fee.student_id or (enrollment.student_id if enrollment else None)
    if not student_id:
        raise HTTPException(status_code=404, detail="Payment student is invalid")
    ensure_student_access(db, current_user, student_id)
    return _pdf_token(current_user, f"receipt:{payment_id}")


# ── PDF download endpoints ─────────────────────────────────────────────────────

@router.get("/marksheet/student/{student_id}")
@limiter.limit("20/minute")
def generate_student_marksheet(
    request: Request,
    student_id: int,
    exam_id: int = Query(...),
    class_id: int = Query(...),
    token: str | None = Query(None),
    db: Session = Depends(get_db)
):
    _require_pdf_token(token, f"marksheet:student:{student_id}:exam:{exam_id}:class:{class_id}", db)
    pdf = render_marksheet_pdf(db, exam_id, class_id, student_id)
    if not pdf:
        raise HTTPException(status_code=404, detail="No marks found for this student")
    report_card_service.upsert_report_card(
        db,
        student_id=student_id,
        exam_id=exam_id,
        # Store a path relative to the API root (no leading /api/v1) so the
        # frontend can build the full URL with its own base URL.
        pdf_path=f"/pdf/marksheet/student/{student_id}?exam_id={exam_id}&class_id={class_id}",
    )
    db.commit()
    return _pdf_response(pdf, f"marksheet_{student_id}.pdf")


@router.get("/marksheet/class/{class_id}")
@limiter.limit("5/minute")  # Heaviest endpoint — spawns a background render job
def generate_class_marksheet(
    request: Request,
    class_id: int,
    exam_id: int = Query(...),
    token: str | None = Query(None),
    background_tasks: BackgroundTasks = None,
    db: Session = Depends(get_db),
):
    """Kick off a class marksheet as a background job and return a poll URL.

    A full-class marksheet (40 students) can take 10-20 s to render even when
    parallelised — too long for a synchronous HTTP request that browsers or
    proxies may time out. The client polls GET /marksheet/class/{id}/status/{jid}
    until the PDF is ready, then navigates directly to it.

    Returns JSON: { job_id, status, poll_url, retry_after_ms }
    poll_url is intentionally path-only (no /api/v1 prefix) so the frontend
    Axios instance can prepend its configured baseURL without doubling it.
    """
    _require_pdf_token(token, f"marksheet:class:{class_id}:exam:{exam_id}", db)
    jid = job_store.create_job()

    def _run():
        # Use a fresh DB session — BackgroundTasks run after the request
        # session has already been closed by the get_db dependency.
        with SessionLocal() as job_db:
            try:
                pdf = render_marksheet_pdf(job_db, exam_id, class_id)
                if not pdf:
                    job_store.set_error(jid, "No marks found for this class")
                    return
                report_card_service.upsert_class_report_cards(
                    job_db, class_id=class_id, exam_id=exam_id
                )
                job_db.commit()
                file_key = f"marksheet:class:{class_id}:exam:{exam_id}"
                job_store.set_done(jid, pdf, file_cache_key=file_key)
            except Exception as exc:  # noqa: BLE001
                logger.exception("Class marksheet job %s failed", jid)
                job_store.set_error(jid, str(exc))

    if background_tasks is not None:
        background_tasks.add_task(_run)
    else:  # defensive — FastAPI always injects BackgroundTasks
        _run()

    # FIX: poll_url must NOT include the /api/v1 prefix.
    # The frontend Axios instance already has baseURL="/api/v1", so prepending
    # it here would produce /api/v1/api/v1/... (404 loop seen in logs).
    return JSONResponse({
        "job_id": jid,
        "status": "pending",
        "poll_url": f"/pdf/marksheet/class/{class_id}/status/{jid}",
        # Hint to the frontend: wait at least this long before the first poll.
        # Prevents the tight 1-second retry loop visible in logs.
        "retry_after_ms": 2000,
    })


@router.get("/marksheet/class/{class_id}/status/{job_id}")
@limiter.limit("60/minute")  # Cheap polling — just reads an in-memory dict
def class_marksheet_status(
    request: Request,
    class_id: int,
    job_id: str,
    current_user: CurrentUser = Depends(require_role("admin", "teacher")),
):
    if current_user.role == "teacher":
        ensure_class_teacher_access(current_user, class_id)
    """Poll a class marksheet job. Returns pending JSON, the PDF, or an error.

    Pending response includes retry_after_ms so the frontend can implement
    sensible exponential backoff instead of hammering every second.
    """
    job = job_store.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    if job["status"] == "done":
        pdf = job["pdf"]
        file_cache_key = job.get("file_cache_key")
        job_store.cleanup(job_id)  # free in-process memory once delivered

        # Try FileResponse from the on-disk cache (zero-copy sendfile streaming).
        # Falls back to Response(content=bytes) if the file was evicted between
        # render and delivery (race with marks invalidation).
        if file_cache_key:
            from app.pdf import pdf_file_cache

            cached_path = pdf_file_cache.get_cached_pdf(file_cache_key)
            if cached_path is not None:
                try:
                    return FileResponse(
                        cached_path,
                        media_type="application/pdf",
                        filename=f"marksheet_class_{class_id}.pdf",
                        headers={"Cache-Control": "no-store"},
                    )
                except (FileNotFoundError, OSError):
                    pass  # File was evicted mid-delivery — fall through

        return _pdf_response(pdf, f"marksheet_class_{class_id}.pdf")

    if job["status"] == "error":
        job_store.cleanup(job_id)
        raise HTTPException(status_code=500, detail=job["error"])

    # Still pending — tell the client how long to wait before polling again.
    return JSONResponse(
        {"status": "pending", "job_id": job_id, "retry_after_ms": 2000},
        status_code=202,
    )


# ── Report endpoints ───────────────────────────────────────────────────────────

@router.get("/report/defaulters")
@limiter.limit("10/minute")
def defaulter_report(
    request: Request,
    academic_year_id: Optional[int] = Query(None),
    class_id: Optional[int] = Query(None),
    token: str | None = Query(None),
    db: Session = Depends(get_db)
):
    _require_pdf_token(
        token,
        f"report:defaulters:year={academic_year_id or 'all'}:class={class_id or 'all'}",
        db,
    )
    pdf = render_defaulter_report(db, academic_year_id, class_id)
    return _pdf_response(pdf, "defaulter_report.pdf")


@router.get("/report/attendance")
@limiter.limit("10/minute")
def attendance_report(
    request: Request,
    class_id: int = Query(...),
    year: int = Query(...),
    month: int = Query(...),
    token: str | None = Query(None),
    db: Session = Depends(get_db)
):
    _require_pdf_token(token, f"report:attendance:{class_id}:{year}:{month}", db)
    pdf = render_attendance_report(db, class_id, year, month)
    return _pdf_response(pdf, "attendance_report.pdf", cacheable=True)


@router.get("/report/results")
@limiter.limit("10/minute")
def result_report(
    request: Request,
    exam_id: int = Query(...),
    class_id: int = Query(...),
    token: str | None = Query(None),
    db: Session = Depends(get_db)
):
    _require_pdf_token(token, f"report:results:{exam_id}:{class_id}", db)
    pdf = render_result_report(db, exam_id, class_id)
    if not pdf:
        raise HTTPException(status_code=404, detail="No marks found for this class")
    return _pdf_response(pdf, "result_report.pdf", cacheable=True)


@router.get("/receipt/{payment_id}")
@limiter.limit("20/minute")
def fee_receipt_pdf(
    request: Request,
    payment_id: int,
    token: str | None = Query(None),
    db: Session = Depends(get_db),
):
    _require_pdf_token(token, f"receipt:{payment_id}", db)
    pdf = render_fee_receipt_pdf(db, payment_id)
    if not pdf:
        raise HTTPException(status_code=404, detail="Payment receipt not found")
    return _pdf_response(pdf, f"receipt_{payment_id}.pdf")