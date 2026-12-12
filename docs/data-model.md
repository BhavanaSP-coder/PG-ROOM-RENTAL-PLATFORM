# Data model

The database tables, as built in `backend/app/models/__init__.py`.
They are created, and upgraded when this code changes, by `backend/app/migrations.py`,
which runs every time the server starts and in `python -m app.seed` (see the main README).
Names are written as they appear in SQL (`snake_case`).

## Tables

| Table | Main columns | Notes |
|---|---|---|
| `branches` | id, name, address, summary, meals, facilities, house_rules | Always exactly two rows. The owner can edit them but not add or delete them. |
| `branch_amenities` | id, branch_id, name | Wi-Fi, laundry, power backup and so on |
| `room_types` | id, branch_id, label, beds_per_room, monthly_rent, deposit, has_ac | For example "Double sharing" at ₹8,500 |
| `rooms` | id, branch_id, room_type_id, number, floor, under_maintenance | Room numbers are unique within a branch |
| `beds` | id, room_id, label | "Bed A", "Bed B" and so on. Status is **worked out**, not stored (see below). |
| `users` | id, name, email, phone, password_hash, role, created_at | `role` is `owner` or `resident`. Only a bcrypt **hash** is stored (`!` = cannot sign in, used for sample residents). |
| `user_sessions` | id, user_id, token_hash, created_at, expires_at | One row per signed-in browser. Only an HMAC of the cookie value is stored. Signing out deletes the row. |
| `bookings` | id, user_id, branch_id, room_type_id, bed_id, move_in, move_out, status, note, decision_note, created_at, decided_at | `status`: requested, approved, rejected, cancelled, moved_in or completed. `bed_id` may be empty while requested (room-type preference only); an approved booking always has a bed. Empty `move_out` = open-ended. At most one `requested` or `approved` booking per resident (unique index `uq_one_open_booking_per_resident`). |
| `stays` | id, user_id, bed_id, booking_id, start_date, end_date, monthly_rent | One row per stay. A room change ends one stay and starts another, so history is never overwritten. Empty `end_date` = still living there. A resident's stays never overlap. |
| `rent_charges` | id, user_id, stay_id, period, amount, due_date, paid_at | Rent owed for one month (`period` = `YYYY-MM`). One charge per resident per month: after a room change that month is billed once (at the first room's rent). Unique per (stay, period). Status (due, overdue, paid) is worked out. |
| `payments` | id, user_id, rent_charge_id, amount, status, provider, provider_order_id, provider_payment_id, failure_reason, created_at, verified_at | One payment attempt. `status`: pending, success or failed. `provider`: mock or cash. **No card details are ever stored.** |
| `announcements` | id, title, body, branch_id, created_by, created_at | `branch_id` empty means both branches |
| `support_requests` | id, user_id, branch_id, topic, message, photo_path, status, created_at, updated_at | `status`: open, in_progress or resolved. New photos live in private filesystem storage; legacy database photos remain readable. |
| `support_replies` | id, request_id, author_id, message, created_at | Replies from the owner, and follow-ups from the resident |
| `schema_version` | id, version, updated_at | One row: the newest upgrade step from `migrations.py` this database has had |
| `maintenance_requests` | id, user_id, branch_id, topic, description, photo_path, priority, status | Repair requests; new photos are stored as private files. |
| `login_failures` | id, bucket_hash, created_at | HMAC-keyed failed sign-in buckets; records older than the throttle window are removed. |
| `outbound_deliveries` | id, notification_id, channel, recipient, status, attempts, next_attempt_at, delivered_at | Durable email/SMS outbox with retry scheduling. Password reset email jobs have no in-app notification. |

## How a bed's status is decided

1. Its room is under maintenance, so the bed is **under maintenance**.
2. Otherwise, if a current stay or an approved booking covers today, the bed is **occupied**.
3. Otherwise, the bed is **free**.

Because the status is calculated from bookings and stays, it can never disagree with them
(`backend/app/services/availability.py`).

A bed is **bookable** for some dates only if its room is not under maintenance and no stay
or approved booking overlaps those dates. Date ranges are half-open: a stay ending on the
10th and another starting on the 10th do not overlap.

## Preventing double booking

Two layers, tested in `backend/tests/test_bookings.py` and `backend/tests/test_concurrency.py`:

1. **Transaction.** Booking requests, approvals, rejections, cancellations, move-ins,
   move-outs and putting a room under maintenance run in one database transaction that
   first takes the write lock (`BEGIN IMMEDIATE` on SQLite; `SELECT ... FOR UPDATE` on the
   bed and room rows elsewhere), then checks again: no other approved booking or stay
   overlaps the same bed and dates, the booking is still in the right status, the resident
   has no other open request. If two such requests arrive at the same moment, they run one
   after the other and the second one fails with 409. (On SQLite every request that
   changes data takes the write lock first, so ordinary parallel writes wait instead of
   failing.)
2. **Database rules.** Even if some future code skips the services:
   - SQLite triggers on `bookings` and `stays` refuse any insert or update that would leave
     two approved bookings or stays overlapping on one bed, or two overlapping stays for
     one resident.
   - The unique index `uq_one_open_booking_per_resident` (SQLite and PostgreSQL) refuses a
     second `requested`/`approved` booking for the same resident.

   On PostgreSQL the trigger rules would be exclusion constraints on (bed, date range) and
   (resident, date range); they are not set up yet, and PostgreSQL is not tested.

## Relationships

```mermaid
erDiagram
    branches ||--o{ room_types : has
    branches ||--o{ rooms : has
    branches ||--o{ branch_amenities : has
    rooms ||--o{ beds : has
    room_types ||--o{ rooms : "type of"
    users ||--o{ bookings : makes
    beds ||--o{ bookings : "asked for"
    users ||--o{ stays : has
    beds ||--o{ stays : "used in"
    users ||--o{ rent_charges : owes
    stays ||--o{ rent_charges : "billed as"
    rent_charges ||--o{ payments : "paid by"
    users ||--o{ user_sessions : "signed in as"
    branches ||--o{ announcements : "shown at"
    users ||--o{ support_requests : sends
    support_requests ||--o{ support_replies : gets
```
