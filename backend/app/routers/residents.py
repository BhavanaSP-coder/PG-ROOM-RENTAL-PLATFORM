"""
residents.py - residents, stays and occupancy history.

The owner sees every resident with their current bed and full history, and
records move-outs. Residents can see only their own stays. Old stays are kept
as history and never overwritten.
"""
import base64
import csv
import io
import sqlite3
from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import engine, get_db
from ..errors import NotFound
from ..models import Bed, Booking, MoveInChecklist, RentCharge, ResidentDocument, ResidentNotification, Stay, User
from ..schemas import MoveInChecklistUpdate, MoveOutIn, ResidentDocumentIn
from ..security import current_user, has_permission, require_owner, require_permission, require_resident
from ..serializers import booking_out, charge_out, stay_out, user_out
from ..services import availability
from urllib.parse import quote

router = APIRouter(prefix="/api", tags=["residents"])


def _notify_resident(db: Session, user_id: int, key: str, title: str, body: str) -> None:
    exists = db.scalar(select(ResidentNotification.id).where(
        ResidentNotification.user_id == user_id, ResidentNotification.dedupe_key == key
    ))
    if exists is None:
        db.add(ResidentNotification(user_id=user_id, dedupe_key=key, title=title, body=body))
        db.commit()


@router.get("/my-roommates")
def my_roommates(db: Session = Depends(get_db), user: User = Depends(require_resident)):
    """Show first names and bed labels of current residents sharing this resident's room."""
    stay = availability.current_stay(db, user.id)
    if stay is None:
        return {"room_number": None, "roommates": []}
    room_id = stay.bed.room_id
    rows = db.query(Stay, User, Bed).join(User, User.id == Stay.user_id).join(Bed, Bed.id == Stay.bed_id).where(
        Bed.room_id == room_id, Stay.start_date <= date.today(),
        (Stay.end_date.is_(None)) | (Stay.end_date > date.today()), User.id != user.id
    ).order_by(Bed.label).all()
    return {"room_number": stay.bed.room.number,
            "roommates": [{"name": person.name.split()[0], "bed_label": bed.label} for _stay, person, bed in rows]}


@router.get("/move-in-checklists")
def list_move_in_checklists(db: Session = Depends(get_db), user: User = Depends(current_user)):
    query = db.query(Stay).filter(Stay.end_date.is_(None)).order_by(Stay.start_date.desc())
    if user.role != "owner":
        query = query.filter(Stay.user_id == user.id)
    rows = []
    for stay in query.all():
        item = db.query(MoveInChecklist).filter(MoveInChecklist.stay_id == stay.id).first()
        rows.append({"stay_id": stay.id, "resident": stay.user.name, "start_date": stay.start_date,
                     "room_number": stay.bed.room.number, "bed_label": stay.bed.label,
                     "branch": stay.bed.room.branch.name,
                     "documents_verified": item.documents_verified if item else False,
                     "deposit_received": item.deposit_received if item else False,
                     "keys_handed_over": item.keys_handed_over if item else False,
                     "room_inspected": item.room_inspected if item else False,
                     "notes": item.notes if item else ""})
    return rows


@router.put("/stays/{stay_id}/checklist")
def update_move_in_checklist(stay_id: int, data: MoveInChecklistUpdate,
                             db: Session = Depends(get_db), _: User = Depends(require_owner)):
    stay = db.get(Stay, stay_id)
    if stay is None:
        raise NotFound("Stay not found.")
    item = db.query(MoveInChecklist).filter(MoveInChecklist.stay_id == stay_id).first()
    if item is None:
        item = MoveInChecklist(stay_id=stay_id, **data.model_dump())
        db.add(item)
    else:
        for key, value in data.model_dump().items():
            setattr(item, key, value)
        item.updated_at = datetime.now(timezone.utc)
    db.commit()
    complete = sum(bool(getattr(item, key)) for key in ("documents_verified", "deposit_received", "keys_handed_over", "room_inspected"))
    _notify_resident(db, stay.user_id, f"move-in-checklist:{stay_id}:{datetime.now(timezone.utc).timestamp()}",
                     "Move-in checklist updated", f"Your handover checklist is {complete} of 4 items complete.")
    return {"stay_id": stay_id, **data.model_dump()}


