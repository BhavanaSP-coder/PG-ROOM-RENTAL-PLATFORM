"""
payments.py - rent and (mock) online payments.

Residents see their rent (due, overdue or paid) and pay it through the MOCK
payment flow. The owner sees every rent charge and payment, creates each
month's rent and can record cash payments.

Payment status is decided on the server (services/payments.py), never taken
from the browser. Card details are never accepted or stored.
"""
from html import escape
import hmac
import hashlib
from datetime import date

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import settings
from ..database import get_db
from ..errors import NotFound
from ..models import Bed, Payment, RentCharge, ResidentNotification, Room, Stay, User
from ..schemas import CheckoutIn, GenerateRentIn, MockCompleteIn, PaymentStatusFilter, Period, RentStatusFilter, RazorpayVerifyIn
from ..security import current_user, require_owner, require_resident
from ..serializers import charge_out, payment_out
from ..services import payments as payment_service

router = APIRouter(prefix="/api", tags=["rent and payments"])

MOCK_NOTICE = "Payment attempt recorded."


def _notify_payment(db: Session, payment: Payment) -> None:
    status_key = payment.status
    key = f"payment:{payment.id}:{status_key}"
    if db.scalar(select(ResidentNotification.id).where(
        ResidentNotification.user_id == payment.user_id, ResidentNotification.dedupe_key == key
    )) is not None:
        return
    if payment.status == "success":
        title = "Rent payment received"
        body = f"Your rent payment of ₹{payment.amount:,} for {payment.rent_charge.period} has been recorded."
    elif payment.status == "failed":
        title = "Payment was not completed"
        body = f"Your payment attempt for {payment.rent_charge.period} was not completed. You can retry from Rent and payments."
    else:
        return
    db.add(ResidentNotification(user_id=payment.user_id, dedupe_key=key, title=title, body=body))
    db.commit()


