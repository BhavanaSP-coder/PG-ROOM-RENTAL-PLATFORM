"""Maintenance, resident requests, visitors, feedback, expenses, notifications and reports."""
from datetime import date, datetime, timedelta, timezone


from fastapi import APIRouter, Depends, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..errors import Conflict, NotFound
from ..models import (
    Branch, Expense, MealFeedback, MealServiceLog, MaintenanceRequest, RentCharge, ResidentFoodProfile,
    ResidentNotification, ResidentRequest, Stay, SupportRequest, User, VisitorLog,
)
from ..schemas import (
    ExpenseIn, MaintenanceIn, MaintenanceUpdate, MealFeedbackIn, MealServiceLogIn,
    NotificationBroadcastIn, ResidentFoodProfileIn, ResidentRequestIn, ResidentRequestUpdate, VisitorIn,
)
from ..security import current_user, require_owner, require_resident
from ..services.availability import branch_counts, current_stay, bed_statuses
from ..services.photo_storage import legacy_photo, read_photo, save_data_url
from .branches import load_branches

router = APIRouter(prefix="/api", tags=["resident operations"])


def _ticket(item, kind: str) -> dict:
    result = {
        "id": item.id, "user_id": item.user_id, "resident": item.user.name,
        "branch_id": item.branch_id, "branch": item.branch.name,
        "created_at": item.created_at, "updated_at": item.updated_at,
    }
    if kind == "maintenance":
        result.update(topic=item.topic, description=item.description, priority=item.priority, status=item.status,
                      assigned_to=item.assigned_to, has_photo=bool(item.photo_path or item.photo_data))
    else:
        result.update(category=item.category, message=item.message, start_date=item.start_date,
                      end_date=item.end_date, status=item.status)
    return result


def _visitor(item: VisitorLog) -> dict:
    return {
        "id": item.id, "user_id": item.user_id, "resident": item.user.name,
        "branch_id": item.branch_id, "branch": item.branch.name,
        "visitor_name": item.visitor_name, "visitor_phone": item.visitor_phone,
        "purpose": item.purpose, "expected_at": item.expected_at,
        "checked_in_at": item.checked_in_at, "checked_out_at": item.checked_out_at,
        "created_at": item.created_at,
        "status": "checked_out" if item.checked_out_at else "checked_in" if item.checked_in_at else "expected",
    }


def _feedback(item: MealFeedback) -> dict:
    return {"id": item.id, "resident": item.user.name, "branch_id": item.branch_id,
            "branch": item.branch.name, "meal_date": item.meal_date, "meal_type": item.meal_type,
            "rating": item.rating, "comment": item.comment, "created_at": item.created_at}


def _stay_branch(db: Session, user: User) -> int:
    stay = current_stay(db, user.id)
    if not stay:
        raise Conflict("An active room assignment is needed for this request.")
    return stay.bed.room.branch_id


def _notify(db: Session, user_id: int, key: str, title: str, body: str) -> bool:
    if db.scalar(select(ResidentNotification.id).where(
        ResidentNotification.user_id == user_id, ResidentNotification.dedupe_key == key
    )):
        return False
    db.add(ResidentNotification(user_id=user_id, dedupe_key=key, title=title, body=body))
    return True


def _notify_owners(db: Session, key: str, title: str, body: str) -> None:
    for owner_id in db.scalars(select(User.id).where(User.role == "owner")):
        _notify(db, owner_id, key, title, body)


@router.get("/maintenance")
def list_maintenance(db: Session = Depends(get_db), user: User = Depends(current_user)):
    query = select(MaintenanceRequest).order_by(MaintenanceRequest.created_at.desc())
    if user.role != "owner":
        query = query.where(MaintenanceRequest.user_id == user.id)
    return [_ticket(item, "maintenance") for item in db.scalars(query)]


