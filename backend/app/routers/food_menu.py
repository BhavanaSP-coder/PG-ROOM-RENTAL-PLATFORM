"""Branch-specific weekly food menus."""
from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..errors import Conflict, NotFound
from ..models import Branch, BranchFoodMenuDay, User
from ..schemas import BranchMenuDayUpdate
from ..security import require_owner

router = APIRouter(prefix="/api/food-menu", tags=["food menu"])


def menu_out(item: BranchFoodMenuDay) -> dict:
    return {
        "branch_id": item.branch_id,
        "branch_name": item.branch.name,
        "day_index": item.day_index,
        "day_name": item.day_name,
        "breakfast": item.breakfast,
        "lunch": item.lunch,
        "dinner": item.dinner,
        "has_non_veg": item.has_non_veg,
    }


@router.get("")
def list_food_menu(branch_id: int | None = None, db: Session = Depends(get_db)):
    """Return all menus, or a single branch's seven days. Public."""
    query = select(BranchFoodMenuDay).order_by(BranchFoodMenuDay.branch_id, BranchFoodMenuDay.day_index)
    if branch_id is not None:
        query = query.where(BranchFoodMenuDay.branch_id == branch_id)
    return [menu_out(item) for item in db.scalars(query)]


@router.patch("/{branch_id}/{day_index}")
def update_menu_day(
    branch_id: int,
    day_index: int,
    data: BranchMenuDayUpdate,
    db: Session = Depends(get_db),
    _: User = Depends(require_owner),
):
    item = db.scalar(select(BranchFoodMenuDay).where(
        BranchFoodMenuDay.branch_id == branch_id, BranchFoodMenuDay.day_index == day_index
    ))
    if item is None or db.get(Branch, branch_id) is None:
        raise NotFound("Menu day not found.")
    if data.has_non_veg and day_index not in (2, 6):
        raise Conflict("Non-veg can only be scheduled on Wednesday or Sunday.")
    for key, value in data.model_dump().items():
        setattr(item, key, value)
    db.commit()
    db.refresh(item)
    return menu_out(item)
