"""
config.py - settings.

Values are read from environment variables, which can be put in backend/.env
(see .env.example). Real secrets are never written in the code.
"""
import os
import secrets
import warnings
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_DIR = BACKEND_DIR.parent
FRONTEND_DIR = PROJECT_DIR / "frontend"

load_dotenv(BACKEND_DIR / ".env")

PLACEHOLDER_SECRET = "replace-with-a-long-random-string"


def _bool(value: str | None, default: bool) -> bool:
    if value is None or value == "":
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _int(name: str, default: int, low: int, high: int) -> int:
    raw = os.getenv(name, "").strip()
    if raw == "":
        return default
    try:
        value = int(raw)
    except ValueError:
        raise RuntimeError(f"{name} in backend/.env must be a whole number (got {raw!r}).") from None
    if not low <= value <= high:
        raise RuntimeError(f"{name} in backend/.env must be between {low} and {high} (got {value}).")
    return value


@dataclass(frozen=True)
class Settings:
    app_env: str
    database_url: str
    secret_key: str
    payment_mode: str
    razorpay_key_id: str
    razorpay_key_secret: str
    cookie_secure: bool
    session_days: int
    bcrypt_rounds: int
    rent_due_day: int
    public_base_url: str
    smtp_host: str
    smtp_port: int
    smtp_username: str
    smtp_password: str
    smtp_from: str
    smtp_starttls: bool
    twilio_account_sid: str
    twilio_auth_token: str
    twilio_from_number: str
    photo_storage_dir: Path
    allowed_hosts: list[str]


def load_settings() -> Settings:
    app_env = os.getenv("APP_ENV", "development").strip().lower()
    if app_env not in {"development", "test", "production"}:
        raise RuntimeError("APP_ENV must be development, test, or production.")
    secret = os.getenv("SECRET_KEY", "")
    if app_env == "production" and (not secret or secret == PLACEHOLDER_SECRET or len(secret) < 32):
        raise RuntimeError("Set a persistent SECRET_KEY of at least 32 characters before starting in production.")
    if not secret or secret == PLACEHOLDER_SECRET:
        # Development fallback: a random key for this run only.
        # Everyone is signed out when the server restarts. Set SECRET_KEY in .env to avoid that.
        warnings.warn("SECRET_KEY is not set in backend/.env; using a temporary random key.", stacklevel=2)
        secret = secrets.token_urlsafe(48)

    payment_mode = os.getenv("PAYMENT_MODE", "mock").strip().lower()
    if payment_mode not in {"mock", "razorpay"}:
        raise RuntimeError("PAYMENT_MODE must be 'mock' or 'razorpay'.")
    razorpay_key_id = os.getenv("RAZORPAY_KEY_ID", "").strip()
    razorpay_key_secret = os.getenv("RAZORPAY_KEY_SECRET", "").strip()
    if payment_mode == "razorpay" and (not razorpay_key_id or not razorpay_key_secret):
        raise RuntimeError("Set RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET in backend/.env before enabling Razorpay.")

    database_url = os.getenv("DATABASE_URL", "sqlite:///./sgl.db")
    # A relative SQLite path is taken relative to the backend folder, wherever the command is run from.
    if database_url.startswith("sqlite:///./"):
        database_url = "sqlite:///" + str(BACKEND_DIR / database_url[len("sqlite:///./"):])

    cookie_secure = _bool(os.getenv("COOKIE_SECURE"), app_env == "production")
    public_base_url = os.getenv("PUBLIC_BASE_URL", "http://127.0.0.1:8000").rstrip("/")
    raw_allowed_hosts = os.getenv("ALLOWED_HOSTS", "")
    allowed_hosts = [host.strip() for host in (raw_allowed_hosts or "localhost,127.0.0.1,testserver").split(",") if host.strip()]
    photo_storage_dir = Path(os.getenv("PHOTO_STORAGE_DIR", str(BACKEND_DIR / "storage" / "private-photos"))).expanduser()
    if not photo_storage_dir.is_absolute():
        photo_storage_dir = BACKEND_DIR / photo_storage_dir
    if app_env == "production" and not cookie_secure:
        raise RuntimeError("COOKIE_SECURE must be true in production.")
    if app_env == "production" and not public_base_url.startswith("https://"):
        raise RuntimeError("PUBLIC_BASE_URL must use https:// in production.")
    if app_env == "production" and (not raw_allowed_hosts.strip() or not allowed_hosts or "*" in allowed_hosts):
        raise RuntimeError("Set ALLOWED_HOSTS to explicit hostnames in production.")

    return Settings(
        app_env=app_env,
        database_url=database_url,
        secret_key=secret,
        payment_mode=payment_mode,
        razorpay_key_id=razorpay_key_id,
        razorpay_key_secret=razorpay_key_secret,
        cookie_secure=cookie_secure,
        session_days=_int("SESSION_DAYS", 7, 1, 90),
        bcrypt_rounds=_int("BCRYPT_ROUNDS", 12, 4, 16),
        # Up to the 28th, so every month has the due day.
        rent_due_day=_int("RENT_DUE_DAY", 5, 1, 28),
        public_base_url=public_base_url,
        smtp_host=os.getenv("SMTP_HOST", "").strip(),
        smtp_port=_int("SMTP_PORT", 587, 1, 65535),
        smtp_username=os.getenv("SMTP_USERNAME", "").strip(),
        smtp_password=os.getenv("SMTP_PASSWORD", ""),
        smtp_from=os.getenv("SMTP_FROM", "").strip(),
        smtp_starttls=_bool(os.getenv("SMTP_STARTTLS"), True),
        twilio_account_sid=os.getenv("TWILIO_ACCOUNT_SID", "").strip(),
        twilio_auth_token=os.getenv("TWILIO_AUTH_TOKEN", ""),
        twilio_from_number=os.getenv("TWILIO_FROM_NUMBER", "").strip(),
        photo_storage_dir=photo_storage_dir,
        allowed_hosts=allowed_hosts,
    )


settings = load_settings()
