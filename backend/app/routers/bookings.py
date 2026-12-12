"""
bookings.py - booking requests.

Residents send a request for a bed (or just a room type) with move-in and
optional move-out dates. The owner approves (choosing a bed if needed) or
rejects it, and later records the move-in. Approving and moving in use
services/availability.py, so the same bed can never be booked twice.

Booking status: requested -> approved -> moved_in -> completed
                requested -> rejected | cancelled ;  approved -> cancelled

A resident can have only one request that is waiting or approved at a time
(checked in the locked transaction and by a unique index in the database).
"""
from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..errors import NotFound
from ..models import Booking, ResidentNotification, User
from ..schemas import ApproveIn, BookingIn, BookingStatusFilter, MoveInIn, RejectIn
from ..security import current_user, require_owner, require_resident
from ..serializers import booking_out, stay_out
from ..services import availability

router = APIRouter(prefix="/api/bookings", tags=["bookings"])


def _notify(db: Session, user_id: int, key: str, title: str, body: str) -> None:
    from sqlalchemy import select
    if db.scalar(select(ResidentNotification.id).where(ResidentNotification.user_id == user_id,
                                                        ResidentNotification.dedupe_key == key)) is None:
        db.add(ResidentNotification(user_id=user_id, dedupe_key=key, title=title, body=body))
        db.commit()


def _visible_booking(db: Session, booking_id: int, user: User) -> Booking:
    booking = db.get(Booking, booking_id)
    # A resident asking for someone else's booking gets the same answer as for a missing one.
    if booking is None or (user.role != "owner" and booking.user_id != user.id):
        raise NotFound("Booking not found.")
    return booking


@router.post("", status_code=status.HTTP_201_CREATED)
def create_booking(data: BookingIn, db: Session = Depends(get_db), user: User = Depends(require_resident)):
    """Resident only. Ask for a bed (bed_id) or any bed of a room type (room_type_id).

    409 if the bed is not free for those dates, or if you already have a request waiting or approved.
    """
    booking = availability.create_booking(
        db, user.id, data.branch_id, data.room_type_id, data.bed_id, data.move_in, data.move_out, data.note
    )
    _notify(db, user.id, f"booking:{booking.id}:requested", "Booking request received",
            f"Your room request for {booking.move_in.isoformat()} was sent to the owner.")
    for owner_id in db.scalars(select(User.id).where(User.role == "owner")):
        _notify(db, owner_id, f"booking:{booking.id}:owner-request", "New room request",
                f"{user.name} requested a room for {booking.move_in.isoformat()}.")
    return booking_out(booking)


@router.get("")
def list_bookings(
    status_filter: BookingStatusFilter | None = Query(None, alias="status"),
    branch_id: int | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    """Owner: all booking requests (filter by status and branch_id). Resident: only their own."""
    q = select(Booking).order_by(Booking.created_at.desc(), Booking.id.desc())
    if user.role != "owner":
        q = q.where(Booking.user_id == user.id)
    if status_filter:
        q = q.where(Booking.status == status_filter)
    if branch_id is not None:
        q = q.where(Booking.branch_id == branch_id)
    return [booking_out(b) for b in db.scalars(q)]


@router.get("/{booking_id}")
def get_booking(booking_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    return booking_out(_visible_booking(db, booking_id, user))


@router.post("/{booking_id}/cancel")
def cancel_booking(booking_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    """The resident (their own) or the owner cancels a booking that has not moved in yet. The bed is freed."""
    booking = availability.cancel_booking(db, booking_id, None if user.role == "owner" else user.id)
    source = "The owner cancelled your room request." if user.role == "owner" else "Your room request was cancelled."
    _notify(db, booking.user_id, f"booking:{booking.id}:cancelled", "Booking cancelled", source)
    if user.role != "owner":
        for owner_id in db.scalars(select(User.id).where(User.role == "owner")):
            _notify(db, owner_id, f"booking:{booking.id}:resident-cancelled", "Room request cancelled",
                    f"{booking.user.name} cancelled their room request for {booking.move_in.isoformat()}.")
    return booking_out(booking)


@router.post("/{booking_id}/approve")
def approve_booking(
    booking_id: int, data: ApproveIn | None = None, db: Session = Depends(get_db), _: User = Depends(require_owner)
):
    """Owner only. Give the bed (bed_id is needed if the request named only a room type).

    409 if the bed is already taken for any of the dates, also when two approvals arrive at the same moment.
    """
    data = data or ApproveIn()
    booking = availability.approve_booking(db, booking_id, data.bed_id, data.note)
    _notify(db, booking.user_id, f"booking:{booking.id}:approved", "Room request approved",
            f"Your room request was approved for {booking.move_in.isoformat()}. Check your booking page for the room assignment.")
    return booking_out(booking)


@router.post("/{booking_id}/reject")
def reject_booking(
    booking_id: int, data: RejectIn | None = None, db: Session = Depends(get_db), _: User = Depends(require_owner)
):
    """Owner only. Reject a waiting request, with an optional reason the resident can see."""
    data = data or RejectIn()
    booking = availability.reject_booking(db, booking_id, data.reason)
    _notify(db, booking.user_id, f"booking:{booking.id}:rejected", "Room request update",
            data.reason or "The owner could not approve this room request.")
    return booking_out(booking)


@router.post("/{booking_id}/move-in", status_code=status.HTTP_201_CREATED)
def record_move_in(
    booking_id: int, data: MoveInIn | None = None, db: Session = Depends(get_db), _: User = Depends(require_owner)
):
    """Owner records that the resident has moved in: starts a stay and the first month's rent."""
    data = data or MoveInIn()
    stay = availability.move_in(db, booking_id, data.date)
    _notify(db, stay.user_id, f"booking:{booking_id}:moved_in", "Move-in recorded",
            f"Your stay began on {stay.start_date.isoformat()}. Your room details are available in your dashboard.")
    return stay_out(stay)
