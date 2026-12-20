import json

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models.base_models import OnlinePaymentOrder, StudentFee
from app.routers.auth import CurrentUser, ensure_student_access, require_role, limiter
from app.schemas.payments import (
    CreateOrderRequest,
    CreateOrderResponse,
    OnlinePaymentOrderOut,
    PaymentOrderStatusResponse,
    VerifyPaymentRequest,
    VerifyPaymentResponse,
)
from app.services import payment_service

router = APIRouter(prefix="/api/v1/payments", tags=["Online Payments"])
public_router = APIRouter(prefix="/api/v1/payments", tags=["Online Payments"])


@router.post("/create-order", response_model=CreateOrderResponse)
@limiter.limit("10/minute")
def create_order(
    request: Request,
    body: CreateOrderRequest,
    db: Session = Depends(get_db),
    user: CurrentUser = Depends(require_role("admin", "parent")),
):
    if body.scope == "current_year":
        return payment_service.create_current_year_order(
            db,
            user,
            body.student_id,
            body.amount,
            body.months_to_cover,
        )
    return payment_service.create_razorpay_order(db, user, body.student_fee_id, body.amount)


@router.post("/verify", response_model=VerifyPaymentResponse)
@limiter.limit("10/minute")
def verify_payment(
    request: Request,
    body: VerifyPaymentRequest,
    db: Session = Depends(get_db),
    user: CurrentUser = Depends(require_role("admin", "parent")),
):
    payments = payment_service.verify_payment(
        db,
        user,
        body.razorpay_order_id,
        body.razorpay_payment_id,
        body.razorpay_signature,
    )
    return {"success": True, "receipt_number": payment_service._receipt_summary(payments)}


@router.get("/order-status/{razorpay_order_id}", response_model=PaymentOrderStatusResponse)
def get_order_status(
    razorpay_order_id: str,
    db: Session = Depends(get_db),
    user: CurrentUser = Depends(require_role("admin", "parent")),
):
    order = db.query(OnlinePaymentOrder).filter_by(razorpay_order_id=razorpay_order_id).first()
    if not order:
        raise HTTPException(status_code=404, detail="Payment order not found")
    student_id = order.student_id
    if not student_id and order.student_fee_id:
        student_fee = db.query(StudentFee).filter_by(id=order.student_fee_id).first()
        if not student_fee:
            raise HTTPException(status_code=404, detail="Fee record not found")
        student_id = student_fee.student_id
    ensure_student_access(db, user, student_id)
    return {
        "razorpay_order_id": order.razorpay_order_id,
        "student_fee_id": order.student_fee_id,
        "student_id": student_id,
        "scope": order.scope,
        "payment_option": order.payment_option,
        "status": order.status,
        "amount": order.amount,
        "net_amount": order.net_amount,
        "platform_charge": order.platform_charge,
        "gross_amount": order.gross_amount,
        "currency": order.currency,
        "receipt_number": payment_service.get_order_receipt_summary(db, order.id),
        "failure_reason": order.failure_reason,
        "created_at": order.created_at,
        "paid_at": order.paid_at,
    }


