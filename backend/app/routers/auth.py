"""
auth.py - registration, sign in, sign out, password change and the current user.

Two roles: "owner" (admin) and "resident". Anyone can register, but always as
a resident; owner accounts are only created by the seed script.
Passwords are stored only as bcrypt hashes (see ../security.py).
"""
import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..config import settings
from ..database import get_db
from ..models import OutboundDelivery, PasswordResetToken, User, UserSession
from ..schemas import ChangePasswordIn, LoginIn, NotificationPreferencesIn, PasswordResetIn, PasswordResetRequestIn, RegisterIn, ResidentProfileUpdate
from ..security import (
    current_user,
    end_other_sessions,
    end_session,
    hash_password,
    login_throttle,
    optional_user,
    start_session,
    verify_password,
)
from ..serializers import stay_out, user_out
from ..services.availability import current_stay, upcoming_stay

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/register", status_code=status.HTTP_201_CREATED)
def register(data: RegisterIn, response: Response, db: Session = Depends(get_db)):
    """Create a resident account and sign in. 409 if the email is already used."""
    password_hash = hash_password(data.password)  # before touching the database, so the write lock is held briefly
    email = data.email.lower()
    if db.scalar(select(User).where(func.lower(User.email) == email)):
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists.")
    user = User(name=data.name, email=email, phone=data.phone, password_hash=password_hash, role="resident")
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists.") from None
    start_session(db, user, response)
    return user_out(user)


@router.post(
    "/login",
    responses={401: {"description": "Wrong email or password"}, 429: {"description": "Too many wrong passwords"}},
)
def login(data: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    """Sign in. Sets the HttpOnly session cookie."""
    email = data.email.lower()
    key = (request.client.host if request.client else "unknown", email)
    wait = login_throttle.retry_after(db, key)
    if wait:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            f"Too many wrong passwords. Try again in {(wait + 59) // 60} minute(s).",
            headers={"Retry-After": str(wait)},
        )
    user = db.scalar(select(User).where(func.lower(User.email) == email))
    db.commit()  # end the read before the slow password check, so other writes are not kept waiting
    # An unknown email is checked against a dummy hash, so it takes as long as a wrong password.
    if not verify_password(data.password, user.password_hash if user else None) or user is None or not user.is_active:
        login_throttle.failed(db, key)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Wrong email or password.")
    login_throttle.succeeded(db, key)
    start_session(db, user, response)
    return user_out(user)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    """Sign out: the session is deleted on the server and the cookie is cleared."""
    end_session(db, request, response)
    response.status_code = status.HTTP_204_NO_CONTENT
    return response




@router.post("/password-reset/request", status_code=status.HTTP_202_ACCEPTED)
def request_password_reset(data: PasswordResetRequestIn, db: Session = Depends(get_db)):
    """Send a one-time password reset link without revealing whether the email is registered."""
    user = db.scalar(select(User).where(func.lower(User.email) == data.email.lower(), User.is_active.is_(True)))
    if user is not None:
        token = secrets.token_urlsafe(32)
        db.execute(delete(PasswordResetToken).where(PasswordResetToken.user_id == user.id))
        db.add(PasswordResetToken(user_id=user.id, token_hash=hashlib.sha256(token.encode()).hexdigest(),
                                  expires_at=datetime.now(timezone.utc) + timedelta(minutes=30)))
        url = f"{settings.public_base_url}/reset-password.html?token={quote(token)}"
        if settings.smtp_host and settings.smtp_from:
            db.add(OutboundDelivery(channel="email", recipient=user.email, subject="Reset your SGL account password",
                                    body=f"Use this link within 30 minutes to set a new password: {url}\n\nIf you did not request this, ignore this message."))
        db.commit()
    return {"message": "If the account exists and email delivery is configured, a reset link will arrive shortly."}


@router.post("/password-reset", status_code=status.HTTP_204_NO_CONTENT)
def reset_password(data: PasswordResetIn, db: Session = Depends(get_db)):
    digest = hashlib.sha256(data.token.encode()).hexdigest()
    record = db.scalar(select(PasswordResetToken).where(PasswordResetToken.token_hash == digest,
                                                         PasswordResetToken.used_at.is_(None)))
    if record is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "This reset link is invalid or has already been used.")
    expires = record.expires_at if record.expires_at.tzinfo else record.expires_at.replace(tzinfo=timezone.utc)
    if expires <= datetime.now(timezone.utc):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "This reset link has expired. Request a new one.")
    user = db.get(User, record.user_id)
    if user is None or not user.is_active:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "This reset link is invalid or has already been used.")
    user.password_hash = hash_password(data.new_password)
    record.used_at = datetime.now(timezone.utc)
    db.execute(delete(UserSession).where(UserSession.user_id == user.id))
    db.commit()


@router.get("/notification-preferences")
def get_notification_preferences(user: User = Depends(current_user)):
    return {"email_notifications": user.email_notifications, "sms_notifications": user.sms_notifications,
            "email_delivery_configured": bool(settings.smtp_host and settings.smtp_from),
            "sms_delivery_configured": bool(settings.twilio_account_sid and settings.twilio_auth_token and settings.twilio_from_number)}


@router.put("/notification-preferences")
def update_notification_preferences(data: NotificationPreferencesIn, db: Session = Depends(get_db), user: User = Depends(current_user)):
    user.email_notifications = data.email_notifications
    user.sms_notifications = data.sms_notifications
    db.commit()
    return get_notification_preferences(user)


@router.post("/change-password", status_code=status.HTTP_204_NO_CONTENT)
def change_password(
    data: ChangePasswordIn, request: Request, db: Session = Depends(get_db), user: User = Depends(current_user)
):
    """Change your own password. Other signed-in browsers are signed out; this one stays signed in."""
    db.commit()  # end the sign-in check's transaction before the slow bcrypt work
    if not verify_password(data.current_password, user.password_hash):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "The current password is not correct.")
    user.password_hash = hash_password(data.new_password)
    end_other_sessions(db, user, request)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _user_with_stay(db: Session, user: User) -> dict:
    result = user_out(user)
    if user.role == "resident":
        stay = current_stay(db, user.id)
        next_stay = upcoming_stay(db, user.id)
        result["current_stay"] = stay_out(stay) if stay else None
        result["upcoming_stay"] = stay_out(next_stay) if next_stay else None
    return result


@router.get("/me")
def me(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The signed-in user (401 if signed out). Residents also get their current stay (or null)."""
    return _user_with_stay(db, user)


@router.get("/session")
def session(user: User | None = Depends(optional_user), db: Session = Depends(get_db)):
    """Like /me, but answers 200 with {"user": null} when signed out. Used by the website on every page."""
    return {"user": _user_with_stay(db, user) if user else None}


@router.get("/resident-profile")
def resident_profile(user: User = Depends(current_user)):
    """Return profile and emergency contact fields for the signed-in resident."""
    if user.role != "resident":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Resident accounts only.")
    return user_out(user)


@router.put("/resident-profile")
def update_resident_profile(data: ResidentProfileUpdate, db: Session = Depends(get_db), user: User = Depends(current_user)):
    """Residents can update their phone and emergency contact; account email stays read-only."""
    if user.role != "resident":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Resident accounts only.")
    user.phone = data.phone
    user.emergency_contact_name = data.emergency_contact_name
    user.emergency_contact_phone = data.emergency_contact_phone
    db.commit()
    db.refresh(user)
    return user_out(user)
