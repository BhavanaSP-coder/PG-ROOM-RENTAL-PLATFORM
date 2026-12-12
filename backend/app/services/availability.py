"""
availability.py - the rules for free beds, and double-booking protection.

How a bed's status is decided (it is never stored, always worked out):
1. Its room is under maintenance          -> "maintenance"
2. A stay or an approved booking covers today -> "occupied"
3. Otherwise                               -> "vacant" (free)

A bed is *bookable* for a date range only if its room is not under maintenance
and no stay or approved booking overlaps that range. Ranges are half-open:
[move_in, move_out), and an empty end date means open-ended.

Every change of a booking's or stay's status (request, approve, reject,
cancel, move in, move out), and putting a room under maintenance
(routers/rooms.py), run inside a transaction that holds the database write
lock (BEGIN IMMEDIATE on SQLite, SELECT ... FOR UPDATE on the bed and room
rows elsewhere) and check again before writing. Two approvals for the same bed are therefore handled one after the
other, and the second one fails; an approval and a cancellation of the same
booking cannot both "win". Database rules refuse overlaps too: triggers for
beds and residents, and a unique index for one open request per resident
(models/__init__.py).
"""
from datetime import date, datetime, timezone

from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from ..database import begin_write_transaction
from ..errors import AppError, Conflict, NotFound
from ..models import Bed, Booking, Branch, Room, RoomType, Stay

FAR_FUTURE = date(9999, 12, 31)


def _end(value: date | None) -> date:
    return value or FAR_FUTURE


# ---------------------------------------------------------------- queries
def blocking_bed_ids(
    db: Session,
    start: date,
    end: date | None,
    exclude_booking_id: int | None = None,
    bed_ids: list[int] | None = None,
) -> set[int]:
    """Beds with a stay or an approved booking overlapping [start, end)."""
    end = _end(end)
    stay_q = select(Stay.bed_id).where(
        Stay.start_date < end, or_(Stay.end_date.is_(None), Stay.end_date > start)
    )
    booking_q = select(Booking.bed_id).where(
        Booking.status == "approved",
        Booking.bed_id.is_not(None),
        Booking.move_in < end,
        or_(Booking.move_out.is_(None), Booking.move_out > start),
    )
    if exclude_booking_id is not None:
        booking_q = booking_q.where(Booking.id != exclude_booking_id)
        stay_q = stay_q.where(or_(Stay.booking_id.is_(None), Stay.booking_id != exclude_booking_id))
    if bed_ids is not None:
        stay_q = stay_q.where(Stay.bed_id.in_(bed_ids))
        booking_q = booking_q.where(Booking.bed_id.in_(bed_ids))
    return set(db.scalars(stay_q)) | set(db.scalars(booking_q))


def bed_is_bookable(
    db: Session, bed: Bed, start: date, end: date | None, exclude_booking_id: int | None = None
) -> bool:
    if bed.room.under_maintenance:
        return False
    return not blocking_bed_ids(db, start, end, exclude_booking_id, bed_ids=[bed.id])


def bed_statuses(db: Session, on: date | None = None) -> dict[int, str]:
    """Status of every bed on one day (default today): vacant, occupied or maintenance."""
    on = on or date.today()
    next_day = date.fromordinal(on.toordinal() + 1)
    busy = blocking_bed_ids(db, on, next_day)
    statuses: dict[int, str] = {}
    for bed_id, under_maintenance in db.execute(select(Bed.id, Room.under_maintenance).join(Bed.room)):
        if under_maintenance:
            statuses[bed_id] = "maintenance"
        elif bed_id in busy:
            statuses[bed_id] = "occupied"
        else:
            statuses[bed_id] = "vacant"
    return statuses


def bookable_beds(
    db: Session, branch_id: int, start: date, end: date | None, room_type_id: int | None = None
) -> list[Bed]:
    q = (
        select(Bed)
        .join(Bed.room)
        .where(Room.branch_id == branch_id, Room.under_maintenance.is_(False))
        .options(selectinload(Bed.room).selectinload(Room.room_type))
        .order_by(Room.floor, Room.number, Bed.label)
    )
    if room_type_id is not None:
        q = q.where(Room.room_type_id == room_type_id)
    blocked = blocking_bed_ids(db, start, end)
    return [bed for bed in db.scalars(q) if bed.id not in blocked]


def branch_counts(branch: Branch, statuses: dict[int, str]) -> dict:
    counts = {"rooms": len(branch.rooms), "beds": 0, "vacant": 0, "occupied": 0, "maintenance": 0}
    for room in branch.rooms:
        for bed in room.beds:
            counts["beds"] += 1
            counts[statuses[bed.id]] += 1
    counts["occupancy_percent"] = round(counts["occupied"] * 100 / counts["beds"]) if counts["beds"] else 0
    return counts


