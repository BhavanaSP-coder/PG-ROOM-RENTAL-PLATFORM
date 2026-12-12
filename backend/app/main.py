"""
main.py - entry point of the backend.

- creates the FastAPI app and includes the routers from app/routers (all under /api)
- creates missing tables and applies pending schema steps at start-up (migrations.py)
- turns service errors into JSON responses with the right status code
- serves the ../frontend folder, so the website and the API run from one server

Start it from the backend folder with:  uvicorn app.main:app --reload
Interactive API docs: http://localhost:8000/docs
"""
import logging
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import IntegrityError, OperationalError

from .config import FRONTEND_DIR, settings
from .database import UNSAFE_METHODS
from .errors import AppError
from .migrations import init_db
from .routers import announcements, auth, bookings, branches, food_menu, payments, residents, rooms, staff, support, waitlist, workflow
from .services import notification_delivery

log = logging.getLogger("sgl")

DESCRIPTION = """
Backend for the two SGL PG branches.

**Signing in.** Call `POST /api/auth/login` (here: open it, *Try it out*, enter the email and
password). The answer sets an HttpOnly session cookie, and this page then sends it with every
other call. `POST /api/auth/logout` ends the session on the server.

**Who may call what.** Endpoints marked *Public* need no sign-in. *Owner only* endpoints answer
403 to residents. Resident data is private: a resident only ever sees their own bookings, stays,
rent, payments and help requests; asking for someone else's gives 404, as if it did not exist.

**Errors** are JSON: `{"detail": "message"}` (for 422, `detail` is a list naming each invalid field).

| Code | Meaning |
|---|---|
| 400 | The request makes no sense for this data (for example a bed from the other branch) |
| 401 | Not signed in, or wrong email or password |
| 403 | Signed in with the wrong role, or a change sent from another website |
| 404 | Not found (also used for other residents' items) |
| 409 | Conflict: bed already taken, rent already paid, already moved in, and so on |
| 422 | Invalid data: missing or unknown fields, wrong formats, dates in the wrong order |
| 429 | Too many wrong passwords; wait and try again |
| 503 | The database stayed busy for 30 seconds; try again |

**Payments.** The default is a local test flow. Set `PAYMENT_MODE=razorpay` and configure
merchant credentials in `backend/.env` to use the hosted Razorpay checkout. Card and bank
details are handled by the provider checkout and are never accepted by this API.
"""

TAGS = [
    {"name": "auth", "description": "Register (residents only), sign in, sign out, change password, current user."},
    {"name": "branches", "description": "The two branches: details, amenities, facilities, house rules, bed counts."},
    {"name": "rooms", "description": "Availability (public), room types, rooms, beds, prices and maintenance (owner)."},
    {"name": "bookings", "description": "Booking requests, approval, rejection, cancellation and move-in."},
    {"name": "residents", "description": "Residents (owner), stays and occupancy history, move-out."},
    {"name": "rent and payments", "description": "Rent charges, hosted checkout, payment verification and receipts."},
    {"name": "announcements", "description": "Notices for one branch or both."},
    {"name": "help center", "description": "Residents' help requests, replies and status."},
    {"name": "food menu", "description": "Branch weekly menus."},
    {"name": "resident operations", "description": "Maintenance, requests, visitors, feedback, notifications, expenses and reports."},
    {"name": "health", "description": "Is the server running?"},
]


@asynccontextmanager
async def lifespan(_app: FastAPI):
    applied = init_db()
    if applied:
        log.warning("Database schema updated: %s", "; ".join(applied))
    yield


app = FastAPI(
    title="SGL PG Rental Management API",
    version="1.1.0",
    description=DESCRIPTION,
    openapi_tags=TAGS,
    lifespan=lifespan,
)

app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.allowed_hosts)

for module in (auth, branches, rooms, bookings, residents, payments, announcements, support, food_menu, workflow, staff, waitlist):
    app.include_router(module.router)


@app.middleware("http")
async def refuse_cross_site_writes(request: Request, call_next):
    """CSRF guard, on top of the SameSite=Lax cookie.

    Browsers add an Origin header to cross-site requests. A request that changes
    data and comes from a page on another site is refused. Tools like curl and
    the test client send no Origin header and are not affected.
    """
    origin = request.headers.get("origin")
    if request.method in UNSAFE_METHODS and request.url.path.startswith("/api/") and origin:
        if urlsplit(origin).netloc != request.headers.get("host"):
            return JSONResponse(status_code=403, content={"detail": "Requests from other websites are not allowed."})
    return await call_next(request)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    if settings.app_env == "production":
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
    return response


@app.exception_handler(AppError)
async def app_error_handler(_request: Request, exc: AppError):
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.message})


@app.exception_handler(IntegrityError)
async def integrity_error_handler(_request: Request, _exc: IntegrityError):
    return JSONResponse(status_code=409, content={"detail": "That change conflicts with existing data."})


@app.exception_handler(OperationalError)
async def operational_error_handler(_request: Request, exc: OperationalError):
    if "locked" in str(exc.orig) or "busy" in str(exc.orig):
        return JSONResponse(
            status_code=503,
            content={"detail": "The database is busy. Please try again in a moment."},
            headers={"Retry-After": "2"},
        )
    log.exception("Database error", exc_info=exc)
    return JSONResponse(status_code=500, content={"detail": "Something went wrong on the server."})


@app.exception_handler(Exception)
async def unexpected_error_handler(_request: Request, exc: Exception):
    # The details go to the server log only, never to the browser.
    log.exception("Unexpected error", exc_info=exc)
    return JSONResponse(status_code=500, content={"detail": "Something went wrong on the server."})


@app.get("/api/health", tags=["health"])
def health():
    """Public. Answers {"status": "ok"} while the server runs."""
    return {"status": "ok"}


# The website. Mounted last so /api/... and /docs take priority.
if FRONTEND_DIR.is_dir():
    app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")