@router.get("/history/{student_id}", response_model=list[OnlinePaymentOrderOut])
def get_payment_history(
    student_id: int,
    db: Session = Depends(get_db),
    user: CurrentUser = Depends(require_role("admin", "parent")),
):
    ensure_student_access(db, user, student_id)
    from datetime import datetime
    from decimal import Decimal
    from sqlalchemy import or_
    from app.models.base_models import FeePayment, Enrollment
    from app.pdf.report_pdf import get_period_label

    orders = (
        db.query(OnlinePaymentOrder)
        .outerjoin(StudentFee, StudentFee.id == OnlinePaymentOrder.student_fee_id)
        .filter((OnlinePaymentOrder.student_id == student_id) | (StudentFee.student_id == student_id))
        .order_by(OnlinePaymentOrder.created_at.desc(), OnlinePaymentOrder.id.desc())
        .all()
    )

    history_items: list[OnlinePaymentOrderOut] = []
    seen_online_receipts: set[str] = set()

    for order in orders:
        receipt_no = payment_service.get_order_receipt_summary(db, order.id)
        payment_id = None
        period_lbl = None
        mode = "online"

        if order.status == "paid":
            first_pay = (
                db.query(FeePayment)
                .filter(FeePayment.online_order_id == order.id)
                .order_by(FeePayment.id)
                .first()
            )
            if first_pay:
                payment_id = first_pay.id
                mode = first_pay.mode or "online"
                period_lbl = get_period_label(first_pay.months_covered, order.payment_option)
                if first_pay.receipt_number:
                    seen_online_receipts.add(first_pay.receipt_number)
            else:
                period_lbl = get_period_label(None, order.payment_option)
        else:
            period_lbl = get_period_label(None, order.payment_option)

        item = OnlinePaymentOrderOut.model_validate(order).model_copy(
            update={
                "student_id": order.student_id or (order.student_fee.student_id if order.student_fee else None),
                "receipt_number": receipt_no,
                "payment_id": payment_id,
                "period_label": period_lbl,
                "mode": mode,
            }
        )
        history_items.append(item)

    sf_ids = [
        sf.id
        for sf in db.query(StudentFee)
        .outerjoin(Enrollment, Enrollment.id == StudentFee.enrollment_id)
        .filter(or_(StudentFee.student_id == student_id, Enrollment.student_id == student_id))
        .all()
    ]

    if sf_ids:
        manual_payments = (
            db.query(FeePayment)
            .filter(FeePayment.student_fee_id.in_(sf_ids), FeePayment.online_order_id.is_(None))
            .order_by(FeePayment.payment_date.desc(), FeePayment.id.desc())
            .all()
        )

        grouped_manual: dict[str, list[FeePayment]] = {}
        for p in manual_payments:
            key = p.receipt_number or f"manual-{p.id}"
            if key not in seen_online_receipts:
                grouped_manual.setdefault(key, []).append(p)

        for key, p_group in grouped_manual.items():
            first = p_group[0]
            total_amt = Decimal(str(sum(p.amount_paid for p in p_group)))
            p_date = first.payment_date
            dt = datetime(p_date.year, p_date.month, p_date.day) if p_date else None

            manual_item = OnlinePaymentOrderOut(
                id=first.id,
                student_id=student_id,
                scope="manual",
                payment_option=str(first.months_covered) if first.months_covered else None,
                razorpay_order_id=first.receipt_number or f"MANUAL-{first.id}",
                amount=total_amt,
                net_amount=total_amt,
                platform_charge=Decimal("0.00"),
                gross_amount=total_amt,
                currency="INR",
                status="paid",
                created_at=dt,
                paid_at=dt,
                receipt_number=first.receipt_number,
                payment_id=first.id,
                period_label=get_period_label(first.months_covered),
                mode=first.mode or "Cash",
            )
            history_items.append(manual_item)

    history_items.sort(key=lambda x: x.created_at or datetime.min, reverse=True)
    return history_items


@public_router.post("/webhook")
async def razorpay_webhook(request: Request, db: Session = Depends(get_db)):
    body = await request.body()
    payment_service.verify_webhook_signature(
        body,
        request.headers.get("X-Razorpay-Signature"),
    )
    try:
        payload = json.loads(body)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise HTTPException(status_code=400, detail="Invalid webhook JSON payload") from exc
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Webhook payload must be a JSON object")
    event = payload.get("event")
    if event == "payment.captured":
        entity = payload.get("payload", {}).get("payment", {}).get("entity", {})
        order_id = entity.get("order_id")
        if order_id:
            order = db.query(OnlinePaymentOrder).filter_by(razorpay_order_id=order_id).first()
            if order and order.status != "paid":
                payment_service.mark_order_paid_from_webhook(db, order, entity)
    return {"status": "ok"}
