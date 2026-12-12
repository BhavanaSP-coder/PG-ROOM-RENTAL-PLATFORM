"""Rent ledger, mock payment completion, and provider verification.

Mock completion is available only in mock mode. Razorpay checkout stores only
provider order/payment references; the API verifies the signature and checks
captured amount and currency with the provider before marking rent paid. No
card numbers or CVVs are accepted or stored.
"""
import secrets
from calendar import monthrange
from datetime import date, datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..database import begin_write_transaction
from ..errors import Conflict, NotFound
from ..models import Payment, RentCharge, Stay, User


def due_date_for(period: str) -> date:
    year, month = (int(part) for part in period.split("-"))
    return date(year, month, min(settings.rent_due_day, monthrange(year, month)[1]))


def create_rent_charge(db: Session, stay: Stay, period: str, due: date | None = None) -> RentCharge | None:
    """Add the rent for one month of a stay, unless the resident already has rent for that month.

    One charge per resident per month: after a room change in the middle of a
    month, that month is billed once (at the rent of the room they had first)
    and the new rent applies from the next month.
    """
    existing = db.scalar(
        select(RentCharge.id).where(RentCharge.user_id == stay.user_id, RentCharge.period == period).limit(1)
    )
    if existing is not None:
        return None
    charge = RentCharge(
        user_id=stay.user_id,
        stay_id=stay.id,
        period=period,
        amount=stay.monthly_rent,
        due_date=due or due_date_for(period),
    )
    db.add(charge)
    db.flush()
    return charge


def generate_rent(db: Session, period: str) -> int:
    """Create the month's rent for every resident with a stay during that month. Safe to run twice,
    also at the same moment (the second run waits for the write lock and then adds nothing)."""
    year, month = (int(part) for part in period.split("-"))
    first = date(year, month, 1)
    last = date(year, month, monthrange(year, month)[1])
    begin_write_transaction(db)
    try:
        stays = db.scalars(
            select(Stay)
            .where(Stay.start_date <= last, (Stay.end_date.is_(None)) | (Stay.end_date > first))
            .order_by(Stay.start_date, Stay.id)
        ).all()
        created = sum(1 for stay in stays if create_rent_charge(db, stay, period) is not None)
        db.commit()
    except Exception:
        db.rollback()
        raise
    return created


def charge_status(charge: RentCharge, today: date | None = None) -> str:
    if charge.paid_at is not None:
        return "paid"
    if charge.due_date < (today or date.today()):
        return "overdue"
    return "due"


def checkout(db: Session, user: User, charge_id: int, payment_method: str = "upi", *, provider: str = "mock", external_order_id: str | None = None) -> Payment:
    charge = db.get(RentCharge, charge_id)
    if charge is None or charge.user_id != user.id:
        # Same answer for "does not exist" and "belongs to someone else".
        raise NotFound("Rent charge not found.")
    if charge.paid_at is not None:
        raise Conflict("This rent has already been paid.")
    payment = Payment(
        user_id=user.id,
        rent_charge_id=charge.id,
        amount=charge.amount,
        status="pending",
        provider=provider,
        payment_method=payment_method,
        provider_order_id=external_order_id or f"mock_order_{secrets.token_hex(8)}",
    )
    db.add(payment)
    db.commit()
    return payment


def complete_mock(db: Session, user: User, payment_id: int, outcome: str) -> Payment:
    begin_write_transaction(db)
    try:
        payment = db.get(Payment, payment_id)
        if payment is None or payment.user_id != user.id:
            raise NotFound("Payment not found.")
        if payment.provider != "mock":
            raise Conflict("Only mock payments can be completed here.")
        if payment.status != "pending":
            raise Conflict(f"This payment is already {payment.status}.")
        now = datetime.now(timezone.utc)
        charge = payment.rent_charge
        if outcome == "success" and charge.paid_at is None:
            payment.status = "success"
            payment.provider_payment_id = f"mock_pay_{secrets.token_hex(8)}"
            charge.paid_at = now
        elif outcome == "success":
            payment.status = "failed"
            payment.failure_reason = "Rent was already paid by another payment. Nothing was charged."
        else:
            payment.status = "failed"
            payment.failure_reason = "The (mock) payment provider declined the payment."
        payment.verified_at = now
        db.commit()
    except Exception:
        db.rollback()
        raise
    return payment


def record_cash(db: Session, charge_id: int) -> Payment:
    """Owner records rent paid in cash or by bank transfer outside the app."""
    begin_write_transaction(db)
    try:
        charge = db.get(RentCharge, charge_id)
        if charge is None:
            raise NotFound("Rent charge not found.")
        if charge.paid_at is not None:
            raise Conflict("This rent has already been paid.")
        now = datetime.now(timezone.utc)
        payment = Payment(
            user_id=charge.user_id,
            rent_charge_id=charge.id,
            amount=charge.amount,
            status="success",
            provider="cash",
            provider_order_id=f"cash_{secrets.token_hex(8)}",
            verified_at=now,
        )
        charge.paid_at = now
        db.add(payment)
        db.commit()
    except Exception:
        db.rollback()
        raise
    return payment


def complete_razorpay(db: Session, user_id: int, payment_id: int, gateway_payment_id: str) -> Payment:
    """Mark rent paid after server-side signature and captured-status checks."""
    begin_write_transaction(db)
    try:
        payment = db.get(Payment, payment_id)
        if payment is None or payment.user_id != user_id or payment.provider != "razorpay":
            raise NotFound("Payment not found.")
        if payment.status == "success" and payment.provider_payment_id == gateway_payment_id:
            db.commit()
            return payment
        if payment.status != "pending":
            raise Conflict(f"This payment is already {payment.status}.")
        if payment.rent_charge.paid_at is not None:
            raise Conflict("This rent was already paid. No second payment was recorded.")
        now = datetime.now(timezone.utc)
        payment.status = "success"
        payment.provider_payment_id = gateway_payment_id
        payment.verified_at = now
        payment.rent_charge.paid_at = now
        db.commit()
    except Exception:
        db.rollback()
        raise
    return payment
