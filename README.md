# SGL PG Rental Management

A web application for **SGL**, a PG (paying guest) business with **exactly two branches**.
The owner (admin) manages both branches; each resident sees only their own account.

This version has a complete backend and a refreshed frontend for public browsing, resident tasks and common owner actions. A few advanced account and property-editing workflows remain API-only. The table below says what works.

---

## What works now

| Part | State |
|---|---|
| Landing page, bed board, branch comparison | **Live data** from the database when the backend runs (sample data otherwise) |
| Sign in and sign out (owner and resident) | **Working** in the website and the API |
| Owner dashboard: occupancy summary and room board | **Live data**, owner only |
| Resident dashboard: room and rent summary | **Live data**, residents only |
| Resident registration, password reset, password change | **Registration and email reset screens available.** Changing an authenticated password remains API-only. |
| Booking requests, approval, rejection, cancellation and move-in | **Interactive dashboard and workspace** for resident requests and owner decisions; move-out is available from Residents. |
| Rooms and maintenance (owner) | **Interactive room status screen.** Creating rooms and editing prices and branch details remain API-only. |
| Availability and booking requests | **Interactive date-based availability and room request flow.** |
| Rent charges and payments | **Interactive dashboard and rent ledger.** Mock mode is the default; hosted Razorpay is configurable below. |
| Announcements and complaints | **Interactive resident complaint form and owner inbox**, plus notices and replies. |
| Razorpay hosted checkout | **Implemented behind configuration.** Use test credentials first; provider-shaped contract tests are included, but a live merchant round-trip has not been verified. |

The API is available in the interactive docs at **http://localhost:8000/docs**. Residents can create an account or request an email password reset from the sign-in page. Password reset email requires SMTP settings and the notification worker.

---

## Technology stack

| Layer | Choice | Why |
|---|---|---|
| Frontend | **HTML, CSS and plain JavaScript** (unchanged) | No build step. `assets/js/data.js` is the only file that talks to the API. |
| Backend | **Python with FastAPI** | Simple Python code, automatic API docs, easy to test |
| Database | **SQLite through SQLAlchemy** | One file while learning. Tables are created and upgraded automatically (`backend/app/migrations.py`). `DATABASE_URL` can point to PostgreSQL later (not tested yet). |
| Sign-in | **bcrypt** password hashes; random session token in an **HttpOnly, SameSite=Lax cookie**; only an HMAC of the token is stored in the database; roles checked on the server | Secure basics without extra services. Sessions can be ended on the server (sign out). |
| Payments | **Mock mode** | Works without any account and moves no real money |
| Tests | **pytest + Playwright** | Backend and browser-level auth/payment checks; see `backend/tests/README.md` and `frontend/README.md` |

---

## Run it locally

You need **Python 3.10 or newer** (tested with Python 3.13.1). Check with `python3 --version`
(on Windows: `py --version`). All commands below are run from the `backend` folder.

### 1. Install (once)

macOS / Linux:

```bash
cd sgl-pg-rental-management/backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Windows (PowerShell):

```powershell
cd sgl-pg-rental-management\backend
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
```

### 2. Configure `backend/.env`

Open `backend/.env` and replace the placeholders:

| Setting | What to put |
|---|---|
| `SECRET_KEY` | A long random string. Make one with `python -c "import secrets; print(secrets.token_urlsafe(48))"`. If left as the placeholder, a temporary key is used and everyone is signed out when the server restarts. |
| `DEMO_OWNER_PASSWORD` | A password (8+ characters) for the demo owner account |
| `DEMO_RESIDENT_PASSWORD` | A password (8+ characters) shared by the three demo resident accounts |
| `DATABASE_URL` | Leave as `sqlite:///./sgl.db` (a file in the `backend` folder) |
| `PAYMENT_MODE` | Leave as `mock`, or set `razorpay` with sandbox credentials to test hosted checkout |
| `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET` | Required only when `PAYMENT_MODE=razorpay`; use authorized sandbox credentials first |
| `COOKIE_SECURE` | `false` for `http://localhost`; `true` when served over HTTPS |
| `APP_ENV` | `development` | Set `production` to require a persistent secret, HTTPS reset URL, Secure cookies and explicit `ALLOWED_HOSTS` |
| `ALLOWED_HOSTS` | `localhost,127.0.0.1,testserver` | Comma-separated hostnames accepted by the app; set your public hostname in production |
| `PUBLIC_BASE_URL` | `http://127.0.0.1:8000` | Public URL used in password reset links; must use HTTPS in production |
| `PHOTO_STORAGE_DIR` | `backend/storage/private-photos` | Private filesystem location for new support and maintenance photos; include it in backups |
| `SESSION_DAYS` | How long a sign-in lasts, 1 to 90 days (default 7) |
| `RENT_DUE_DAY` | Day of the month rent is due, 1 to 28 (default 5) |

