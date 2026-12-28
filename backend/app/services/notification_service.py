import asyncio
import logging
import smtplib
from calendar import monthrange
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from email.message import EmailMessage
from typing import Protocol

import httpx
from sqlalchemy import func
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import SessionLocal
from app.models.base_models import (
    AcademicYear,
    Attendance,
    Class,
    FeePayment,
    FeeStructure,
    NotificationLog,
    NotificationOutbox,
    Student,
    StudentFee,
    StudentStatusEnum,
)
from app.services.calendar_service import count_working_days_for_month

logger = logging.getLogger("sms.notifications")


class OTPProvider(Protocol):
    provider_name: str

    def enqueue_otp(self, db: Session, destination: str, otp: str, context: dict) -> NotificationOutbox:
        ...

    def send_outbox(self, item: NotificationOutbox) -> None:
        ...


class EmailOTPProvider:
    provider_name = "email"

    def enqueue_otp(self, db: Session, destination: str, otp: str, context: dict) -> NotificationOutbox:
        account_label = "parent"
        subject = "Your parent portal activation code"
        body = (
            f"Hello {context.get('name', 'there')},\n\n"
            f"Your parent portal activation code is {otp}.\n"
            f"This code expires in {settings.ACTIVATION_OTP_EXPIRE_MINUTES} minutes.\n\n"
            "If you did not request this, please ignore this message or contact the school office."
        )
        item = NotificationOutbox(
            provider=self.provider_name,
            destination=destination,
            subject=subject,
            body=body,
            payload={
                "activation_id": context.get("activation_id"),
                "account_type": context.get("account_type"),
                "student_id": context.get("student_id"),
            },
        )
        db.add(item)
        return item

    def send_outbox(self, item: NotificationOutbox) -> None:
        if settings.EMAIL_PROVIDER.lower() == "resend":
            self._send_via_resend(item)
            return
        self._send_via_smtp(item)

    def _send_via_resend(self, item: NotificationOutbox) -> None:
        if not settings.RESEND_API_KEY:
            raise RuntimeError("RESEND_API_KEY is not configured")

        from_header = f"{settings.SMTP_FROM_NAME} <{settings.SMTP_FROM_EMAIL}>"
        payload = {
            "from": from_header,
            "to": [item.destination],
            "subject": item.subject or "School portal notification",
            "text": item.body,
        }
        headers = {
            "Authorization": f"Bearer {settings.RESEND_API_KEY}",
            "Content-Type": "application/json",
            "Idempotency-Key": f"notification-outbox-{item.id}",
        }

        try:
            with httpx.Client(timeout=settings.SMTP_TIMEOUT_SECONDS) as client:
                response = client.post("https://api.resend.com/emails", json=payload, headers=headers)
                response.raise_for_status()
            logger.info("RESEND SUCCESS → email accepted for %s", item.destination)
        except httpx.HTTPStatusError as exc:
            logger.error("RESEND ERROR → %s %s", exc.response.status_code, exc.response.text)
            raise RuntimeError(f"Resend API error {exc.response.status_code}: {exc.response.text}") from exc
        except httpx.HTTPError as exc:
            logger.error("RESEND NETWORK ERROR → %s", exc)
            raise

    def _send_via_smtp(self, item: NotificationOutbox) -> None:
        logger.info(
            "SMTP DEBUG → host=%s port=%s user=%s tls=%s ssl=%s to=%s",
            settings.SMTP_HOST,
            settings.SMTP_PORT,
            settings.SMTP_USERNAME,
            settings.SMTP_USE_TLS,
            settings.SMTP_USE_SSL,
            item.destination,
        )
    
        if not settings.SMTP_HOST:
            raise RuntimeError("SMTP_HOST is not configured")
    
        message = EmailMessage()
        message["Subject"] = item.subject or "School portal notification"
        message["From"] = f"{settings.SMTP_FROM_NAME} <{settings.SMTP_FROM_EMAIL}>"
        message["To"] = item.destination
        message.set_content(item.body)
    
        try:
            if settings.SMTP_USE_SSL:
                smtp = smtplib.SMTP_SSL(
                    settings.SMTP_HOST,
                    settings.SMTP_PORT,
                    timeout=settings.SMTP_TIMEOUT_SECONDS,
                )
            else:
                smtp = smtplib.SMTP(
                    settings.SMTP_HOST,
                    settings.SMTP_PORT,
                    timeout=settings.SMTP_TIMEOUT_SECONDS,
                )
    
            with smtp:
                if settings.SMTP_USE_TLS and not settings.SMTP_USE_SSL:
                    smtp.starttls()
                if settings.SMTP_USERNAME:
                    smtp.login(settings.SMTP_USERNAME, settings.SMTP_PASSWORD or "")
                smtp.send_message(message)
                logger.info("SMTP SUCCESS → email sent to %s", item.destination)
    
        except smtplib.SMTPAuthenticationError as e:
            logger.error("SMTP AUTH FAILED → %s", e)
            raise
        except smtplib.SMTPException as e:
            logger.error("SMTP ERROR → %s", e)
            raise
        except Exception as e:
            logger.error("SMTP UNEXPECTED ERROR → %s", e)
            raise


