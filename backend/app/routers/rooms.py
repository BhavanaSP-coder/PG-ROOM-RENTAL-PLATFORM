"""
rooms.py - room types, rooms, beds and availability.

Anyone can see which beds are bookable for some dates (GET /api/availability).
Beds in rooms under maintenance, and beds with a stay or an approved booking
for any of those dates, are never listed there.

Only the owner can add and edit room types, rooms and beds, set rent and
deposits, and mark rooms as under maintenance. A room where someone lives
(or has an approved booking) cannot be put under maintenance.
"""
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..database import begin_write_transaction, get_db
from ..errors import AppError, Conflict, NotFound
from ..models import Bed, Branch, Room, RoomType, User
from ..schemas import RoomIn, RoomTypeIn, RoomTypeUpdate, RoomUpdate
from ..security import require_owner
from ..serializers import bed_place, room_out, room_type_out
from ..services.availability import bed_statuses, bookable_beds, room_has_current_or_future_use

router = APIRouter(prefix="/api", tags=["rooms"])

MAX_BEDS_PER_ROOM = 12  # beds are labelled Bed A ... Bed L


def bed_label(index: int) -> str:
    return "Bed " + chr(ord("A") + index)


@router.get("/availability")
def availability(
    branch_id: int,
    move_in: date | None = None,
    move_out: date | None = None,
    room_type_id: int | None = None,
    db: Session = Depends(get_db),
):
    """Beds that can be booked at a branch for [move_in, move_out). Public.

    move_in defaults to today; an empty move_out means an open-ended stay. Beds that are
    only *requested* by someone are still listed: a request does not hold a bed, an approval does.
    """
    move_in = move_in or date.today()
    if move_out is not None and move_out <= move_in:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "move_out must be after move_in.")
    if db.get(Branch, branch_id) is None:
        raise NotFound("Branch not found.")
    if room_type_id is not None:
        rt = db.get(RoomType, room_type_id)
        if rt is None or rt.branch_id != branch_id:
            raise NotFound("That room type is not in this branch.")
    beds = bookable_beds(db, branch_id, move_in, move_out, room_type_id)
    return {"branch_id": branch_id, "move_in": move_in, "move_out": move_out, "beds": [bed_place(b) for b in beds]}


# ---------------------------------------------------------------- room types
@router.post("/room-types", status_code=status.HTTP_201_CREATED)
def create_room_type(
    branch_id: int, data: RoomTypeIn, db: Session = Depends(get_db), _: User = Depends(require_owner)
):
    if db.get(Branch, branch_id) is None:
        raise NotFound("Branch not found.")
    rt = RoomType(branch_id=branch_id, **data.model_dump())
    db.add(rt)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise Conflict("This branch already has a room type with that key.") from None
    return room_type_out(rt)


@router.patch("/room-types/{room_type_id}")
def update_room_type(
    room_type_id: int, data: RoomTypeUpdate, db: Session = Depends(get_db), _: User = Depends(require_owner)
):
    """Change rent, deposit or label. Current residents keep the rent agreed at move-in."""
    rt = db.get(RoomType, room_type_id)
    if rt is None:
        raise NotFound("Room type not found.")
    for field, value in data.model_dump(exclude_unset=True, exclude_none=True).items():
        setattr(rt, field, value)
    db.commit()
    return room_type_out(rt)


# ---------------------------------------------------------------- rooms and beds
@router.get("/rooms")
def list_rooms(branch_id: int | None = None, db: Session = Depends(get_db)):
    """Rooms with today's status of each bed. Public (no resident details)."""
    q = select(Room).order_by(Room.branch_id, Room.floor, Room.number)
    if branch_id is not None:
        q = q.where(Room.branch_id == branch_id)
    statuses = bed_statuses(db)
    return [room_out(room, statuses) for room in db.scalars(q)]


@router.post("/rooms", status_code=status.HTTP_201_CREATED)
def create_room(data: RoomIn, db: Session = Depends(get_db), _: User = Depends(require_owner)):
    """Owner only. The beds (Bed A, Bed B, ...) are created with the room."""
    if db.get(Branch, data.branch_id) is None:
        raise NotFound("Branch not found.")
    rt = db.get(RoomType, data.room_type_id)
    if rt is None or rt.branch_id != data.branch_id:
        raise AppError("That room type does not belong to this branch.")
    room = Room(branch_id=data.branch_id, room_type_id=rt.id, number=data.number, floor=data.floor)
    room.beds = [Bed(label=bed_label(i)) for i in range(data.beds or rt.beds_per_room)]
    db.add(room)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise Conflict("This branch already has a room with that number.") from None
    return room_out(room, bed_statuses(db))


@router.patch("/rooms/{room_id}")
def update_room(room_id: int, data: RoomUpdate, db: Session = Depends(get_db), _: User = Depends(require_owner)):
    """Owner only. Change the room type or floor, or switch maintenance on or off.

    Maintenance is refused (409) while someone lives in the room or has an approved booking for it.
    """
    # In the locked transaction, so maintenance cannot race with an approval for a bed in this room.
    begin_write_transaction(db)
    room = db.scalar(select(Room).where(Room.id == room_id).with_for_update())
    if room is None:
        raise NotFound("Room not found.")
    if data.room_type_id is not None:
        rt = db.get(RoomType, data.room_type_id)
        if rt is None or rt.branch_id != room.branch_id:
            raise AppError("That room type does not belong to this room's branch.")
        room.room_type_id = rt.id
    if data.floor is not None:
        room.floor = data.floor
    if data.under_maintenance and not room.under_maintenance and room_has_current_or_future_use(db, room):
        raise Conflict("Someone lives in this room or has an approved booking for it. Move them first.")
    if data.under_maintenance is not None:
        room.under_maintenance = data.under_maintenance
    db.commit()
    db.refresh(room)
    return room_out(room, bed_statuses(db))


@router.post("/rooms/{room_id}/beds", status_code=status.HTTP_201_CREATED)
def add_bed(room_id: int, db: Session = Depends(get_db), _: User = Depends(require_owner)):
    """Owner only. Adds the next free label (Bed A ... Bed L). 409 when the room already has 12 beds."""
    room = db.get(Room, room_id)
    if room is None:
        raise NotFound("Room not found.")
    used = {bed.label for bed in room.beds}
    label = next((bed_label(i) for i in range(MAX_BEDS_PER_ROOM) if bed_label(i) not in used), None)
    if label is None:
        raise Conflict(f"A room can have at most {MAX_BEDS_PER_ROOM} beds.")
    db.add(Bed(room_id=room.id, label=label))
    db.commit()
    db.refresh(room)
    return room_out(room, bed_statuses(db))
