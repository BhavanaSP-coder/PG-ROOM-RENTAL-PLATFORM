"""
support.py - help center.

Residents send a request to the owner, add follow-up messages and see the
replies and status (open, in_progress, resolved). The owner sees every
request, replies and changes the status. Residents never see each other's
requests.
"""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..errors import Conflict, NotFound
from ..models import ResidentNotification, SupportReply, SupportRequest, User
from ..schemas import SupportIn, SupportReplyIn, SupportStatusFilter, SupportUpdate
from ..security import current_user, require_owner, require_resident
from ..serializers import support_out
from ..services.availability import current_stay
from ..services.photo_storage import legacy_photo, read_photo, save_data_url

router = APIRouter(prefix="/api/support", tags=["help center"])




def _notify(db: Session, user_id: int, key: str, title: str, body: str) -> bool:
    if db.scalar(select(ResidentNotification.id).where(
        ResidentNotification.user_id == user_id, ResidentNotification.dedupe_key == key
    )) is not None:
        return False
    db.add(ResidentNotification(user_id=user_id, dedupe_key=key, title=title, body=body))
    return True


def _notify_owners(db: Session, key: str, title: str, body: str) -> None:
    for owner_id in db.scalars(select(User.id).where(User.role == "owner")):
        _notify(db, owner_id, key, title, body)


def _visible_request(db: Session, request_id: int, user: User) -> SupportRequest:
    item = db.get(SupportRequest, request_id)
    if item is None or (user.role != "owner" and item.user_id != user.id):
        raise NotFound("Help request not found.")
    return item


@router.get("")
def list_requests(
    status_filter: SupportStatusFilter | None = Query(None, alias="status"),
    branch_id: int | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    """Owner: every request. Resident: only their own."""
    q = select(SupportRequest).order_by(SupportRequest.updated_at.desc(), SupportRequest.id.desc())
    if user.role != "owner":
        q = q.where(SupportRequest.user_id == user.id)
    if status_filter:
        q = q.where(SupportRequest.status == status_filter)
    if branch_id is not None:
        q = q.where(SupportRequest.branch_id == branch_id)
    return [support_out(r) for r in db.scalars(q)]


@router.post("", status_code=status.HTTP_201_CREATED)
def create_request(data: SupportIn, db: Session = Depends(get_db), user: User = Depends(require_resident)):
    stay = current_stay(db, user.id)
    photo_path, media_type = save_data_url(data.photo_data)
    item = SupportRequest(
        user_id=user.id,
        branch_id=stay.bed.room.branch_id if stay else None,
        topic=data.topic,
        category=data.category,
        priority=data.priority,
        message=data.message,
        photo_path=photo_path,
        photo_media_type=media_type,
    )
    db.add(item)
    db.flush()
    _notify(db, user.id, f"support:{item.id}:received", "Complaint received",
            f"Your request ‘{item.topic}’ was sent to the owner.")
    _notify_owners(db, f"support:{item.id}:new", "New resident complaint",
                   f"{user.name} submitted ‘{item.topic}’ ({item.priority} priority).")
    db.commit()
    db.refresh(item)
    return support_out(item)


@router.get("/{request_id}")
def get_request(request_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    return support_out(_visible_request(db, request_id, user))


@router.get("/{request_id}/photo")
def request_photo(request_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    item = _visible_request(db, request_id, user)
    if not item.photo_path and not item.photo_data:
        raise NotFound("This request has no attached photo.")
    try:
        content, media_type = (read_photo(item.photo_path), item.photo_media_type) if item.photo_path else legacy_photo(item.photo_data)
    except (FileNotFoundError, ValueError):
        raise NotFound("This request's photo is unavailable.") from None
    return Response(content=content, media_type=media_type, headers={"X-Content-Type-Options": "nosniff"})


@router.post("/{request_id}/replies", status_code=status.HTTP_201_CREATED)
def reply(request_id: int, data: SupportReplyIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    """The owner replies, or the resident adds a follow-up to their own request."""
    item = _visible_request(db, request_id, user)
    if item.status == "resolved" and user.role != "owner":
        raise Conflict("This request is resolved. Send a new request if you still need help.")
    reply = SupportReply(author_id=user.id, message=data.message)
    item.replies.append(reply)
    item.updated_at = datetime.now(timezone.utc)
    if user.role == "owner":
        if item.status == "open":
            item.status = "in_progress"
        db.flush()
        _notify(db, item.user_id, f"support:{item.id}:reply:{reply.id}", "Owner replied to your complaint",
                f"There is a new reply on ‘{item.topic}’.")
    else:
        db.flush()
        _notify_owners(db, f"support:{item.id}:reply:{reply.id}", "Resident added a complaint update",
                       f"{user.name} added a reply to ‘{item.topic}’.")
    db.commit()
    db.refresh(item)
    return support_out(item)


@router.patch("/{request_id}")
def update_request(
    request_id: int, data: SupportUpdate, db: Session = Depends(get_db), owner: User = Depends(require_owner)
):
    item = _visible_request(db, request_id, owner)
    changes = []
    if data.status is not None and item.status != data.status:
        item.status = data.status
        changes.append(f"Status changed to {data.status.replace('_', ' ')}.")
    if data.assigned_to is not None and item.assigned_to != data.assigned_to:
        item.assigned_to = data.assigned_to
        changes.append(f"Assigned to {data.assigned_to}." if data.assigned_to else "Assignment cleared.")
    if changes:
        item.updated_at = datetime.now(timezone.utc)
        event = SupportReply(author_id=owner.id, message=" ".join(changes))
        item.replies.append(event)
        db.flush()
        _notify(db, item.user_id, f"support:{item.id}:update:{event.id}", "Complaint updated",
                f"Your complaint ‘{item.topic}’ changed: {' '.join(changes)}")
        db.commit()
        db.refresh(item)
    return support_out(item)