@router.get("/data-export.csv")
def export_residents_csv(db: Session = Depends(get_db), _: User = Depends(require_owner)):
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(["Resident", "Email", "Phone", "Branch", "Room", "Bed", "Move-in", "Move-out"])
    for person in db.query(User).filter(User.role == "resident").order_by(User.name).all():
        stays = db.query(Stay).filter(Stay.user_id == person.id).order_by(Stay.start_date.desc()).all()
        current = next((st for st in stays if st.end_date is None or st.end_date > date.today()), None)
        writer.writerow([person.name, person.email, person.phone,
                         current.bed.room.branch.name if current else "",
                         current.bed.room.number if current else "", current.bed.label if current else "",
                         current.start_date.isoformat() if current else "",
                         current.end_date.isoformat() if current and current.end_date else ""])
    return Response(output.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": "attachment; filename=sgl-residents.csv"})


@router.get("/database-backup")
def download_database_backup(_: User = Depends(require_owner)):
    """Owner-only consistent SQLite snapshot download."""
    if engine.dialect.name != "sqlite":
        from ..errors import AppError
        raise AppError("Direct database snapshots are available for SQLite deployments.")
    source = engine.raw_connection()
    target = sqlite3.connect(":memory:")
    try:
        source.driver_connection.backup(target)
        snapshot = target.serialize()
    finally:
        target.close()
        source.close()
    return Response(snapshot, media_type="application/vnd.sqlite3",
                    headers={"Content-Disposition": "attachment; filename=sgl-database-backup.sqlite3"})


@router.get("/residents")
def list_residents(
    branch_id: int | None = None,
    current_only: bool = False,
    db: Session = Depends(get_db),
    _: User = Depends(require_permission("residents")),
):
    """Owner or authorized staff. Every resident account with their current stay (if any)."""
    result = []
    for user in db.scalars(select(User).where(User.role == "resident").order_by(User.name)):
        stay = availability.current_stay(db, user.id)
        if current_only and stay is None:
            continue
        if branch_id is not None and (stay is None or stay.bed.room.branch_id != branch_id):
            continue
        result.append({**user_out(user), "current_stay": stay_out(stay) if stay else None})
    return result


@router.get("/residents/{user_id}")
def get_resident(user_id: int, db: Session = Depends(get_db), _: User = Depends(require_permission("residents"))):
    """Owner only. A resident with their stay history, bookings and rent."""
    user = db.get(User, user_id)
    if user is None or user.role != "resident":
        raise NotFound("Resident not found.")
    stays = db.scalars(select(Stay).where(Stay.user_id == user.id).order_by(Stay.start_date.desc()))
    bookings = db.scalars(select(Booking).where(Booking.user_id == user.id).order_by(Booking.id.desc()))
    charges = db.scalars(select(RentCharge).where(RentCharge.user_id == user.id).order_by(RentCharge.period.desc()))
    return {
        **user_out(user),
        "stays": [stay_out(s) for s in stays],
        "bookings": [booking_out(b) for b in bookings],
        "rent": [charge_out(c) for c in charges],
    }


def _document_out(item: ResidentDocument) -> dict:
    return {"id": item.id, "category": item.category, "filename": item.filename,
            "media_type": item.media_type, "created_at": item.created_at}


@router.get("/my-documents")
def my_documents(db: Session = Depends(get_db), user: User = Depends(require_resident)):
    items = db.scalars(select(ResidentDocument).where(ResidentDocument.user_id == user.id)
                       .order_by(ResidentDocument.created_at.desc(), ResidentDocument.id.desc()))
    return [_document_out(item) for item in items]


@router.get("/residents/{user_id}/documents")
def resident_documents(user_id: int, db: Session = Depends(get_db), user: User = Depends(require_permission("residents"))):
    resident = db.get(User, user_id)
    if resident is None or resident.role != "resident" or resident.is_staff:
        raise NotFound("Resident not found.")
    items = db.scalars(select(ResidentDocument).where(ResidentDocument.user_id == user_id)
                       .order_by(ResidentDocument.created_at.desc(), ResidentDocument.id.desc()))
    return [_document_out(item) for item in items]


@router.post("/residents/{user_id}/documents", status_code=201)
def add_resident_document(user_id: int, data: ResidentDocumentIn, db: Session = Depends(get_db),
                          uploader: User = Depends(require_permission("residents"))):
    resident = db.get(User, user_id)
    if resident is None or resident.role != "resident" or resident.is_staff:
        raise NotFound("Resident not found.")
    prefix, encoded = data.file_data.split(",", 1)
    actual_type = prefix[5:].split(";", 1)[0]
    if actual_type != data.media_type:
        raise __import__("fastapi").HTTPException(422, "The selected file type does not match its contents.")
    filename = data.filename.replace("\\", "/").split("/")[-1]
    item = ResidentDocument(user_id=resident.id, uploaded_by=uploader.id, category=data.category,
                            filename=filename, media_type=data.media_type, file_data=encoded)
    db.add(item)
    db.commit()
    db.refresh(item)
    return _document_out(item)


@router.get("/documents/{document_id}/download")
def download_resident_document(document_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    item = db.get(ResidentDocument, document_id)
    staff_access = user.is_staff and "residents" in (user.staff_permissions or [])
    if item is None or (user.role != "owner" and not staff_access and item.user_id != user.id):
        raise NotFound("Document not found.")
    filename = quote(item.filename, safe="")
    return Response(content=base64.b64decode(item.file_data), media_type=item.media_type,
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{filename}"})


@router.get("/stays")
def list_stays(
    current_only: bool = False,
    branch_id: int | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(current_user),
):
    """Occupancy history. Owner: everyone's. Resident: only their own."""
    q = select(Stay).order_by(Stay.start_date.desc(), Stay.id.desc())
    if user.role != "owner":
        q = q.where(Stay.user_id == user.id)
    if current_only:
        q = q.where(Stay.end_date.is_(None))
    stays = list(db.scalars(q))
    if branch_id is not None:
        stays = [s for s in stays if s.bed.room.branch_id == branch_id]
    return [stay_out(s) for s in stays]


@router.post("/stays/{stay_id}/move-out")
def record_move_out(
    stay_id: int, data: MoveOutIn | None = None, db: Session = Depends(get_db), _: User = Depends(require_owner)
):
    """Owner records a move-out. The bed becomes free from that date."""
    data = data or MoveOutIn()
    stay = availability.move_out(db, stay_id, data.date)
    _notify_resident(db, stay.user_id, f"stay:{stay.id}:move-out:{stay.end_date.isoformat()}",
                     "Move-out recorded", f"Your stay was closed on {stay.end_date.isoformat()}.")
    return stay_out(stay)