class WhatsAppOTPProvider:
    provider_name = "whatsapp"

    def enqueue_otp(self, db: Session, destination: str, otp: str, context: dict) -> NotificationOutbox:
        item = NotificationOutbox(
            provider=self.provider_name,
            destination=destination,
            subject="School portal activation code",
            body=f"Your school portal activation code is {otp}.",
            payload=context,
        )
        db.add(item)
        return item

    def send_outbox(self, item: NotificationOutbox) -> None:
        payload = item.payload or {}
        if payload.get("message_type") == "document":
            send_whatsapp_document(
                phone=item.destination,
                document_link=payload.get("document_link", ""),
                filename=payload.get("filename") or "receipt.pdf",
                caption=payload.get("caption"),
            )
            return
        if payload.get("message_type") == "text":
            send_whatsapp_text(item.destination, item.body)
            return
        send_whatsapp_template(
            phone=item.destination,
            template_name=payload.get("template_name", "portal_activation_code"),
            params=payload.get("params", []),
        )


class SMSOTPProvider:
    provider_name = "sms"

    def enqueue_otp(self, db: Session, destination: str, otp: str, context: dict) -> NotificationOutbox:
        item = NotificationOutbox(
            provider=self.provider_name,
            destination=destination,
            subject="School portal activation code",
            body=f"Your school portal activation code is {otp}.",
            payload=context,
        )
        db.add(item)
        return item

    def send_outbox(self, item: NotificationOutbox) -> None:
        send_sms(item.destination, item.body)


class ActivationNotificationService:
    def __init__(self) -> None:
        self.providers: dict[str, OTPProvider] = {
            "email": EmailOTPProvider(),
            "whatsapp": WhatsAppOTPProvider(),
            "sms": SMSOTPProvider(),
        }

    def enqueue_otp(
        self,
        db: Session,
        provider_name: str,
        destination: str,
        otp: str,
        context: dict,
    ) -> NotificationOutbox:
        provider = self.providers.get(provider_name)
        if provider is None:
            raise ValueError(f"Unknown OTP provider: {provider_name}")
        return provider.enqueue_otp(db, destination, otp, context)

    def send_outbox(self, item: NotificationOutbox) -> None:
        provider = self.providers.get(item.provider)
        if provider is None:
            raise ValueError(f"Unknown notification provider: {item.provider}")
        provider.send_outbox(item)


notification_service = ActivationNotificationService()


def _normalize_indian_phone(phone: str | None) -> str:
    digits = "".join(ch for ch in str(phone or "") if ch.isdigit())
    if digits.startswith("91") and len(digits) == 12:
        digits = digits[2:]
    if len(digits) != 10:
        raise ValueError("Recipient phone must be a 10-digit Indian mobile number")
    return digits