def room_has_current_or_future_use(db: Session, room: Room) -> bool:
    today = date.today()
    bed_ids = [bed.id for bed in room.beds]
    if not bed_ids:
        return False
    return bool(blocking_bed_ids(db, today, None, bed_ids=bed_ids))


def open_booking_for(db: Session, user_id: int) -> Booking | None:
    return db.scalar(
        select(Booking).where(Booking.user_id == user_id, Booking.status.in_(("requested", "approved")))
    )


# ---------------------------------------------------------------- writes that must not race
def _lock_bed(db: Session, bed_id: int) -> Bed:
    bed = db.scalar(select(Bed).where(Bed.id == bed_id).with_for_update())
    if bed is None:
        raise NotFound("Bed not found.")
    # Also lock the room, so it cannot be put under maintenance meanwhile (matters on PostgreSQL).
    db.scalar(select(Room).where(Room.id == bed.room_id).with_for_update())
    return bed


def create_booking(
    db: Session,
    user_id: int,
    branch_id: int,
    room_type_id: int | None,
    bed_id: int | None,
    move_in: date,
    move_out: date | None,
    note: str = "",
) -> Booking:
    """A resident's request. It does not hold the bed: only an approval does."""
    begin_write_transaction(db)
    try:
        if db.get(Branch, branch_id) is None:
            raise NotFound("Branch not found.")
        # Checked inside the lock, so two requests sent at the same moment cannot both pass.
        if open_booking_for(db, user_id) is not None:
            raise Conflict("You already have a booking request waiting or approved. Cancel it first to ask again.")
        if bed_id is not None:
            bed = db.get(Bed, bed_id)
            if bed is None or bed.room.branch_id != branch_id:
                raise AppError("That bed is not in the chosen branch.")
            if room_type_id is not None and bed.room.room_type_id != room_type_id:
                raise AppError("That bed is not of the chosen room type.")
            if not bed_is_bookable(db, bed, move_in, move_out):
                raise Conflict("That bed is not available for these dates. Pick another bed or other dates.")
            room_type_id = bed.room.room_type_id
        else:
            rt = db.get(RoomType, room_type_id)
            if rt is None or rt.branch_id != branch_id:
                raise AppError("That room type is not in the chosen branch.")
            if not bookable_beds(db, branch_id, move_in, move_out, room_type_id):
                raise Conflict("No beds of this room type are free for these dates.")
        booking = Booking(
            user_id=user_id,
            branch_id=branch_id,
            room_type_id=room_type_id,
            bed_id=bed_id,
            move_in=move_in,
            move_out=move_out,
            note=note,
            status="requested",
        )
        db.add(booking)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise Conflict("You already have a booking request waiting or approved.") from None
    except Exception:
        db.rollback()
        raise
    return booking


def _decide(db: Session, booking: Booking, new_status: str, note: str | None = None) -> None:
    booking.status = new_status
    if note is not None:
        booking.decision_note = note
    booking.decided_at = datetime.now(timezone.utc)
    db.commit()


def cancel_booking(db: Session, booking_id: int, user_id: int | None) -> Booking:
    """Cancel before move-in. user_id = the resident cancelling their own; None = the owner."""
    begin_write_transaction(db)
    try:
        booking = db.get(Booking, booking_id)
        # A resident asking for someone else's booking gets the same answer as for a missing one.
        if booking is None or (user_id is not None and booking.user_id != user_id):
            raise NotFound("Booking not found.")
        if booking.status not in ("requested", "approved"):
            raise Conflict(f"A {booking.status} booking cannot be cancelled.")
        _decide(db, booking, "cancelled")
    except Exception:
        db.rollback()
        raise
    return booking


def reject_booking(db: Session, booking_id: int, reason: str = "") -> Booking:
    begin_write_transaction(db)
    try:
        booking = db.get(Booking, booking_id)
        if booking is None:
            raise NotFound("Booking not found.")
        if booking.status != "requested":
            raise Conflict(f"Only requested bookings can be rejected (this one is {booking.status}).")
        _decide(db, booking, "rejected", reason)
    except Exception:
        db.rollback()
        raise
    return booking


