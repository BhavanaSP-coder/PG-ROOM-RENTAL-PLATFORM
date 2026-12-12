"""
branches.py - the two SGL branches.

Anyone can read both branches with their rooms, prices, amenities, facilities,
house rules and live bed counts (used by the landing and comparison pages).
Only the owner can edit a branch. SGL always has exactly two branches: they
can be edited, but not added or deleted, so there is no POST or DELETE here.
"""
from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..database import get_db
from ..errors import NotFound
from ..models import Branch, BranchAmenity, Room, User
from ..schemas import BranchUpdate
from ..security import require_owner
from ..serializers import branch_out
from ..services.availability import bed_statuses

router = APIRouter(prefix="/api/branches", tags=["branches"])


def load_branches(db: Session) -> list[Branch]:
    return list(
        db.scalars(
            select(Branch)
            .order_by(Branch.number)
            .options(
                selectinload(Branch.amenities),
                selectinload(Branch.room_types),
                selectinload(Branch.rooms).selectinload(Room.beds),
                selectinload(Branch.rooms).selectinload(Room.room_type),
            )
        )
    )


@router.get("")
def list_branches(db: Session = Depends(get_db)):
    """Both branches, with rooms and today's status of every bed. Public."""
    statuses = bed_statuses(db)
    return [branch_out(b, statuses) for b in load_branches(db)]


@router.get("/compare")
def compare_branches(db: Session = Depends(get_db)):
    """Side-by-side figures for the two branches. Public."""
    statuses = bed_statuses(db)
    result = []
    for branch in load_branches(db):
        data = branch_out(branch, statuses)
        types = []
        for rt in data["room_types"]:
            free = sum(
                1
                for room in data["rooms"]
                if room["room_type_id"] == rt["id"]
                for bed in room["beds"]
                if bed["status"] == "vacant"
            )
            types.append({**rt, "free_beds": free})
        rents = [rt["monthly_rent"] for rt in data["room_types"]] or [0]
        deposits = [rt["deposit"] for rt in data["room_types"]] or [0]
        result.append(
            {
                "id": data["id"],
                "number": data["number"],
                "name": data["name"],
                "address": data["address"],
                "meals": data["meals"],
                "rent_from": min(rents),
                "rent_to": max(rents),
                "deposit_from": min(deposits),
                "deposit_to": max(deposits),
                "has_ac": any(rt["has_ac"] for rt in data["room_types"]),
                "counts": data["counts"],
                "room_types": types,
                "amenities": data["amenities"],
                "facilities": data["facilities"],
                "house_rules": data["house_rules"],
            }
        )
    return result


@router.get("/{branch_id}")
def get_branch(branch_id: int, db: Session = Depends(get_db)):
    branch = next((b for b in load_branches(db) if b.id == branch_id), None)
    if branch is None:
        raise NotFound("Branch not found.")
    return branch_out(branch, bed_statuses(db))


@router.patch("/{branch_id}")
def update_branch(branch_id: int, data: BranchUpdate, db: Session = Depends(get_db), _: User = Depends(require_owner)):
    """Owner only. Lists (facilities, house_rules, amenities) are replaced as a whole."""
    branch = db.get(Branch, branch_id)
    if branch is None:
        raise NotFound("Branch not found.")
    changes = data.model_dump(exclude_unset=True, exclude_none=True)
    amenities = changes.pop("amenities", None)
    for field, value in changes.items():
        setattr(branch, field, value)
    if amenities is not None:
        branch.amenities = [BranchAmenity(name=name) for name in amenities]
    db.commit()
    return get_branch(branch_id, db)