def send_whatsapp_template(phone: str, template_name: str, params: list[str]) -> dict:
    if not settings.WHATSAPP_TOKEN or not settings.WHATSAPP_PHONE_NUMBER_ID:
        raise RuntimeError("WhatsApp Cloud API is not configured")

    destination = _normalize_indian_phone(phone)
    url = (
        f"https://graph.facebook.com/{settings.WHATSAPP_API_VERSION}/"
        f"{settings.WHATSAPP_PHONE_NUMBER_ID}/messages"
    )
    payload = {
        "messaging_product": "whatsapp",
        "to": f"91{destination}",
        "type": "template",
        "template": {
            "name": template_name,
            "language": {"code": "en"},
            "components": [{
                "type": "body",
                "parameters": [{"type": "text", "text": str(p)} for p in params],
            }],
        },
    }
    headers = {
        "Authorization": f"Bearer {settings.WHATSAPP_TOKEN}",
        "Content-Type": "application/json",
    }
    with httpx.Client(timeout=10.0) as client:
        response = client.post(url, json=payload, headers=headers)
        response.raise_for_status()
        return response.json()


def send_whatsapp_document(
    *,
    phone: str,
    document_link: str,
    filename: str = "receipt.pdf",
    caption: str | None = None,
) -> dict:
    if not settings.WHATSAPP_TOKEN or not settings.WHATSAPP_PHONE_NUMBER_ID:
        raise RuntimeError("WhatsApp Cloud API is not configured")
    if not document_link:
        raise RuntimeError("WhatsApp document link is required")

    destination = _normalize_indian_phone(phone)
    url = (
        f"https://graph.facebook.com/{settings.WHATSAPP_API_VERSION}/"
        f"{settings.WHATSAPP_PHONE_NUMBER_ID}/messages"
    )
    payload = {
        "messaging_product": "whatsapp",
        "to": f"91{destination}",
        "type": "document",
        "document": {
            "link": document_link,
            "filename": filename,
        },
    }
    if caption:
        payload["document"]["caption"] = caption
    headers = {
        "Authorization": f"Bearer {settings.WHATSAPP_TOKEN}",
        "Content-Type": "application/json",
    }
    with httpx.Client(timeout=10.0) as client:
        response = client.post(url, json=payload, headers=headers)
        response.raise_for_status()
        return response.json()


def send_whatsapp_text(phone: str, message: str) -> dict:
    if not settings.WHATSAPP_TOKEN or not settings.WHATSAPP_PHONE_NUMBER_ID:
        raise RuntimeError("WhatsApp Cloud API is not configured")

    destination = _normalize_indian_phone(phone)
    url = (
        f"https://graph.facebook.com/{settings.WHATSAPP_API_VERSION}/"
        f"{settings.WHATSAPP_PHONE_NUMBER_ID}/messages"
    )
    payload = {
        "messaging_product": "whatsapp",
        "to": f"91{destination}",
        "type": "text",
        "text": {"preview_url": False, "body": message},
    }
    headers = {
        "Authorization": f"Bearer {settings.WHATSAPP_TOKEN}",
        "Content-Type": "application/json",
    }
    with httpx.Client(timeout=10.0) as client:
        response = client.post(url, json=payload, headers=headers)
        response.raise_for_status()
        return response.json()


def send_sms(phone: str, message: str) -> dict:
    if settings.SMS_PROVIDER != "msg91":
        raise RuntimeError(f"Unsupported SMS provider: {settings.SMS_PROVIDER}")
    if not settings.MSG91_AUTH_KEY or not settings.MSG91_SENDER_ID:
        raise RuntimeError("MSG91 SMS is not configured")

    destination = _normalize_indian_phone(phone)
    payload = {
        "sender": settings.MSG91_SENDER_ID,
        "route": "4",
        "country": "91",
        "sms": [{"message": message, "to": [destination]}],
    }
    if settings.MSG91_TEMPLATE_ID:
        payload["DLT_TE_ID"] = settings.MSG91_TEMPLATE_ID
    headers = {"authkey": settings.MSG91_AUTH_KEY, "Content-Type": "application/json"}
    with httpx.Client(timeout=10.0) as client:
        response = client.post("https://api.msg91.com/api/v2/sendsms", json=payload, headers=headers)
        response.raise_for_status()
        return response.json()