If you skip the demo passwords, the seed step makes random ones and prints them once.
`.env` is in `.gitignore`: never commit it.

### 3. Create the database and demo data

```bash
python -m app.seed
```

This creates `backend/sgl.db` with all tables and fills it with the demo data. It does
nothing if the database already has data. To wipe everything and start again:

```bash
python -m app.seed --reset
```

How the tables are created and kept up to date:

- The tables are created by `app/migrations.py`. It runs **automatically every time the
  server starts**, and inside `python -m app.seed`.
- It creates any missing table, then applies the numbered upgrade steps a database made by
  an older version still needs. The step number is stored in the `schema_version` table.
  Your data is kept.
- To create or upgrade the tables **without** adding demo data, run `python -m app.migrations`.

### 4. Start the backend

```bash
uvicorn app.main:app --reload
```

Then open:

- **http://localhost:8000** the website (served by the backend)
- **http://localhost:8000/login.html** sign in
- **http://localhost:8000/docs** interactive API docs (also **/redoc**, and the raw schema at **/openapi.json**)

Use another port with `--port 8001` if 8000 is taken. Press Ctrl+C to stop. Next time, only
`source .venv/bin/activate` (Windows: `.venv\Scripts\Activate.ps1`) and step 4 are needed.

### 5. Run the tests

```bash
python -m pytest
```

The tests use their own temporary database and settings, and never touch `sgl.db` or `.env`.
They take about 20 seconds. For one file: `python -m pytest tests/test_bookings.py`;
for names in full: `python -m pytest -v`.

For browser-level checks, see `frontend/README.md` (Node.js and Playwright are required).

### Without Python packages

The website still opens without the backend (double-click `frontend/index.html`, or
`python3 -m http.server 8000 --directory frontend`). It then shows the sample data from
`frontend/assets/js/sample-data.js`, says the backend is not running, and sign-in is
unavailable.

---

## Demo accounts

Created by `python -m app.seed`. The passwords are the ones in your `backend/.env`
(or the random ones the seed printed).

| Email | Role | Notes |
|---|---|---|
| `owner@sgl.example` | Owner | Manages both branches |
| `resident1@sgl.example` | Resident | Asha Demo, Branch 1, room 104, Bed A. Has an unpaid month and a help request with a reply. |
| `resident2@sgl.example` | Resident | Ravi Demo, Branch 2, room 102, Bed A |
| `resident3@sgl.example` | Resident | Meera Demo, no room yet: use this one to send a booking request |

The seed also adds "Sample Resident N" people in the occupied beds (they **cannot** sign
in), a pending booking request, rent and payment history, and announcements. The beds
match the starter's sample data: Branch 1 has 6 free beds of 40, Branch 2 has 3 of 30.

---

## API overview

All endpoints are under `/api`. Request and response bodies are JSON. Unknown fields in a
request body are refused (422). Errors look like `{"detail": "message"}` (for 422,
`detail` is a list that names each invalid field):

| Code | Meaning |
|---|---|
| **400** | Bad request for this data, e.g. a bed from the other branch |
| **401** | Not signed in, or wrong email or password |
| **403** | Wrong role, or a change sent from another website |
| **404** | Not found. Also the answer for other residents' items, so nothing leaks. |
| **409** | Conflict: bed already taken, rent already paid, request already open, already moved in |
| **422** | Invalid data, e.g. missing field, unknown field, bad date order, unknown `?status=` value |
| **429** | Too many wrong passwords; wait (the `Retry-After` header says how many seconds) |
| **503** | The database stayed busy for 30 seconds; try again |

