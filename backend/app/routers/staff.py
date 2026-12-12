"""Owner-managed staff accounts and scoped permissions."""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select, delete
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import User, UserSession
from ..schemas import STAFF_PERMISSIONS, StaffCreateIn, StaffUpdateIn
from ..security import hash_password, require_owner
from ..serializers import user_out

router = APIRouter(prefix="/api/staff", tags=["staff management"])


def _staff_out(user: User) -> dict:
    return {**user_out(user), "is_active": user.is_active, "created_at": user.created_at}


@router.get("")
def list_staff(db: Session = Depends(get_db), _: User = Depends(require_owner)):
    return [_staff_out(user) for user in db.scalars(select(User).where(User.is_staff.is_(True)).order_by(User.name))]


@router.post("", status_code=status.HTTP_201_CREATED)
def create_staff(data: StaffCreateIn, db: Session = Depends(get_db), _: User = Depends(require_owner)):
    email = str(data.email).lower()
    if db.scalar(select(User.id).where(func.lower(User.email) == email)):
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists.")
    user = User(name=data.name, email=email, phone=data.phone, password_hash=hash_password(data.password),
                role="resident", is_staff=True, staff_permissions=list(dict.fromkeys(data.permissions)), is_active=True)
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists.") from None
    db.refresh(user)
    return _staff_out(user)


@router.patch("/{staff_id}")
def update_staff(staff_id: int, data: StaffUpdateIn, db: Session = Depends(get_db), _: User = Depends(require_owner)):
    user = db.get(User, staff_id)
    if user is None or not user.is_staff:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Staff account not found.")
    if data.permissions is not None:
        user.staff_permissions = list(dict.fromkeys(data.permissions))
    if data.is_active is not None:
        user.is_active = data.is_active
        if not user.is_active:
            db.execute(delete(UserSession).where(UserSession.user_id == user.id))
    db.commit()
    db.refresh(user)
    return _staff_out(user)