TEMPLATE_PREVIEWS = {
    "payment_confirmation": "Payment of {1} received for {2}. Receipt: {3}.",
    "fee_due_reminder": "{2} has outstanding fees of {3} for {4}.",
    "low_attendance_alert": "Attendance alert for {2}: {3}% in {4}.",
    "result_published": "{2}'s {3} results are available. Overall: {4}.",
}


def _preview(template_name: str, params: list[str]) -> str:
    preview = TEMPLATE_PREVIEWS.get(template_name, template_name)
    for idx, value in enumerate(params, start=1):
        preview = preview.replace(f"{{{idx}}}", str(value))
    return preview


def enqueue_template_notification(
    db: Session,
    *,
    student_id: int | None,
    notification_type: str,
    channel: str,
    phone: str,
    template_name: str,
    params: list[str],
    idempotency_key: str,
    fallback_body: str | None = None,
) -> NotificationLog:
    destination = _normalize_indian_phone(phone)
    existing = (
        db.query(NotificationLog)
        .filter(NotificationLog.idempotency_key == idempotency_key)
        .first()
    )
    if existing:
        return existing

    body = fallback_body or _preview(template_name, params)
    item = NotificationOutbox(
        provider=channel,
        destination=destination,
        subject=template_name,
        body=body,
        payload={
            "student_id": student_id,
            "notification_type": notification_type,
            "template_name": template_name,
            "params": [str(p) for p in params],
        },
    )
    db.add(item)
    db.flush()

    log = NotificationLog(
        student_id=student_id,
        notification_type=notification_type,
        channel=channel,
        recipient_phone=destination,
        template_name=template_name,
        message_preview=body,
        status="queued",
        idempotency_key=idempotency_key,
        outbox_id=item.id,
    )
    db.add(log)
    db.flush()
    return log


def enqueue_text_notification(
    db: Session,
    *,
    student_id: int | None,
    sender_user_id: int | None,
    sender_name: str | None,
    notification_type: str,
    channel: str,
    phone: str,
    message: str,
    idempotency_key: str | None = None,
    recipients: list[str] | None = None,
    sent_count: int | None = None,
    failed_count: int | None = None,
) -> NotificationLog:
    destination = _normalize_indian_phone(phone)
    if idempotency_key:
        existing = (
            db.query(NotificationLog)
            .filter(NotificationLog.idempotency_key == idempotency_key)
            .first()
        )
        if existing:
            return existing

    item = NotificationOutbox(
        provider=channel,
        destination=destination,
        subject=notification_type,
        body=message,
        payload={
            "student_id": student_id,
            "sender_user_id": sender_user_id,
            "sender_name": sender_name,
            "notification_type": notification_type,
            "message_type": "text",
            "recipients": recipients or [destination],
            "sent_count": sent_count,
            "failed_count": failed_count,
        },
    )
    db.add(item)
    db.flush()

    log = NotificationLog(
        student_id=student_id,
        sender_user_id=sender_user_id,
        sender_name=sender_name,
        notification_type=notification_type,
        channel=channel,
        recipient_phone=destination,
        recipients=recipients or [destination],
        template_name=None,
        message_preview=message,
        sent_count=sent_count,
        failed_count=failed_count,
        status="queued",
        idempotency_key=idempotency_key,
        outbox_id=item.id,
    )
    db.add(log)
    db.flush()
    return log


def enqueue_document_notification(
    db: Session,
    *,
    student_id: int | None,
    notification_type: str,
    channel: str,
    phone: str,
    idempotency_key: str,
    document_link: str,
    filename: str,
    caption: str | None = None,
    preview_body: str | None = None,
) -> NotificationLog:
    destination = _normalize_indian_phone(phone)
    existing = db.query(NotificationLog).filter(NotificationLog.idempotency_key == idempotency_key).first()
    if existing:
        return existing

    body = preview_body or caption or "Document notification queued."
    item = NotificationOutbox(
        provider=channel,
        destination=destination,
        subject=filename,
        body=body,
        payload={
            "student_id": student_id,
            "notification_type": notification_type,
            "message_type": "document",
            "document_link": document_link,
            "filename": filename,
            "caption": caption,
        },
    )
    db.add(item)
    db.flush()

    log = NotificationLog(
        student_id=student_id,
        notification_type=notification_type,
        channel=channel,
        recipient_phone=destination,
        template_name="payment_receipt_pdf",
        message_preview=body,
        status="queued",
        idempotency_key=idempotency_key,
        outbox_id=item.id,
    )
    db.add(log)
    db.flush()
    return log


