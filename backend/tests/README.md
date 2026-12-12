# Tests

Run from the `backend` folder (with the virtual environment active):

```bash
python -m pytest            # all tests, about 20 seconds
python -m pytest -v         # with each test's name
python -m pytest tests/test_concurrency.py   # one file
```

Each test gets a fresh SQLite database in a temporary folder, created by the same start-up
code as the server (`app/migrations.py`) and filled by the same seed code as
`python -m app.seed`. Settings are set in `conftest.py`, so the tests never touch
`backend/sgl.db` or `backend/.env`.

| File | Covers |
|---|---|
| `test_auth.py` | Sign in, wrong passwords, registration rules, bcrypt hashes, sessions ended by sign-out, expired and forged cookies, very long passwords (no server error), shared wrong-password limit (429), one-use password reset, password change signing out other browsers, cross-site (CSRF-style) posts |
| `test_roles.py` | Every owner-only endpoint refuses residents (403) and signed-out users (401); every private endpoint refuses signed-out users; residents never see or change each other's bookings, rent, payments or help requests, even with `?branch_id=`; public data and residents' answers carry no one else's personal details |
| `test_availability.py` | Bed counts, only free beds offered as bookable, maintenance and occupied beds never bookable, future approved bookings blocking only overlapping dates, move-out freeing a bed, owner edits of branches, amenities, facilities, house rules, rooms and prices, room type and branch checks, the 12-beds-per-room limit |
| `test_bookings.py` | Request, approve, reject, cancel, move-in, room change history, a room change billing a month only once, date validation, `?status=` checks, second approval refused, two simultaneous approvals (only one wins), the write lock, and the database rules (bed overlap triggers, one stay at a time per resident, one open request per resident) |
| `test_concurrency.py` | Requests released at the same moment: many requests from one resident (one is accepted), five approvals for one bed (one wins), approve against cancel, reject or maintenance, double move-in and move-out, several payments completing for one rent (paid once), cash against online payment, rent generated twice, and ordinary parallel writes by different people (none fail) |
| `test_payments.py` | Pending, success and failed payments kept apart, rent marked paid only by a successful payment, no paying twice, card fields refused and no card columns, owner cash payments, monthly rent generation, SQL filters and optional pagination |
| `test_razorpay_sandbox.py` | Razorpay sandbox-shaped order/payment contract, captured amount and currency checks, valid and invalid signatures |
| `test_notifications.py` | Notification outbox is created in the same transaction; delivery failures are scheduled for retry |
| `test_photo_storage.py` | New uploads are written to private file storage, readable afterward, and must match their declared image type |
| `test_config.py` | Razorpay credentials, production requirements for secret, Secure cookie, HTTPS URL and explicit hosts, numeric setting validation |
| `test_announcements_support.py` | Notices for one branch or both, residents seeing only their branch, editing a notice's text and audience, help request replies and status |
| `test_migrations.py` | A new database has every table, index and trigger; running the migrations again changes nothing; a database from an older version is upgraded and keeps its data; an upgrade that would break the new rules stops with a clear message and changes nothing; a database from newer code is refused; starting the server creates the tables |
| `test_errors.py` | Error answers: 422 lists each field, unknown API addresses are JSON 404s, unexpected errors are a plain 500 without internal details, a busy database is 503 with `Retry-After`, the API docs describe sign-in and payment modes |

`conftest.py` also has `at_the_same_time(...)`, which runs several requests in threads
released together, and helpers for signing in as the demo accounts.

Browser auth checks live in `frontend/tests/` and run with Playwright; see
`frontend/README.md`.
