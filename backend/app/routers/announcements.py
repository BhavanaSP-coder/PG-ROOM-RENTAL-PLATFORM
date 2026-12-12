"""
announcements.py - notices.

The owner posts a notice for Branch 1, Branch 2 or both (branch_id empty).
Residents see only the notices for their own branch plus those for both.
A resident who does not live at SGL yet sees only notices for both branches.
"""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..errors import NotFound
from ..models import Announcement, Branch, ResidentNotification, User
from ..schemas import AnnouncementIn, AnnouncementUpdate
from ..security import current_user, require_owner
from ..serializers import announcement_out
from ..services.availability import current_stay

router = APIRouter(prefix="/api/announcements", tags=["announcements"])


def _notify_audience(db: Session, item: Announcement, key: str) -> None:
    residents = db.scalars(select(User).where(User.role == "resident")).all()
    for resident in residents:
        stay = current_stay(db, resident.id)
        if stay is None:
            continue
        if item.branch_id is None or stay.bed.room.branch_id == item.branch_id:
            if db.scalar(select(ResidentNotification.id).where(
                ResidentNotification.user_id == resident.id, ResidentNotification.dedupe_key == key
            )) is None:
                db.add(ResidentNotification(user_id=resident.id, dedupe_key=key,
                                            title=f"New notice · {item.title}", body=item.body))


@router.get("")
def list_announcements(
    branch_id: int | None = None, db: Session = Depends(get_db), user: User = Depends(current_user)
):
    """Owner: all notices (branch_id narrows to one branch plus shared ones). Resident: their branch's
    notices plus those for both branches; branch_id is ignored for residents."""
    q = select(Announcement).order_by(Announcement.created_at.desc(), Announcement.id.desc())
    if user.role == "owner":
        if branch_id is not None:
            q = q.where(or_(Announcement.branch_id == branch_id, Announcement.branch_id.is_(None)))
    else:
        stay = current_stay(db, user.id)
        own_branch = stay.bed.room.branch_id if stay else None
        q = q.where(or_(Announcement.branch_id.is_(None), Announcement.branch_id == own_branch))
    return [announcement_out(a) for a in db.scalars(q)]


@router.post("", status_code=status.HTTP_201_CREATED)
def create_announcement(data: AnnouncementIn, db: Session = Depends(get_db), owner: User = Depends(require_owner)):
    if data.branch_id is not None and db.get(Branch, data.branch_id) is None:
        raise NotFound("Branch not found.")
    item = Announcement(title=data.title, body=data.body, branch_id=data.branch_id, created_by=owner.id)
    db.add(item)
    db.flush()
    _notify_audience(db, item, f"announcement:{item.id}")
    db.commit()
    return announcement_out(item)


@router.patch("/{announcement_id}")
def update_announcement(
    announcement_id: int, data: AnnouncementUpdate, db: Session = Depends(get_db), _: User = Depends(require_owner)
):
    """Owner only. Change the title, the text or who sees it (branch_id; null = both branches)."""
    item = db.get(Announcement, announcement_id)
    if item is None:
        raise NotFound("Announcement not found.")
    changes = data.model_dump(exclude_unset=True)
    if changes.get("branch_id") is not None and db.get(Branch, changes["branch_id"]) is None:
        raise NotFound("Branch not found.")
    for field in ("title", "body"):
        if changes.get(field) is not None:
            setattr(item, field, changes[field])
    if "branch_id" in changes:
        item.branch_id = changes["branch_id"]
    db.flush()
    update_key = f"announcement:{item.id}:updated:{datetime.now(timezone.utc).timestamp()}"
    _notify_audience(db, item, update_key)
    db.commit()
    db.refresh(item)
    return announcement_out(item)


@router.delete("/{announcement_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_announcement(announcement_id: int, db: Session = Depends(get_db), _: User = Depends(require_owner)):
    item = db.get(Announcement, announcement_id)
    if item is None:
        raise NotFound("Announcement not found.")
    db.delete(item)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