@router.get("/rent")
def list_rent(
    status_filter: RentStatusFilter | None = Query(None, alias="status"),
    period: Period | None = Query(None, description="Month, as YYYY-MM"),
    branch_id: int | None = None,
    limit: int | None = Query(None, ge=1, le=500, description="Optional page size; omit for the full list"),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    """Rent charges with their payment attempts. Owner: everyone's. Resident: only their own."""
    q = select(RentCharge)
    if user.role != "owner":
        q = q.where(RentCharge.user_id == user.id)
    if period:
        q = q.where(RentCharge.period == period)
    today = date.today()
    if status_filter == "paid":
        q = q.where(RentCharge.paid_at.is_not(None))
    elif status_filter == "overdue":
        q = q.where(RentCharge.paid_at.is_(None), RentCharge.due_date < today)
    elif status_filter == "due":
        q = q.where(RentCharge.paid_at.is_(None), RentCharge.due_date >= today)
    if branch_id is not None:
        q = q.join(RentCharge.stay).join(Stay.bed).join(Bed.room).where(Room.branch_id == branch_id)
    q = q.order_by(RentCharge.period.desc(), RentCharge.id)
    if limit is not None:
        q = q.offset(offset).limit(limit)
    return [charge_out(c) for c in db.scalars(q)]


@router.get("/rent/{charge_id}/receipt")
def rent_receipt(charge_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    """Download a print-ready receipt for a paid rent charge."""
    charge = db.get(RentCharge, charge_id)
    if charge is None or (user.role != "owner" and charge.user_id != user.id):
        raise NotFound("Rent charge not found.")
    if charge.paid_at is None:
        from ..errors import Conflict
        raise Conflict("A receipt is available after rent is paid.")
    resident = charge.user
    branch = charge.stay.bed.room.branch
    payment = next((p for p in reversed(charge.payments) if p.status == "success"), None)
    method = (payment.payment_method.replace("netbanking", "Net banking").upper() if payment and payment.payment_method in {"upi", "card"}
              else "Net banking" if payment and payment.payment_method == "netbanking"
              else payment.provider.title() if payment else "Recorded payment")
    html = f"""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Rent receipt</title>
    <style>body{{font:16px system-ui,sans-serif;background:#f7f7f2;color:#183b35;margin:0;padding:32px}}main{{max-width:680px;margin:auto;background:#fff;padding:36px;border-radius:18px}}h1{{margin:0 0 8px}}.muted{{color:#64736b}}.total{{font-size:32px;font-weight:700;margin:26px 0}}dl{{display:grid;grid-template-columns:1fr 1fr;gap:14px}}dt{{color:#64736b;font-size:13px}}dd{{margin:3px 0 0;font-weight:600}}button{{margin-top:26px;padding:12px 18px;border:0;border-radius:999px;background:#1c5146;color:white;font-weight:700;cursor:pointer}}@media print{{body{{background:white;padding:0}}main{{box-shadow:none}}button{{display:none}}}}</style>
    <main><p class="muted">SGL PG · RENT RECEIPT</p><h1>Payment received</h1><p class="muted">Receipt for {escape(charge.period)}</p><div class="total">₹{charge.amount:,}</div>
    <dl><div><dt>Resident</dt><dd>{escape(resident.name)}</dd></div><div><dt>Branch</dt><dd>{escape(branch.name)}</dd></div>
    <div><dt>Room</dt><dd>{escape(charge.stay.bed.room.number)}</dd></div><div><dt>Payment method</dt><dd>{escape(method)}</dd></div>
    <div><dt>Paid on</dt><dd>{escape(charge.paid_at.strftime('%d %b %Y'))}</dd></div><div><dt>Rent period</dt><dd>{escape(charge.period)}</dd></div></dl>
    <button onclick="window.print()">Print / Save as PDF</button></main></html>"""
    filename = f"sgl-rent-receipt-{charge.period}-{charge.id}.html"
    return Response(content=html, media_type="text/html", headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@router.post("/rent/generate")
def generate_rent(data: GenerateRentIn, db: Session = Depends(get_db), _: User = Depends(require_owner)):
    """Owner only. Creates the month's rent for every active stay. Running it twice adds nothing."""
    created = payment_service.generate_rent(db, data.period)
    total = db.scalar(select(func.count(RentCharge.id)).where(RentCharge.period == data.period)) or 0
    return {"period": data.period, "created": created, "total": total, "existing": max(0, total - created)}


@router.post("/rent/{charge_id}/record-cash", status_code=status.HTTP_201_CREATED)
def record_cash(charge_id: int, db: Session = Depends(get_db), _: User = Depends(require_owner)):
    """Owner only. Marks rent as paid in cash or by transfer outside the app."""
    payment = payment_service.record_cash(db, charge_id)
    _notify_payment(db, payment)
    return payment_out(payment)


@router.get("/payments")
def list_payments(
    status_filter: PaymentStatusFilter | None = Query(None, alias="status"),
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    """Payment history. Owner: everyone's. Resident: only their own."""
    q = select(Payment).order_by(Payment.created_at.desc(), Payment.id.desc())
    if user.role != "owner":
        q = q.where(Payment.user_id == user.id)
    if status_filter:
        q = q.where(Payment.status == status_filter)
    return [payment_out(p) for p in db.scalars(q)]


@router.get("/payments/{payment_id}")
def get_payment(payment_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    payment = db.get(Payment, payment_id)
    if payment is None or (user.role != "owner" and payment.user_id != user.id):
        raise NotFound("Payment not found.")
    return payment_out(payment)


@router.post("/payments/checkout", status_code=status.HTTP_201_CREATED)
def checkout(data: CheckoutIn, db: Session = Depends(get_db), user: User = Depends(require_resident)):
    """Resident starts paying one of their own rent charges using the configured provider.

    Only the rent charge id is accepted: card numbers, CVVs and similar fields are refused (422).
    409 if the rent is already paid.
    """
    if settings.payment_mode == "razorpay":
        from ..services import razorpay
        charge = db.get(RentCharge, data.rent_charge_id)
        if charge is None or charge.user_id != user.id:
            raise NotFound("Rent charge not found.")
        if charge.paid_at is not None:
            from ..errors import Conflict
            raise Conflict("This rent has already been paid.")
        order = razorpay.create_order(charge.amount, f"sgl-rent-{charge.id}-{user.id}", user.id, charge.id, data.payment_method)
        payment = payment_service.checkout(db, user, data.rent_charge_id, data.payment_method,
                                           provider="razorpay", external_order_id=order["id"])
        return {**payment_out(payment), "payment_mode": "razorpay", "key_id": settings.razorpay_key_id,
                "order_id": order["id"], "amount_paise": order["amount"], "currency": order["currency"],
                "resident_name": user.name, "resident_email": user.email, "resident_phone": user.phone}
    payment = payment_service.checkout(db, user, data.rent_charge_id, data.payment_method)
    return {**payment_out(payment), "payment_mode": "mock", "notice": MOCK_NOTICE,
            "next_step": f"POST /api/payments/{payment.id}/mock-complete with outcome 'success' or 'failure'"}


@router.post("/payments/razorpay/verify")
def verify_razorpay(data: RazorpayVerifyIn, db: Session = Depends(get_db), user: User = Depends(require_resident)):
    """Verify provider signature and captured payment details before marking rent paid."""
    if settings.payment_mode != "razorpay":
        raise NotFound("Not found.")
    payment = db.get(Payment, data.payment_record_id)
    if payment is None or payment.user_id != user.id or payment.provider != "razorpay":
        raise NotFound("Payment attempt not found.")
    if payment.provider_order_id != data.razorpay_order_id:
        from ..errors import Conflict
        raise Conflict("Payment order does not match this rent charge.")
    signed = f"{data.razorpay_order_id}|{data.razorpay_payment_id}".encode()
    expected = hmac.new(settings.razorpay_key_secret.encode(), signed, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, data.razorpay_signature):
        from ..errors import Conflict
        raise Conflict("Payment verification failed. Rent has not been marked paid.")
    from ..services import razorpay
    gateway_payment = razorpay.fetch_payment(data.razorpay_payment_id)
    if (gateway_payment.get("order_id") != data.razorpay_order_id or gateway_payment.get("status") != "captured"
            or gateway_payment.get("currency") != "INR" or gateway_payment.get("amount") != payment.amount * 100):
        from ..errors import Conflict
        raise Conflict("The payment is not captured for the expected amount. Rent has not been marked paid.")
    payment = payment_service.complete_razorpay(db, user.id, payment.id, data.razorpay_payment_id)
    _notify_payment(db, payment)
    return payment_out(payment)


@router.post("/payments/{payment_id}/mock-complete")
def mock_complete(
    payment_id: int, data: MockCompleteIn, db: Session = Depends(get_db), user: User = Depends(require_resident)
):
    """MOCK ONLY. Stands in for the payment provider's page and its confirmation to the server.

    "success" marks the rent as paid; "failure" leaves it unpaid. A payment can be completed only once (409).
    This endpoint does not exist (404) unless PAYMENT_MODE is mock.
    """
    if settings.payment_mode != "mock":
        raise NotFound("Not found.")
    payment = payment_service.complete_mock(db, user, payment_id, data.outcome)
    _notify_payment(db, payment)
    return {**payment_out(payment), "notice": MOCK_NOTICE}