| Method and path | Who | What |
|---|---|---|
| `POST /api/auth/register` | anyone | Create a **resident** account and sign in (owner accounts cannot be registered) |
| `POST /api/auth/password-reset/request`, `POST /api/auth/password-reset` | anyone | Request a non-enumerating email reset link; redeem a one-use token within 30 minutes |
| `POST /api/auth/login` / `POST /api/auth/logout` | anyone | Sign in (sets the cookie) / sign out (ends the session on the server). After 5 wrong passwords for one email from one address in 15 minutes, sign-in answers 429. |
| `POST /api/auth/change-password` | signed in | `{"current_password", "new_password"}`. Signs out your other browsers. |
| `GET /api/auth/me` | signed in | Current user; residents also get their current stay. `GET /api/auth/session` is the same but returns `{"user": null}` instead of 401. |
| `GET /api/branches`, `GET /api/branches/{id}` | public | Both branches with room types, rooms, today's bed status and counts |
| `GET /api/branches/compare` | public | Rent range, deposits, AC, free/occupied/maintenance counts, occupancy %, free beds per room type, amenities, facilities, house rules |
| `PATCH /api/branches/{id}` | owner | Edit name, address, summary, meals, facilities, house rules, amenities. Branches cannot be added or deleted. |
| `GET /api/availability?branch_id=&move_in=&move_out=&room_type_id=` | public | Only beds that can really be booked for those dates |
| `GET /api/rooms` | public | Rooms with bed status (no resident details) |
| `POST /api/rooms`, `PATCH /api/rooms/{id}`, `POST /api/rooms/{id}/beds` | owner | Add rooms and beds (at most 12 per room), change type/floor, maintenance on/off (refused if someone lives there or has an approved booking) |
| `POST /api/room-types?branch_id=`, `PATCH /api/room-types/{id}` | owner | Room types, rent and deposit |
| `POST /api/bookings` | resident | Request a bed (`bed_id`) or a room type (`room_type_id`) with `move_in` and optional `move_out`. One open request per resident. |
| `GET /api/bookings`, `GET /api/bookings/{id}` | owner: all; resident: own | Booking requests and history (`?status=requested\|approved\|rejected\|cancelled\|moved_in\|completed`) |
| `POST /api/bookings/{id}/cancel` | resident (own) or owner | Cancel before move-in |
| `POST /api/bookings/{id}/approve` | owner | Approve (give `bed_id` if the request named only a room type). Refused with 409 if the bed is taken. |
| `POST /api/bookings/{id}/reject` | owner | Reject with a reason |
| `POST /api/bookings/{id}/move-in` | owner | Start the stay (bed becomes occupied) and the first month's rent |
| `GET /api/stays` | owner: all; resident: own | Occupancy history (`?current_only=true`) |
| `POST /api/stays/{id}/move-out` | owner | End the stay; the bed becomes free |
| `GET /api/residents`, `GET /api/residents/{id}` | owner | Residents with current bed, stay history, bookings and rent |
| `GET /api/rent` | owner: all; resident: own | Rent charges (`?status=due\|overdue\|paid`, `?period=YYYY-MM`, `?branch_id=`, optional `?limit=&offset=`) with payment attempts |
| `POST /api/rent/generate` | owner | Create a month's rent for everyone living there that month (`{"period": "2026-11"}`); safe to repeat |
| `POST /api/rent/{id}/record-cash` | owner | Record rent paid outside the app |
| `POST /api/payments/checkout` | resident | Start paying a rent charge: creates a **pending** MOCK payment |
| `POST /api/payments/{id}/mock-complete` | resident | **MOCK ONLY**: `{"outcome": "success"}` or `"failure"`, standing in for the provider's confirmation |
| `GET /api/payments`, `GET /api/payments/{id}` | owner: all; resident: own | Payment history (`?status=pending\|success\|failed`) |
| `GET /api/announcements` | signed in | Owner: all. Resident: their branch's notices plus those for both branches. |
| `POST /api/announcements`, `PATCH /api/announcements/{id}`, `DELETE /api/announcements/{id}` | owner | Post, edit or delete a notice for one branch (`branch_id`) or both (no `branch_id` / `null`) |
| `GET /api/support`, `GET /api/support/{id}` | owner: all; resident: own | Help requests with replies and status (`?status=open\|in_progress\|resolved`) |
| `POST /api/support` | resident | Send a help request to the owner |
| `POST /api/support/{id}/replies` | owner, or the resident who sent it | Reply / follow up (the owner's first reply moves it to `in_progress`) |
| `PATCH /api/support/{id}` | owner | Set status `open`, `in_progress` or `resolved` |
| `GET /api/health` | public | `{"status": "ok"}` |

The full list with request and response shapes is at http://localhost:8000/docs.

### Try the mock payment flow

In http://localhost:8000/docs, or with `curl` from another terminal while the backend runs
(replace `YOUR_RESIDENT_PASSWORD`, and `RENT_CHARGE_ID` / `PAYMENT_ID` with the `id`
values from the previous answers):

```bash
curl -c cookies.txt -H "Content-Type: application/json" -d '{"email":"resident1@sgl.example","password":"YOUR_RESIDENT_PASSWORD"}' http://localhost:8000/api/auth/login
curl -b cookies.txt http://localhost:8000/api/rent
curl -b cookies.txt -H "Content-Type: application/json" -d '{"rent_charge_id": RENT_CHARGE_ID}' http://localhost:8000/api/payments/checkout
curl -b cookies.txt -H "Content-Type: application/json" -d '{"outcome":"success"}' http://localhost:8000/api/payments/PAYMENT_ID/mock-complete
```

Use a rent charge whose `status` is `due` or `overdue`. The checkout answer says
`"status": "pending"` and carries a `MOCK PAYMENT` notice; after `mock-complete` the
payment is `success` (rent becomes `paid`) or `failed` (rent stays unpaid, try again).
`cookies.txt` holds your session; delete it when done.

---

## Security and data rules

- Passwords: bcrypt hashes only. Wrong email and wrong password get the same answer and
  take the same time. After 5 wrong passwords for one email from one address within 15
  minutes, sign-in waits (429). Failure buckets are HMAC-keyed and stored in the shared
  database, so they survive restarts when `SECRET_KEY` is stable and are shared by server
  processes.
- Sessions: 256-bit random token in an `HttpOnly`, `SameSite=Lax` cookie (`Secure` when
  `COOKIE_SECURE=true`). The database stores only an HMAC-SHA256 of it keyed with
  `SECRET_KEY`. Sign-out deletes the session; sessions expire after `SESSION_DAYS`; a
  password change signs out every other browser.
- Every protected endpoint checks the role on the server. A resident asking for another
  resident's booking, stay, rent, payment or help request gets 404, as if it did not exist,
  and filters such as `?branch_id=` never widen what a resident can see. Public endpoints
  (branches, rooms, availability) contain no personal details.
- No double booking: approvals, move-ins, cancellations, rejections, move-outs and
  maintenance changes run in a transaction that holds the database write lock and check
  again before writing. The database itself also refuses two approved bookings or stays on
  one bed for overlapping dates, two stays at once for one resident, and two open requests
  for one resident. Details in `docs/data-model.md`.
- Requests that change data and arrive at the same moment wait for each other instead of
  failing. Tested with simultaneous requests in `backend/tests/test_concurrency.py`.
- Cross-site requests (CSRF): besides the `SameSite=Lax` cookie, the server refuses any
  request that changes data and carries an `Origin` header from another website. Request
  bodies must be JSON, which a plain HTML form on another site cannot send.
- Payments: unknown fields are refused, so card numbers or CVVs sent by mistake are rejected,
  never stored, and no table has a column for them. Payment status is decided on the server.
  A payment can be completed only once, and rent is marked paid by exactly one successful
  payment, also when several are completed at the same moment.
- New support and maintenance photos are decoded, verified and stored outside the relational
  database in a private directory; older database-stored photos remain readable.
- Resident notices and optional email/SMS jobs are committed together. Run
  `python -m app.notification_worker` as a separate process to deliver and retry messages.
- Server errors answer `{"detail": "Something went wrong on the server."}`; the details go
  to the server log only.
- No secrets in the code: settings come from `backend/.env`; `.env.example` holds placeholders.

---

## Known backend limitations

- **Payments:** Razorpay hosted checkout is available when configured, but a live provider
  round-trip has not been verified here. No refunds or partial payments. Configure a test
  merchant account first; pending attempts can remain pending if a resident closes checkout.
- **Rent:** one full month per resident per month, no part-month amounts. After a room change
  in the middle of a month, that month is billed once at the first room's rent; the new rent
  starts next month. Monthly rent is created when the owner calls `POST /api/rent/generate`
  (nothing runs on a timer). Deposits are shown but not charged or tracked.
- **Planned move-out dates:** a booking's `move_out` is not copied to the stay. After move-in
  the bed counts as taken until the owner records the move-out.
- Behind a reverse proxy on another machine, configure trusted forwarded headers at the
  proxy/server boundary, or every visitor may count as the proxy's address for sign-in limits.
- No email verification or account deletion. There is one
  owner account, created by the seed script.
- **PostgreSQL is not tested.** The overlap triggers exist only on SQLite; on PostgreSQL only
  the locked-transaction checks and the one-open-request index apply.
- Migrations are a small built-in runner (`app/migrations.py`): upgrades only, no downgrades.
  Back up `sgl.db` yourself before upgrading.
- Rent supports optional `limit`/`offset` pagination; other lists remain unpaginated.
- Production configuration rejects insecure cookie, non-HTTPS public URL and wildcard/missing
  host settings, and adds baseline security headers. HTTPS termination, operational backups,
  monitoring and deployment-specific hardening still need to be configured.
- Photo files are not included in the database backup. Back up `PHOTO_STORAGE_DIR` alongside
  the database and test restoring both together.

---

## Folder structure

```
sgl-pg-rental-management/
├── README.md                  this file
├── .gitignore
├── frontend/                  the website (served by the backend at http://localhost:8000)
│   ├── index.html, branches.html, booking.html, login.html
│   ├── resident/              resident dashboard, rent, notices and help screens
│   ├── admin/                 owner dashboard, bookings, rooms, residents and finance screens
│   ├── tests/                 Playwright browser checks
│   └── assets/
│       ├── css/styles.css
│       ├── js/sample-data.js  sample data, used only when the backend is not running
│       ├── js/data.js         the one place pages get data from: the API (or the sample data)
│       ├── js/app.js          header, footer, sign-in, and the parts drawn from data
│       ├── js/features.js     loads the feature module for the current page
│       ├── js/features/       shared runtime plus page-specific feature modules
│       └── img/
│       └── img/
├── backend/
│   ├── app/                   main.py, config.py, database.py, migrations.py, security.py,
│   │                          seed.py, models/, schemas/, routers/, services/ (see backend/README.md)
│   ├── tests/                 pytest tests (see backend/tests/README.md)
│   ├── pytest.ini
│   ├── requirements.txt
│   └── .env.example           placeholder settings; copy to .env
└── docs/
    ├── roadmap.md             build phases and where things stand
    └── data-model.md          database tables and the double-booking rules
```

---

## Changing the data

With the backend running, data lives in the database (`backend/sgl.db`). Change it through
the owner endpoints (for example `PATCH /api/branches/1` to set the real branch names and
addresses), or edit `BRANCHES` in `backend/app/seed.py` and run `python -m app.seed --reset`.

`frontend/assets/js/sample-data.js` is only used when the backend is not running.

---

## Design notes

- **Bed board:** each small block is one bed seen from above. Marigold means free, dark indigo means occupied, and stripes mean under maintenance. Counts are also given as text, so the meaning never depends on colour alone.
- **Colours:** deep evergreen `#183b35` for text and navigation, warm marigold `#e8a54b` for the SGL mark and free beds, and a soft warm-white page background `#f8f7f2`. Shared tokens are defined at the top of `styles.css`; the visual refresh adds responsive card surfaces, rounded controls and calmer table styling.
- **Fonts:** Bricolage Grotesque for headings and Atkinson Hyperlegible, a typeface designed for readability, for body text.
- **Accessibility:** skip link, visible keyboard focus, labelled navigation and form fields, table headers, text alternatives for the bed board, and reduced motion when the device asks for it.
- **Responsive:** the layouts stack on phones, and wide tables scroll inside their own box.

---

## Next step

See `docs/roadmap.md`. The public site and dashboard previews now share a more complete visual system. The booking, payments, announcements, help center, and owner management pages still need their interactive screens built on top of the API through `frontend/assets/js/data.js`.