@router.post("/maintenance", status_code=status.HTTP_201_CREATED)
def create_maintenance(data: MaintenanceIn, db: Session = Depends(get_db), user: User = Depends(require_resident)):
    values = data.model_dump()
    photo_path, media_type = save_data_url(values.pop("photo_data"))
    item = MaintenanceRequest(user_id=user.id, branch_id=_stay_branch(db, user),
                              photo_path=photo_path, photo_media_type=media_type, **values)
    db.add(item)
    db.flush()
    _notify(db, user.id, f"maintenance:{item.id}:received", "Repair request received",
            f"Your repair request ‘{item.topic}’ was sent to the owner.")
    _notify_owners(db, f"maintenance:{item.id}:new", "New repair request",
                   f"{user.name} reported ‘{item.topic}’ ({item.priority} priority).")
    db.commit()
    db.refresh(item)
    return _ticket(item, "maintenance")


@router.patch("/maintenance/{item_id}")
def update_maintenance(item_id: int, data: MaintenanceUpdate, db: Session = Depends(get_db), _: User = Depends(require_owner)):
    item = db.get(MaintenanceRequest, item_id)
    if item is None:
        raise NotFound("Maintenance request not found.")
    changes = []
    if data.status is not None and item.status != data.status:
        item.status = data.status
        changes.append(f"Status is now {data.status.replace('_', ' ')}.")
    if data.assigned_to is not None and item.assigned_to != data.assigned_to:
        item.assigned_to = data.assigned_to
        changes.append(f"Assigned to {data.assigned_to}." if data.assigned_to else "Assignment cleared.")
    item.updated_at = datetime.now(timezone.utc)
    if changes:
        _notify(db, item.user_id, f"maintenance:{item.id}:update:{item.updated_at.timestamp()}",
                "Repair request updated", f"Your repair request ‘{item.topic}’ changed: {' '.join(changes)}")
    db.commit()
    db.refresh(item)
    return _ticket(item, "maintenance")