def approve_booking(db: Session, booking_id: int, bed_id: int | None, note: str = "") -> Booking:
    begin_write_transaction(db)
    try:
        booking = db.get(Booking, booking_id)
        if booking is None:
            raise NotFound("Booking not found.")
        if booking.status != "requested":
            raise Conflict(f"Only requested bookings can be approved (this one is {booking.status}).")
        bed_id = bed_id or booking.bed_id
        if bed_id is None:
            raise AppError("This request names only a room type. Choose a bed (bed_id) to approve it.")
        bed = _lock_bed(db, bed_id)
        if bed.room.branch_id != booking.branch_id:
            raise AppError("That bed is not in the branch the resident asked for.")
        if bed.room.under_maintenance:
            raise Conflict("That bed's room is under maintenance.")
        if blocking_bed_ids(db, booking.move_in, booking.move_out, booking.id, bed_ids=[bed.id]):
            raise Conflict("That bed is already taken for some of these dates.")
        booking.bed_id = bed.id
        _decide(db, booking, "approved", note)
    except IntegrityError:
        db.rollback()
        raise Conflict("That bed is already taken for some of these dates.") from None
    except Exception:
        db.rollback()
        raise
    return booking


def move_in(db: Session, booking_id: int, day: date | None) -> Stay:
    """Start a stay for an approved booking.

    A resident who already lives somewhere is changing rooms: their stay that is
    still running on `day` ends on `day`, so one person never has two beds at once.
    The first month's rent is added unless the resident already has rent for that
    month (from the room they are leaving): a room change never bills a month twice.
    """
    from .payments import create_rent_charge  # avoid a circular import

    day = day or date.today()
    begin_write_transaction(db)
    try:
        booking = db.get(Booking, booking_id)
        if booking is None:
            raise NotFound("Booking not found.")
        if booking.status != "approved":
            raise Conflict(f"Only approved bookings can move in (this one is {booking.status}).")
        if booking.move_out is not None and day >= booking.move_out:
            raise AppError("The move-in date must be before the booking's move-out date.")
        bed = _lock_bed(db, booking.bed_id)
        if bed.room.under_maintenance:
            raise Conflict("That bed's room is under maintenance.")
        if blocking_bed_ids(db, day, booking.move_out, booking.id, bed_ids=[bed.id]):
            raise Conflict("That bed is already taken for some of these dates.")

        previous = db.scalars(
            select(Stay).where(Stay.user_id == booking.user_id, or_(Stay.end_date.is_(None), Stay.end_date > day))
        ).all()
        for old in previous:
            if old.start_date > day:
                raise Conflict("The resident's current stay starts after this move-in date.")
            old.end_date = day
            if old.booking is not None and old.booking.status == "moved_in":
                old.booking.status = "completed"
        db.flush()

        stay = Stay(
            user_id=booking.user_id,
            bed_id=bed.id,
            booking_id=booking.id,
            start_date=day,
            end_date=None,
            monthly_rent=bed.room.room_type.monthly_rent,
        )
        db.add(stay)
        db.flush()
        # Once move-in is recorded, the stay date is the actual date of allocation.
        # Keep the booking history in sync if the owner records it before/after the requested date.
        booking.move_in = day
        booking.status = "moved_in"
        create_rent_charge(db, stay, f"{day:%Y-%m}", due=day)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise Conflict("That bed is already occupied for some of these dates.") from None
    except Exception:
        db.rollback()
        raise
    return stay


def move_out(db: Session, stay_id: int, day: date | None) -> Stay:
    day = day or date.today()
    begin_write_transaction(db)
    try:
        stay = db.get(Stay, stay_id)
        if stay is None:
            raise NotFound("Stay not found.")
        if stay.end_date is not None:
            raise Conflict("This resident has already moved out of that bed.")
        if day < stay.start_date:
            raise AppError("The move-out date cannot be before the move-in date.")
        stay.end_date = day
        if stay.booking is not None and stay.booking.status == "moved_in":
            stay.booking.status = "completed"
        db.commit()
    except Exception:
        db.rollback()
        raise
    return stay


def current_stay(db: Session, user_id: int) -> Stay | None:
    today = date.today()
    return db.scalar(
        select(Stay)
        .where(
            Stay.user_id == user_id,
            Stay.start_date <= today,
            or_(Stay.end_date.is_(None), Stay.end_date > today),
        )
        .order_by(Stay.start_date.desc())
    )


def upcoming_stay(db: Session, user_id: int) -> Stay | None:
    """The next assigned stay whose start date is still in the future."""
    today = date.today()
    return db.scalar(
        select(Stay)
        .where(
            Stay.user_id == user_id,
            Stay.start_date > today,
            or_(Stay.end_date.is_(None), Stay.end_date > today),
        )
        .order_by(Stay.start_date.asc())
    )