def enqueue_payment_confirmation(
    db: Session,
    payment_id: int,
    total_amount: Decimal | None = None,
) -> NotificationLog | None:
    if not settings.AUTO_SEND_PAYMENT_CONFIRMATION:
        return None

    payment = (
        db.query(FeePayment)
        .join(StudentFee, StudentFee.id == FeePayment.student_fee_id)
        .join(Student, Student.id == StudentFee.student_id)
        .filter(FeePayment.id == payment_id)
        .first()
    )
    if not payment:
        return None
    student_fee = db.query(StudentFee).filter_by(id=payment.student_fee_id).first()
    student = db.query(Student).filter_by(id=student_fee.student_id).first() if student_fee else None
    if not student:
        return None

    # When total_amount is provided, use it (covers the full payment session);
    # otherwise fall back to this single fee-head row's amount (legacy callers).
    display_amount = total_amount if total_amount is not None else Decimal(str(payment.amount_paid))
    amount = f"₹{display_amount:.0f}"
    guardian_name = student.father_name or "Parent"
    try:
        from app.routers.pdf import create_receipt_download_token
        token = create_receipt_download_token(payment.id)
        base = settings.PORTAL_PUBLIC_URL.rstrip("/")
        receipt_link = f"{base}/api/v1/pdf/receipt/{payment.id}?token={token}"
    except Exception as exc:
        raise RuntimeError(f"Could not create receipt link: {exc}") from exc

    phone = student.guardian_phone or student.contact
    if not phone:
        logger.info("Skipping payment confirmation for student_id=%s (no contact phone)", student.id)
        return None

    # Use receipt_number as the idempotency key so the whole payment session
    # (all fee-head rows sharing the same receipt) only triggers ONE notification.
    return enqueue_document_notification(
        db,
        student_id=student.id,
        notification_type="payment_confirmed",
        channel="whatsapp",
        phone=phone,
        idempotency_key=f"payment_receipt:{payment.receipt_number}:whatsapp",
        document_link=receipt_link,
        filename=f"{payment.receipt_number}.pdf",
        caption=f"Dear {guardian_name}, fee payment receipt for {student.name_en}. Amount {amount}.",
        preview_body=f"Payment receipt PDF queued for {student.name_en} ({payment.receipt_number}).",
    )


def enqueue_fee_due_reminders(db: Session, academic_year_id: int | None = None, class_id: int | None = None) -> int:
    if not settings.AUTO_SEND_FEE_REMINDERS:
        return 0

    if academic_year_id is None:
        current = db.query(AcademicYear).filter_by(is_current=True).first()
        academic_year_id = current.id if current else None

    payments_by_fee = (
        db.query(
            FeePayment.student_fee_id.label("student_fee_id"),
            func.coalesce(func.sum(FeePayment.amount_paid), 0).label("paid_amount"),
        )
        .group_by(FeePayment.student_fee_id)
        .subquery()
    )

    balances_by_student = (
        db.query(
            StudentFee.student_id.label("student_id"),
            func.coalesce(func.sum(StudentFee.net_amount), 0).label("total_due"),
            func.coalesce(func.sum(payments_by_fee.c.paid_amount), 0).label("total_paid"),
        )
        .outerjoin(payments_by_fee, payments_by_fee.c.student_fee_id == StudentFee.id)
    )
    if academic_year_id is not None:
        balances_by_student = balances_by_student.filter(StudentFee.academic_year_id == academic_year_id)
    balances_by_student = balances_by_student.group_by(StudentFee.student_id).subquery()

    query = (
        db.query(Student, balances_by_student.c.total_due, balances_by_student.c.total_paid)
        .join(balances_by_student, balances_by_student.c.student_id == Student.id)
        .filter(Student.status == StudentStatusEnum.Active)
    )
    if class_id is not None:
        query = query.filter(Student.class_id == class_id)

    queued = 0
    week_key = date.today().strftime("%G-W%V")
    for student, total_due, total_paid in query.all():
        balance = Decimal(str(total_due)) - Decimal(str(total_paid))
        if balance <= 0:
            continue
        params = [
            student.father_name or "Parent",
            student.name_en,
            f"₹{balance:.0f}",
            "school fees",
            "this week",
        ]
        phone = student.guardian_phone or student.contact
        if not phone:
            continue
        enqueue_template_notification(
            db,
            student_id=student.id,
            notification_type="fee_due",
            channel="whatsapp",
            phone=phone,
            template_name="fee_due_reminder",
            params=params,
            idempotency_key=f"fee_due:{week_key}:{student.id}:whatsapp",
            fallback_body=(
                f"Hello {params[0]}, {student.name_en} has an outstanding "
                f"fee of ₹{balance:.0f}. Please pay before this week."
            ),
        )
        queued += 1
    db.commit()
    return queued


