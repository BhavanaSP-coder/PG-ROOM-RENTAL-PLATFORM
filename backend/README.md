# Backend

FastAPI + SQLAlchemy + SQLite. The [main README](../README.md) has the full setup, the
settings table, the demo accounts and the API overview. This page is the short version for
working on the backend itself.

## Commands (run from this `backend` folder)

macOS / Linux (Windows: use `py` for `python3` and `.venv\Scripts\Activate.ps1` to activate):

```bash
python3 -m venv .venv                 # once
source .venv/bin/activate             # every new terminal
pip install -r requirements.txt       # once, and after requirements.txt changes
cp .env.example .env                  # once, then fill in the placeholders
python -m app.seed                    # create the tables and the demo data (backend/sgl.db)
uvicorn app.main:app --reload         # start: http://localhost:8000 and http://localhost:8000/docs
python -m pytest                      # run all tests (own temporary database)
```

Other database commands:

| Command | What it does |
|---|---|
| `python -m app.migrations` | Create missing tables and apply pending upgrade steps. Adds no data. |
| `python -m app.seed` | The same, then adds the demo data if the database is empty |
| `python -m app.seed --reset` | Delete all tables and data, then create everything again with demo data |

The server also runs the migrations every time it starts, so a database made by an older
version of this code is upgraded automatically (data is kept).

## Settings (`backend/.env`)

| Variable | Default | Notes |
|---|---|---|
| `DATABASE_URL` | `sqlite:///./sgl.db` | `./` means the `backend` folder, wherever you start from |
| `SECRET_KEY` | temporary random key | Keys the session-token HMAC. Set it, or everyone is signed out on restart. |
| `DEMO_OWNER_PASSWORD`, `DEMO_RESIDENT_PASSWORD` | random, printed once | Used only by `python -m app.seed`; at least 8 characters |
| `PAYMENT_MODE` | `mock` | `mock` uses the local test flow; `razorpay` enables hosted checkout after valid credentials are configured. |
| `COOKIE_SECURE` | `false` | `true` when served over HTTPS |
| `APP_ENV` | `development` | `production` enforces Secure cookies, a persistent secret, HTTPS `PUBLIC_BASE_URL`, and explicit `ALLOWED_HOSTS` |
| `ALLOWED_HOSTS` | `localhost,127.0.0.1,testserver` | Comma-separated allowed hostnames |
| `PUBLIC_BASE_URL` | `http://127.0.0.1:8000` | Public reset-link URL; use HTTPS in production |
| `PHOTO_STORAGE_DIR` | `./storage/private-photos` | Private photo files; back up this directory alongside the database |
| `SESSION_DAYS` | `7` | 1 to 90 |
| `RENT_DUE_DAY` | `5` | 1 to 28 |
| `BCRYPT_ROUNDS` | `12` | 4 to 16. Leave it alone; the tests use 4 for speed. |

A value outside its range stops the server with a message naming the setting.

## Where things live

| Path | Holds |
|---|---|
| `app/main.py` | The FastAPI app: routers, error answers, CSRF guard, API docs text. Runs the migrations at start-up and serves the `../frontend` folder. |
| `app/config.py` | Settings read from `backend/.env` (see `.env.example`), with range checks |
| `app/database.py` | The database connection. Write requests get transactions that take the write lock first. |
| `app/migrations.py` | Creates the tables and applies numbered upgrade steps (`schema_version` table) |
| `app/models/` | Database tables, the one-open-request index and the SQLite overlap triggers (see `../docs/data-model.md`) |
| `app/schemas/` | Checks for the data the browser sends (unknown fields are refused) and the allowed `?status=` values |
| `app/routers/` | API endpoints, one file per area: auth, branches, rooms, bookings, residents, payments, announcements, support |
| `app/services/` | Shared rules: bed status, availability, requests, approvals, move-ins and move-outs without double booking; rent and payment verification |
| `app/notification_worker.py` | Separate worker that claims and retries durable email/SMS outbox jobs |
| `app/security.py` | Password hashing, sign-in sessions, the wrong-password limit and the owner/resident checks |
| `app/serializers.py` | Exactly what JSON each endpoint sends back |
| `app/errors.py` | Errors that become 400, 403, 404 and 409 responses |
| `app/seed.py` | The demo data: `python -m app.seed` |
| `tests/` | pytest tests: `python -m pytest` (see `tests/README.md`) |
| `requirements.txt` | Python packages, pinned to the tested versions |
| `.env.example` | Placeholder settings. Copy to `.env` and fill in your own values. |

## How simultaneous requests are handled

SQLite allows one writer at a time. Every request that can change data (POST, PUT, PATCH,
DELETE) gets a session whose transactions start with `BEGIN IMMEDIATE`, so it takes the
write lock before reading and the next write waits its turn (up to 30 seconds, then 503).
Without this, two writes at the same moment failed straight away with "database is locked".
Reads (GET) never wait.

Inside that lock the services check again before changing anything (bed still free, booking
still `requested`, rent still unpaid). The database adds its own rules on top (triggers and a
unique index, see `../docs/data-model.md`), so even code that skips the services cannot create
a double booking.

## Changing the database schema

1. Change the model in `app/models/`.
2. Add a step at the end of `STEPS` in `app/migrations.py` that makes the same change to an
   existing database (for example `ALTER TABLE ... ADD COLUMN ...`). Write it so it does no
   harm if run twice. Never renumber old steps.
3. Add a test in `tests/test_migrations.py`, then start the server or run `python -m app.migrations`.

## Payments

`PAYMENT_MODE=mock` is the default. To use hosted Razorpay checkout, set
`PAYMENT_MODE=razorpay` and configure `RAZORPAY_KEY_ID` and `RAZORPAY_KEY_SECRET`.
`POST /api/payments/{id}/mock-complete` is available only in mock mode. Razorpay verification
checks the provider signature and then fetches the payment to confirm order, captured status,
currency and amount. Start with sandbox credentials; the checked-in contract tests use
sandbox-shaped responses and do not prove a live merchant account is configured.

## Email and SMS worker

In-app notifications are committed with their associated business change. When SMTP or
Twilio is configured, external messages are added to a durable outbox in that same database
transaction. Run one or more worker processes alongside the API. Claims use a short database
lock, so multiple workers can safely drain the same queue:

```bash
python -m app.notification_worker
```

The worker retries temporary failures with increasing delays, up to eight attempts. Use
`python -m app.notification_worker --once` to process currently due messages and exit.
Password reset emails use the same queue. Monitor rows in `outbound_deliveries` with status
`failed` and resolve provider configuration issues before retrying manually.
