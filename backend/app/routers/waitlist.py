"""Resident waitlist and vacancy notifications."""
from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..errors import Conflict, NotFound
from ..models import Branch, ResidentNotification, RoomType, User, WaitlistEntry
from ..schemas import WaitlistIn
from ..security import current_user, has_permission, require_resident
from ..services.availability import bookable_beds

router = APIRouter(prefix="/api/waitlist", tags=["waitlist"])


def waitlist_out(item: WaitlistEntry, viewer: User) -> dict:
    result = {"id": item.id, "branch_id": item.branch_id, "branch": item.branch.name,
              "room_type_id": item.room_type_id, "room_type": item.room_type.label if item.room_type else "Any room type",
              "move_in": item.move_in, "move_out": item.move_out, "note": item.note,
              "status": item.status, "created_at": item.created_at, "offered_at": item.offered_at}
    if viewer.role == "owner" or has_permission(viewer, "bookings"):
        result["resident"] = item.user.name
        result["email"] = item.user.email
    return result


def notify_matching_waitlist(db: Session, branch_id: int, room_type_id: int | None, available_from: date) -> int:
    entries = db.scalars(select(WaitlistEntry).where(
        WaitlistEntry.branch_id == branch_id, WaitlistEntry.status == "waiting",
        WaitlistEntry.move_in >= available_from
    ).order_by(WaitlistEntry.created_at, WaitlistEntry.id)).all()
    sent = 0
    for item in entries:
        if item.room_type_id is not None and room_type_id is not None and item.room_type_id != room_type_id:
            continue
        if item.room_type_id is not None and room_type_id is None:
            continue
        if not bookable_beds(db, branch_id, item.move_in, item.move_out, item.room_type_id):
            continue
        item.status = "offered"
        item.offered_at = datetime.now(timezone.utc)
        db.add(ResidentNotification(
            user_id=item.user_id, dedupe_key=f"waitlist:{item.id}:offer",
            title="A matching bed is available",
            body=f"A bed at {item.branch.name} may fit your requested dates. Visit Book a room to request it."
        ))
        sent += 1
    if sent:
        db.commit()
    return sent


@router.get("")
def list_waitlist(db: Session = Depends(get_db), user: User = Depends(current_user)):
    query = select(WaitlistEntry).order_by(WaitlistEntry.created_at, WaitlistEntry.id)
    if user.role != "owner" and not has_permission(user, "bookings"):
        query = query.where(WaitlistEntry.user_id == user.id)
    return [waitlist_out(item, user) for item in db.scalars(query)]


@router.post("", status_code=status.HTTP_201_CREATED)
def join_waitlist(data: WaitlistIn, db: Session = Depends(get_db), user: User = Depends(require_resident)):
    if db.get(Branch, data.branch_id) is None:
        raise NotFound("Branch not found.")
    if data.room_type_id is not None:
        room_type = db.get(RoomType, data.room_type_id)
        if room_type is None or room_type.branch_id != data.branch_id:
            raise NotFound("That room type is not in this branch.")
    existing = db.scalar(select(WaitlistEntry).where(
        WaitlistEntry.user_id == user.id, WaitlistEntry.status.in_(("waiting", "offered"))
    ))
    if existing:
        raise Conflict("You already have an active waitlist request. Cancel it before creating another.")
    item = WaitlistEntry(user_id=user.id, **data.model_dump())
    db.add(item)
    db.commit()
    db.refresh(item)
    return waitlist_out(item, user)


@router.post("/{entry_id}/cancel")
def cancel_waitlist(entry_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    item = db.get(WaitlistEntry, entry_id)
    if item is None or (item.user_id != user.id and user.role != "owner" and not has_permission(user, "bookings")):
        raise NotFound("Waitlist request not found.")
    if item.status in {"waiting", "offered"}:
        item.status = "cancelled"
        db.commit()
    return waitlist_out(item, user)