def enqueue_low_attendance_alerts(db: Session, year: int | None = None, month: int | None = None, class_id: int | None = None) -> int:
    if not settings.AUTO_SEND_LOW_ATTENDANCE_ALERTS:
        return 0

    today = date.today()
    if year is None or month is None:
        last_month_end = date(today.year, today.month, 1) - timedelta(days=1)
        year, month = last_month_end.year, last_month_end.month

    month_label = date(year, month, 1).strftime("%B %Y")
    _, days_in_month = monthrange(year, month)
    start = date(year, month, 1)
    end = date(year, month, days_in_month)
    queued = 0

    classes_query = db.query(Class)
    if class_id is not None:
        classes_query = classes_query.filter(Class.id == class_id)
    classes = classes_query.all()
    for cls in classes:
        working_days = count_working_days_for_month(db, cls.academic_year_id, year, month)
        if working_days <= 0:
            continue
        records = (
            db.query(Student.id, func.count().label("presentish"))
            .join(Attendance, Attendance.student_id == Student.id)
            .filter(
                Student.class_id == cls.id,
                Student.status == StudentStatusEnum.Active,
                Attendance.class_id == cls.id,
                Attendance.date >= start,
                Attendance.date <= end,
                Attendance.status == "P",
            )
            .group_by(Student.id)
            .all()
        )
        present_by_student = {sid: int(count) for sid, count in records}
        students = db.query(Student).filter_by(class_id=cls.id, status=StudentStatusEnum.Active).all()
        for student in students:
            percentage = round((present_by_student.get(student.id, 0) / working_days) * 100, 1)
            if percentage >= settings.LOW_ATTENDANCE_THRESHOLD_PERCENT:
                continue
            params = [
                student.father_name or "Parent",
                student.name_en,
                f"{percentage:.1f}",
                month_label,
            ]
            phone = student.guardian_phone or student.contact
            if not phone:
                continue
            enqueue_template_notification(
                db,
                student_id=student.id,
                notification_type="low_attendance",
                channel="whatsapp",
                phone=phone,
                template_name="low_attendance_alert",
                params=params,
                idempotency_key=f"low_attendance:{year}-{month:02d}:{student.id}:whatsapp",
                fallback_body=(
                    f"Dear {params[0]}, attendance alert for {student.name_en}: "
                    f"{percentage:.1f}% in {month_label}. Minimum required is 75%."
                ),
            )
            queued += 1
    db.commit()
    return queued