@router.get("/maintenance/{item_id}/photo")
def maintenance_photo(item_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    item = db.get(MaintenanceRequest, item_id)
    if item is None or (user.role != "owner" and item.user_id != user.id):
        raise NotFound("Maintenance request not found.")
    if not item.photo_path and not item.photo_data:
        raise NotFound("This request has no attached photo.")
    try:
        content, media_type = (read_photo(item.photo_path), item.photo_media_type) if item.photo_path else legacy_photo(item.photo_data)
    except (FileNotFoundError, ValueError):
        raise NotFound("This request's photo is unavailable.") from None
    return Response(content=content, media_type=media_type, headers={"X-Content-Type-Options": "nosniff"})


@router.get("/resident-requests")
def list_resident_requests(db: Session = Depends(get_db), user: User = Depends(current_user)):
    query = select(ResidentRequest).order_by(ResidentRequest.created_at.desc())
    if user.role != "owner":
        query = query.where(ResidentRequest.user_id == user.id)
    return [_ticket(item, "resident") for item in db.scalars(query)]


@router.post("/resident-requests", status_code=status.HTTP_201_CREATED)
def create_resident_request(data: ResidentRequestIn, db: Session = Depends(get_db), user: User = Depends(require_resident)):
    item = ResidentRequest(user_id=user.id, branch_id=_stay_branch(db, user), **data.model_dump())
    db.add(item)
    db.flush()
    _notify(db, user.id, f"resident-request:{item.id}:received", "Resident request received",
            f"Your {item.category.replace('_', ' ')} request was sent to the owner.")
    _notify_owners(db, f"resident-request:{item.id}:new", "New resident request",
                   f"{user.name} sent a {item.category.replace('_', ' ')} request.")
    db.commit()
    db.refresh(item)
    return _ticket(item, "resident")


@router.patch("/resident-requests/{item_id}")
def update_resident_request(item_id: int, data: ResidentRequestUpdate, db: Session = Depends(get_db), _: User = Depends(require_owner)):
    item = db.get(ResidentRequest, item_id)
    if item is None:
        raise NotFound("Resident request not found.")
    changed = item.status != data.status
    item.status = data.status
    item.updated_at = datetime.now(timezone.utc)
    if changed:
        _notify(db, item.user_id, f"resident-request:{item.id}:status:{data.status}",
                "Resident request updated", f"Your {item.category.replace('_', ' ')} request is now {data.status}.")
    db.commit()
    db.refresh(item)
    return _ticket(item, "resident")


@router.get("/visitors")
def list_visitors(db: Session = Depends(get_db), user: User = Depends(current_user)):
    query = select(VisitorLog).order_by(VisitorLog.expected_at.desc())
    if user.role != "owner":
        query = query.where(VisitorLog.user_id == user.id)
    return [_visitor(item) for item in db.scalars(query)]


@router.post("/visitors", status_code=status.HTTP_201_CREATED)
def create_visitor(data: VisitorIn, db: Session = Depends(get_db), user: User = Depends(require_resident)):
    item = VisitorLog(user_id=user.id, branch_id=_stay_branch(db, user), **data.model_dump())
    db.add(item)
    db.commit()
    db.refresh(item)
    return _visitor(item)


@router.post("/visitors/{item_id}/check-in")
def visitor_check_in(item_id: int, db: Session = Depends(get_db), _: User = Depends(require_owner)):
    item = db.get(VisitorLog, item_id)
    if item is None:
        raise NotFound("Visitor record not found.")
    if item.checked_in_at is None:
        item.checked_in_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(item)
    return _visitor(item)


@router.post("/visitors/{item_id}/check-out")
def visitor_check_out(item_id: int, db: Session = Depends(get_db), _: User = Depends(require_owner)):
    item = db.get(VisitorLog, item_id)
    if item is None:
        raise NotFound("Visitor record not found.")
    if item.checked_in_at is None:
        raise Conflict("Check in the visitor before checking them out.")
    item.checked_out_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(item)
    return _visitor(item)


@router.get("/meal-feedback")
def list_meal_feedback(db: Session = Depends(get_db), user: User = Depends(current_user)):
    query = select(MealFeedback).order_by(MealFeedback.meal_date.desc(), MealFeedback.created_at.desc())
    if user.role != "owner":
        query = query.where(MealFeedback.user_id == user.id)
    return [_feedback(item) for item in db.scalars(query)]


@router.post("/meal-feedback", status_code=status.HTTP_201_CREATED)
def create_meal_feedback(data: MealFeedbackIn, db: Session = Depends(get_db), user: User = Depends(require_resident)):
    item = MealFeedback(user_id=user.id, branch_id=_stay_branch(db, user), **data.model_dump())
    db.add(item)
    db.commit()
    db.refresh(item)
    return _feedback(item)


@router.get("/resident/food-profile")
def get_food_profile(db: Session = Depends(get_db), user: User = Depends(require_resident)):
    item = db.scalar(select(ResidentFoodProfile).where(ResidentFoodProfile.user_id == user.id))
    if item is None:
        return {"dietary_preference": "vegetarian", "allergies": "", "meal_opt_in": True}
    return {"dietary_preference": item.dietary_preference, "allergies": item.allergies,
            "meal_opt_in": item.meal_opt_in, "updated_at": item.updated_at}


@router.put("/resident/food-profile")
def update_food_profile(data: ResidentFoodProfileIn, db: Session = Depends(get_db), user: User = Depends(require_resident)):
    branch_id = _stay_branch(db, user)
    item = db.scalar(select(ResidentFoodProfile).where(ResidentFoodProfile.user_id == user.id))
    if item is None:
        item = ResidentFoodProfile(user_id=user.id, branch_id=branch_id, **data.model_dump())
        db.add(item)
    else:
        item.branch_id = branch_id
        for key, value in data.model_dump().items():
            setattr(item, key, value)
        item.updated_at = datetime.now(timezone.utc)
    db.commit()
    return {"dietary_preference": item.dietary_preference, "allergies": item.allergies,
            "meal_opt_in": item.meal_opt_in, "updated_at": item.updated_at}


@router.get("/food-profiles")
def list_food_profiles(branch_id: int | None = None, db: Session = Depends(get_db), _: User = Depends(require_owner)):
    query = select(ResidentFoodProfile).order_by(ResidentFoodProfile.branch_id, ResidentFoodProfile.user_id)
    if branch_id is not None:
        query = query.where(ResidentFoodProfile.branch_id == branch_id)
    return [{"resident": x.user.name, "branch": x.branch.name,
             "dietary_preference": x.dietary_preference, "allergies": x.allergies,
             "meal_opt_in": x.meal_opt_in, "updated_at": x.updated_at} for x in db.scalars(query)]


@router.get("/meal-service")
def list_meal_service(branch_id: int | None = None, db: Session = Depends(get_db), _: User = Depends(require_owner)):
    query = select(MealServiceLog).order_by(MealServiceLog.meal_date.desc(), MealServiceLog.id.desc())
    if branch_id is not None:
        query = query.where(MealServiceLog.branch_id == branch_id)
    return [{"id": x.id, "branch_id": x.branch_id, "branch": x.branch.name,
             "meal_date": x.meal_date, "meal_type": x.meal_type,
             "servings_prepared": x.servings_prepared, "servings_leftover": x.servings_leftover,
             "notes": x.notes} for x in db.scalars(query)]


@router.post("/meal-service", status_code=status.HTTP_201_CREATED)
def create_meal_service(data: MealServiceLogIn, db: Session = Depends(get_db), owner: User = Depends(require_owner)):
    if db.get(Branch, data.branch_id) is None:
        raise NotFound("Branch not found.")
    item = MealServiceLog(recorded_by=owner.id, **data.model_dump())
    db.add(item)
    db.commit()
    db.refresh(item)
    return {"id": item.id, "branch_id": item.branch_id, "meal_date": item.meal_date,
            "meal_type": item.meal_type, "servings_prepared": item.servings_prepared,
            "servings_leftover": item.servings_leftover, "notes": item.notes}


@router.get("/expenses")
def list_expenses(branch_id: int | None = None, db: Session = Depends(get_db), _: User = Depends(require_owner)):
    query = select(Expense).order_by(Expense.spent_on.desc(), Expense.id.desc())
    if branch_id is not None:
        query = query.where(Expense.branch_id == branch_id)
    return [{"id": x.id, "branch_id": x.branch_id, "branch": x.branch.name if x.branch else "Both branches",
             "category": x.category, "description": x.description, "amount": x.amount,
             "spent_on": x.spent_on, "created_at": x.created_at} for x in db.scalars(query)]


@router.post("/expenses", status_code=status.HTTP_201_CREATED)
def create_expense(data: ExpenseIn, db: Session = Depends(get_db), owner: User = Depends(require_owner)):
    if data.branch_id is not None and db.get(__import__("app.models", fromlist=["Branch"]).Branch, data.branch_id) is None:
        raise NotFound("Branch not found.")
    item = Expense(created_by=owner.id, **data.model_dump())
    db.add(item)
    db.commit()
    db.refresh(item)
    return {"id": item.id, "branch_id": item.branch_id, "category": item.category,
            "description": item.description, "amount": item.amount, "spent_on": item.spent_on}


@router.delete("/expenses/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_expense(item_id: int, db: Session = Depends(get_db), _: User = Depends(require_owner)):
    item = db.get(Expense, item_id)
    if item is None:
        raise NotFound("Expense not found.")
    db.delete(item)
    db.commit()


@router.get("/notifications")
def list_notifications(db: Session = Depends(get_db), user: User = Depends(current_user)):
    if user.role == "resident":
        due_by = date.today() + timedelta(days=3)
        charges = db.scalars(select(RentCharge).where(
            RentCharge.user_id == user.id, RentCharge.paid_at.is_(None), RentCharge.due_date <= due_by
        )).all()
        for charge in charges:
            _notify(db, user.id, f"rent-charge:{charge.id}", f"Rent reminder · {charge.period}",
                    f"Rent of ₹{charge.amount:,} is due on {charge.due_date.isoformat()}.")
        db.commit()
    return [{"id": x.id, "title": x.title, "body": x.body, "read_at": x.read_at, "created_at": x.created_at}
            for x in db.scalars(select(ResidentNotification).where(ResidentNotification.user_id == user.id)
                                .order_by(ResidentNotification.created_at.desc()))]


@router.patch("/notifications/{item_id}/read")
def mark_notification_read(item_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    item = db.get(ResidentNotification, item_id)
    if item is None or item.user_id != user.id:
        raise NotFound("Notification not found.")
    item.read_at = datetime.now(timezone.utc)
    db.commit()
    return {"id": item.id, "read_at": item.read_at}


@router.post("/notifications/rent-reminders")
def create_rent_reminders(db: Session = Depends(get_db), _: User = Depends(require_owner)):
    today = date.today()
    due_by = today + timedelta(days=3)
    charges = db.scalars(select(RentCharge).where(RentCharge.paid_at.is_(None), RentCharge.due_date <= due_by)).all()
    created = 0
    for charge in charges:
        created += int(_notify(db, charge.user_id, f"rent-charge:{charge.id}",
                               f"Rent reminder · {charge.period}",
                               f"Rent of ₹{charge.amount:,} is due on {charge.due_date.isoformat()}."))
    db.commit()
    return {"created": created, "checked": len(charges)}


@router.post("/notifications/broadcast")
def broadcast_notification(data: NotificationBroadcastIn, db: Session = Depends(get_db), owner: User = Depends(require_owner)):
    if data.branch_id is not None and db.get(Branch, data.branch_id) is None:
        raise NotFound("Branch not found.")
    stays = db.scalars(select(Stay).where(
        Stay.start_date <= date.today(), (Stay.end_date.is_(None)) | (Stay.end_date > date.today())
    )).all()
    targets = {}
    for stay in stays:
        branch_id = stay.bed.room.branch_id
        if data.branch_id is None or data.branch_id == branch_id:
            targets[stay.user_id] = branch_id
    count = 0
    key = f"owner-broadcast:{owner.id}:{datetime.now(timezone.utc).timestamp()}"
    for user_id in targets:
        count += int(_notify(db, user_id, key, data.title, data.body))
    db.commit()
    return {"sent": count}


@router.get("/reports/overview")
def reports_overview(db: Session = Depends(get_db), _: User = Depends(require_owner)):
    branches = load_branches(db)
    statuses = bed_statuses(db)
    charges = db.scalars(select(RentCharge)).all()
    expenses = db.scalars(select(Expense)).all()
    due = sum(x.amount for x in charges if x.paid_at is None)
    collected = sum(x.amount for x in charges if x.paid_at is not None)
    maintenance_rows = db.scalars(select(MaintenanceRequest).where(MaintenanceRequest.status != "resolved")).all()
    complaint_rows = db.scalars(select(SupportRequest).where(SupportRequest.status != "resolved")).all()
    request_rows = db.scalars(select(ResidentRequest).where(ResidentRequest.status == "requested")).all()
    month_keys = []
    base = date.today().year * 12 + date.today().month - 1
    for offset in range(5, -1, -1):
        value = base - offset
        month_keys.append(f"{value // 12:04d}-{value % 12 + 1:02d}")
    monthly = {key: {"period": key, "rent_collected": 0, "rent_due": 0, "expenses": 0} for key in month_keys}
    for charge in charges:
        if charge.period in monthly:
            monthly[charge.period]["rent_collected" if charge.paid_at else "rent_due"] += charge.amount
    for expense in expenses:
        key = expense.spent_on.strftime("%Y-%m")
        if key in monthly:
            monthly[key]["expenses"] += expense.amount
    branch_metrics = []
    for branch in branches:
        branch_charges = [item for item in charges if item.stay.bed.room.branch_id == branch.id]
        branch_expenses = [item for item in expenses if item.branch_id == branch.id]
        branch_maintenance = [item for item in maintenance_rows if item.branch_id == branch.id]
        branch_complaints = [item for item in complaint_rows if item.branch_id == branch.id]
        branch_requests = [item for item in request_rows if item.branch_id == branch.id]
        branch_metrics.append({
            "id": branch.id, "number": branch.number, "name": branch.name,
            **branch_counts(branch, statuses),
            "rent_due": sum(item.amount for item in branch_charges if item.paid_at is None),
            "rent_collected": sum(item.amount for item in branch_charges if item.paid_at is not None),
            "expenses": sum(item.amount for item in branch_expenses),
            "open_maintenance": len(branch_maintenance),
            "open_complaints": len(branch_complaints),
            "resident_requests": len(branch_requests),
        })
    return {
        "branches": branch_metrics,
        "rent_due": due, "rent_collected": collected,
        "expenses": sum(x.amount for x in expenses),
        "open_maintenance": len(maintenance_rows), "open_complaints": len(complaint_rows),
        "resident_requests": len(request_rows), "monthly": list(monthly.values()),
    }
