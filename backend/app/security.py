"""
security.py - password hashing, sign-in sessions and role checks.

- Passwords are hashed with bcrypt. Plain-text passwords are never stored or logged.
- Signing in creates a random session token. The browser keeps it in an
  HttpOnly cookie (JavaScript cannot read it). The database keeps only an
  HMAC-SHA256 of it, keyed with SECRET_KEY, so a copied database cannot be
  used to sign in. Signing out deletes the session row.
- Repeated wrong passwords from one address for one email are slowed down:
  after LOGIN_MAX_FAILURES failures in LOGIN_WINDOW, sign-in answers 429 until
  the window has passed (see LoginThrottle).
- Every protected endpoint uses current_user / require_owner / require_resident,
  so roles are checked on the server, not just hidden in the browser.
"""
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

import bcrypt
from fastapi import Depends, HTTPException, Request, Response, Security, status
from fastapi.security import APIKeyCookie
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .config import settings
from .database import get_db
from .models import LoginFailure, User, UserSession

COOKIE_NAME = "sgl_session"
DISABLED_PASSWORD = "!"  # stored instead of a hash for accounts that can never sign in

# bcrypt only uses the first 72 bytes of a password; longer ones are rejected by validation.
MAX_PASSWORD_BYTES = 72

# Compared against when the email is unknown, so a wrong email takes as long as a wrong password.
_DUMMY_HASH = bcrypt.hashpw(b"not-a-real-password", bcrypt.gensalt(rounds=settings.bcrypt_rounds))

# Shown as the sign-in method in the API docs (/docs). The browser sends the cookie by itself.
session_cookie = APIKeyCookie(
    name=COOKIE_NAME,
    auto_error=False,
    scheme_name="Session cookie",
    description="Set by POST /api/auth/login and sent by the browser automatically. Nothing needs to be pasted here.",
)


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt(rounds=settings.bcrypt_rounds)).decode("ascii")


def verify_password(password: str, password_hash: str | None) -> bool:
    secret = password.encode("utf-8")
    if len(secret) > MAX_PASSWORD_BYTES or not password_hash or password_hash == DISABLED_PASSWORD:
        # Still spend the time of one check, so the answer does not reveal which case it was.
        bcrypt.checkpw(secret[:MAX_PASSWORD_BYTES], _DUMMY_HASH)
        return False
    try:
        return bcrypt.checkpw(secret, password_hash.encode("ascii"))
    except ValueError:
        return False


def _token_hash(token: str) -> str:
    return hmac.new(settings.secret_key.encode("utf-8"), token.encode("utf-8"), hashlib.sha256).hexdigest()


def _aware(moment: datetime) -> datetime:
    # SQLite gives back naive datetimes; they were stored in UTC.
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


# ---------------------------------------------------------------- sign-in attempts
LOGIN_MAX_FAILURES = 5
LOGIN_WINDOW = 15 * 60  # seconds


class LoginThrottle:
    """Counts failed sign-ins in the shared database, across restarts and web workers."""

    def __init__(self, max_failures: int = LOGIN_MAX_FAILURES, window: float = LOGIN_WINDOW):
        self.max_failures = max_failures
        self.window = window

    @staticmethod
    def _bucket(key: tuple[str, str]) -> str:
        return hmac.new(settings.secret_key.encode("utf-8"), (key[0] + "\0" + key[1]).encode("utf-8"), hashlib.sha256).hexdigest()

    def retry_after(self, db: Session, key: tuple[str, str]) -> int:
        """Seconds to wait before trying again, or 0 if signing in is allowed now."""
        now = datetime.now(timezone.utc)
        cutoff = now - timedelta(seconds=self.window)
        db.execute(delete(LoginFailure).where(LoginFailure.created_at <= cutoff))
        times = db.scalars(select(LoginFailure.created_at).where(
            LoginFailure.bucket_hash == self._bucket(key), LoginFailure.created_at > cutoff
        ).order_by(LoginFailure.created_at)).all()
        if len(times) < self.max_failures:
            return 0
        first = times[0]
        if first.tzinfo is None:
            first = first.replace(tzinfo=timezone.utc)
        return max(1, int((first + timedelta(seconds=self.window) - now).total_seconds()) + 1)

    def failed(self, db: Session, key: tuple[str, str]) -> None:
        db.add(LoginFailure(bucket_hash=self._bucket(key)))
        db.commit()

    def succeeded(self, db: Session, key: tuple[str, str]) -> None:
        db.execute(delete(LoginFailure).where(LoginFailure.bucket_hash == self._bucket(key)))
        db.commit()

    def reset(self) -> None:
        # Database-backed failures age out automatically; retained for test fixture compatibility.
        return None


login_throttle = LoginThrottle()


# ---------------------------------------------------------------- sessions
def start_session(db: Session, user: User, response: Response) -> None:
    token = secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc)
    # Tidy up this user's expired sessions while we are writing anyway.
    db.execute(delete(UserSession).where(UserSession.user_id == user.id, UserSession.expires_at <= now))
    expires = now + timedelta(days=settings.session_days)
    db.add(UserSession(user_id=user.id, token_hash=_token_hash(token), expires_at=expires))
    db.commit()
    response.set_cookie(
        COOKIE_NAME,
        token,
        max_age=settings.session_days * 24 * 3600,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )


def end_session(db: Session, request: Request, response: Response) -> None:
    token = request.cookies.get(COOKIE_NAME)
    if token:
        db.execute(delete(UserSession).where(UserSession.token_hash == _token_hash(token)))
        db.commit()
    response.delete_cookie(COOKIE_NAME, path="/", httponly=True, secure=settings.cookie_secure, samesite="lax")


def end_other_sessions(db: Session, user: User, request: Request) -> None:
    """Sign the user out everywhere except this browser (after a password change)."""
    keep = _token_hash(request.cookies.get(COOKIE_NAME, ""))
    db.execute(delete(UserSession).where(UserSession.user_id == user.id, UserSession.token_hash != keep))


def optional_user(token: str | None = Security(session_cookie), db: Session = Depends(get_db)) -> User | None:
    if not token:
        return None
    row = db.scalar(select(UserSession).where(UserSession.token_hash == _token_hash(token)))
    # An expired row is left in place (reads never write); it is removed at the user's next sign-in.
    if row is None or _aware(row.expires_at) <= datetime.now(timezone.utc) or not row.user.is_active:
        return None
    return row.user


def current_user(user: User | None = Depends(optional_user)) -> User:
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Please sign in first.")
    return user


def has_permission(user: User, permission: str) -> bool:
    return user.role == "owner" or (user.is_staff and permission in (user.staff_permissions or []))


def require_owner(user: User = Depends(current_user)) -> User:
    if user.role != "owner" or user.is_staff:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the owner can do this.")
    return user


def require_permission(permission: str):
    def dependency(user: User = Depends(current_user)) -> User:
        if not has_permission(user, permission):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Your staff account does not have permission for this area.")
        return user
    return dependency


def require_resident(user: User = Depends(current_user)) -> User:
    if user.role != "resident" or user.is_staff:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Resident accounts only.")
    return user