def process_pending_notifications(db: Session, limit: int = 20) -> int:
    now = datetime.now(timezone.utc)
    stale_before = now - timedelta(minutes=15)
    recovered = db.query(NotificationOutbox).filter(
        NotificationOutbox.status == "sending",
        NotificationOutbox.updated_at <= stale_before,
        NotificationOutbox.attempts < NotificationOutbox.max_attempts,
    ).update(
        {
            "status": "retry",
            "next_attempt_at": now,
            "last_error": "Recovered after being stuck in sending state.",
        },
        synchronize_session=False,
    )
    if recovered:
        db.commit()
    items = (
        db.query(NotificationOutbox)
        .filter(
            NotificationOutbox.status.in_(["pending", "retry"]),
            NotificationOutbox.next_attempt_at <= now,
            NotificationOutbox.attempts < NotificationOutbox.max_attempts,
        )
        .order_by(NotificationOutbox.created_at)
        .limit(limit)
        .with_for_update(skip_locked=True)
        .all()
    )
    sent = 0
    for item in items:
        item.status = "sending"
        item.attempts += 1
        db.commit()
        try:
            notification_service.send_outbox(item)
        except Exception as exc:
            item.last_error = str(exc)
            if item.attempts >= item.max_attempts:
                item.status = "failed"
            else:
                item.status = "retry"
                item.next_attempt_at = now + timedelta(minutes=item.attempts * 2)
            if item.payload and item.payload.get("notification_type"):
                log = db.query(NotificationLog).filter_by(outbox_id=item.id).first()
                if log:
                    log.status = item.status
                    log.error_message = str(exc)
            logger.warning("Notification delivery failed for outbox %s: %s", item.id, exc)
            db.commit()
        else:
            item.status = "sent"
            item.sent_at = now
            if item.payload and item.payload.get("notification_type"):
                log = db.query(NotificationLog).filter_by(outbox_id=item.id).first()
                if log:
                    log.status = "sent"
                    log.sent_at = now
            sent += 1
            db.commit()
    return sent


def process_pending_notifications_once(limit: int = 20) -> None:
    try:
        with SessionLocal() as db:
            process_pending_notifications(db, limit=limit)
    except Exception as exc:
        logger.exception("One-shot notification delivery failed: %s", exc)


async def run_notification_worker(stop_event: asyncio.Event) -> None:
    while not stop_event.is_set():
        try:
            await asyncio.to_thread(process_pending_notifications_once, 20)
        except Exception as exc:
            logger.exception("Notification worker failed: %s", exc)
        try:
            await asyncio.wait_for(
                stop_event.wait(),
                timeout=settings.NOTIFICATION_WORKER_INTERVAL_SECONDS,
            )
        except asyncio.TimeoutError:
            pass


def enqueue_password_reset_email(db: Session, email: str, reset_link: str) -> None:
    if not settings.PASSWORD_RESET_CHANNEL_EMAIL:
        return
    body = (
        "Hello,\n\n"
        "We received a request to reset your password for your school portal account.\n"
        f"Click the link below to reset your password:\n\n{reset_link}\n\n"
        "If you did not request this, please ignore this email. This link will expire in 15 minutes."
    )
    item = NotificationOutbox(
        provider="email",
        destination=email,
        subject="Password Reset Request",
        body=body,
        payload={"notification_type": "password_reset"}
    )
    db.add(item)
    db.flush()


def enqueue_password_reset_sms(db: Session, phone: str, reset_link: str) -> None:
    if not settings.PASSWORD_RESET_CHANNEL_SMS:
        return
    try:
        destination = _normalize_indian_phone(phone)
    except ValueError:
        return  # Skip SMS if invalid phone

    body = f"Your school portal password reset link: {reset_link} (Valid 15m)"
    item = NotificationOutbox(
        provider="sms",
        destination=destination,
        subject="Password Reset Request",
        body=body,
        payload={"notification_type": "password_reset"}
    )
    db.add(item)
    db.flush()


def enqueue_password_reset_confirmation(db: Session, email: str | None, phone: str | None) -> None:
    body = "Your school portal password has been successfully reset. If you did not do this, please contact the school office immediately."
    
    if email and settings.PASSWORD_RESET_CHANNEL_EMAIL:
        item = NotificationOutbox(
            provider="email",
            destination=email,
            subject="Password Reset Confirmation",
            body=body,
            payload={"notification_type": "password_reset_confirmation"}
        )
        db.add(item)
    elif phone and settings.PASSWORD_RESET_CHANNEL_SMS:
        try:
            destination = _normalize_indian_phone(phone)
            item = NotificationOutbox(
                provider="sms",
                destination=destination,
                subject="Password Reset Confirmation",
                body=body,
                payload={"notification_type": "password_reset_confirmation"}
            )
            db.add(item)
        except ValueError:
            pass
    db.flush()
