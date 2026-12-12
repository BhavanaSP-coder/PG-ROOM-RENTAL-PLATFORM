"""Requests that arrive at the same moment: double bookings, double payments and plain parallel writes.

Each test releases several requests at once (conftest.at_the_same_time) and checks
that exactly the right number succeed and the database is left consistent.
"""
import time
from datetime import date, timedelta

from sqlalchemy import func, select

from app.database import SessionLocal
from app.models import Booking, Payment, RentCharge, Stay, User
from app.services import availability

from .conftest import (
    OWNER,
    OWNER_PASSWORD,
    RESIDENT3,
    RESIDENT_PASSWORD,
    at_the_same_time,
    find_bed,
    make_client,
    register,
)

TODAY = date.today()


def owners(count):
    return [make_client(OWNER, OWNER_PASSWORD) for _ in range(count)]


def slow_overlap_check(monkeypatch, seconds=0.2):
    """Make the overlap check slow, so simultaneous requests really overlap in time."""
    real = availability.blocking_bed_ids

    def slow(*args, **kwargs):
        time.sleep(seconds)
        return real(*args, **kwargs)

    monkeypatch.setattr(availability, "blocking_bed_ids", slow)


def request_body(bed, move_in=TODAY, move_out=None):
    body = {"branch_id": bed["branch_id"], "bed_id": bed["id"], "move_in": str(move_in)}
    if move_out:
        body["move_out"] = str(move_out)
    return body


# ---------------------------------------------------------------- bookings
def test_one_resident_sending_many_requests_at_once_gets_one(anon, monkeypatch):
    slow_overlap_check(monkeypatch)
    beds = [find_bed(anon, 1, room, label) for room, label in (("102", "Bed A"), ("104", "Bed B"), ("205", "Bed B"), ("207", "Bed C"))]
    clients = [make_client(RESIDENT3, RESIDENT_PASSWORD) for _ in beds]
    codes = at_the_same_time(*[lambda c=c, b=b: c.post("/api/bookings", json=request_body(b)).status_code
                               for c, b in zip(clients, beds)])
    assert sorted(codes) == [201, 409, 409, 409]
    with SessionLocal() as db:
        user_id = db.scalar(select(User.id).where(User.email == RESIDENT3))
        open_count = db.scalar(
            select(func.count()).select_from(Booking)
            .where(Booking.user_id == user_id, Booking.status.in_(("requested", "approved")))
        )
    assert open_count == 1


def test_five_approvals_for_one_bed_at_once_only_one_wins(anon, monkeypatch):
    bed = find_bed(anon, 1, "205", "Bed B")
    ids = [
        register(f"applicant{i}@example.com").post("/api/bookings", json=request_body(bed, TODAY + timedelta(days=i + 1))).json()["id"]
        for i in range(5)
    ]
    slow_overlap_check(monkeypatch)
    clients = owners(len(ids))
    codes = at_the_same_time(*[lambda c=c, i=i: c.post(f"/api/bookings/{i}/approve").status_code
                               for c, i in zip(clients, ids)])
    assert sorted(codes) == [200, 409, 409, 409, 409]
    statuses = [clients[0].get(f"/api/bookings/{i}").json()["status"] for i in ids]
    assert statuses.count("approved") == 1 and statuses.count("requested") == 4


def test_room_type_requests_given_the_same_bed_at_once(anon, monkeypatch):
    bed = find_bed(anon, 2, "203", "Bed A")
    body = {"branch_id": bed["branch_id"], "room_type_id": bed["room"]["room_type_id"], "move_in": str(TODAY)}
    ids = [register(f"rt{i}@example.com").post("/api/bookings", json=body).json()["id"] for i in range(3)]
    slow_overlap_check(monkeypatch)
    clients = owners(len(ids))
    codes = at_the_same_time(*[lambda c=c, i=i: c.post(f"/api/bookings/{i}/approve", json={"bed_id": bed["id"]}).status_code
                               for c, i in zip(clients, ids)])
    assert sorted(codes) == [200, 409, 409]
    with SessionLocal() as db:
        approved = db.scalars(select(Booking).where(Booking.bed_id == bed["id"], Booking.status == "approved")).all()
    assert len(approved) == 1


def test_approve_and_cancel_at_the_same_time_stay_consistent(anon, owner, resident3, monkeypatch):
    """Whichever runs first, the cancellation is never lost: the booking ends cancelled and the bed free."""
    slow_overlap_check(monkeypatch, 0.1)
    bed = find_bed(anon, 1, "205", "Bed B")
    for _ in range(3):
        booking = resident3.post("/api/bookings", json=request_body(bed)).json()
        approve, cancel = at_the_same_time(
            lambda: owner.post(f"/api/bookings/{booking['id']}/approve"),
            lambda: resident3.post(f"/api/bookings/{booking['id']}/cancel"),
        )
        # Approve first: approved, then cancelled (allowed before move-in). Cancel first: approval refused.
        assert approve.status_code in (200, 409) and cancel.status_code == 200
        assert owner.get(f"/api/bookings/{booking['id']}").json()["status"] == "cancelled"
        free = anon.get("/api/availability", params={"branch_id": bed["branch_id"], "move_in": str(TODAY)}).json()
        assert bed["id"] in {b["bed_id"] for b in free["beds"]}


def test_approve_and_reject_at_the_same_time_leave_one_answer(anon, resident3, monkeypatch):
    slow_overlap_check(monkeypatch, 0.1)
    bed = find_bed(anon, 1, "205", "Bed B")
    booking = resident3.post("/api/bookings", json=request_body(bed)).json()
    first, second = owners(2)
    approve, reject = at_the_same_time(
        lambda: first.post(f"/api/bookings/{booking['id']}/approve"),
        lambda: second.post(f"/api/bookings/{booking['id']}/reject", json={"reason": "Full"}),
    )
    assert sorted([approve.status_code, reject.status_code]) == [200, 409]
    final = first.get(f"/api/bookings/{booking['id']}").json()["status"]
    assert final == ("approved" if approve.status_code == 200 else "rejected")


def test_maintenance_and_approval_at_the_same_time(anon, resident3, monkeypatch):
    bed = find_bed(anon, 1, "102", "Bed A")
    booking = resident3.post("/api/bookings", json=request_body(bed)).json()
    slow_overlap_check(monkeypatch)
    first, second = owners(2)
    approve, maintenance = at_the_same_time(
        lambda: first.post(f"/api/bookings/{booking['id']}/approve"),
        lambda: second.patch(f"/api/rooms/{bed['room']['id']}", json={"under_maintenance": True}),
    )
    assert sorted([approve.status_code, maintenance.status_code]) == [200, 409]
    status = first.get(f"/api/bookings/{booking['id']}").json()["status"]
    room_closed = find_bed(anon, 1, "102", "Bed A")["status"] == "maintenance"
    # Never an approved booking in a room under maintenance.
    assert (status, room_closed) in {("approved", False), ("requested", True)}


def test_move_in_recorded_twice_at_once_makes_one_stay(anon, owner, resident3):
    bed = find_bed(anon, 1, "205", "Bed B")
    booking = resident3.post("/api/bookings", json=request_body(bed)).json()
    owner.post(f"/api/bookings/{booking['id']}/approve")
    clients = owners(3)
    codes = at_the_same_time(*[lambda c=c: c.post(f"/api/bookings/{booking['id']}/move-in").status_code for c in clients])
    assert sorted(codes) == [201, 409, 409]
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(Stay).where(Stay.booking_id == booking["id"])) == 1


def test_move_out_recorded_twice_at_once(owner):
    stay = owner.get("/api/stays?current_only=true").json()[0]
    clients = owners(2)
    codes = at_the_same_time(*[lambda c=c: c.post(f"/api/stays/{stay['id']}/move-out").status_code for c in clients])
    assert sorted(codes) == [200, 409]


# ---------------------------------------------------------------- payments
def due_charge(client):
    return next(c for c in client.get("/api/rent").json() if c["status"] in ("due", "overdue"))


def test_parallel_successful_payments_for_one_rent_charge_pay_it_once(resident1):
    charge = due_charge(resident1)
    payment_ids = [resident1.post("/api/payments/checkout", json={"rent_charge_id": charge["id"]}).json()["id"]
                   for _ in range(4)]
    results = at_the_same_time(*[
        lambda p=p: resident1.post(f"/api/payments/{p}/mock-complete", json={"outcome": "success"}).json()
        for p in payment_ids
    ])
    assert sorted(r["status"] for r in results) == ["failed", "failed", "failed", "success"]
    assert all("already paid" in r["failure_reason"] for r in results if r["status"] == "failed")
    with SessionLocal() as db:
        successes = db.scalar(
            select(func.count()).select_from(Payment)
            .where(Payment.rent_charge_id == charge["id"], Payment.status == "success")
        )
        assert successes == 1
        assert db.get(RentCharge, charge["id"]).paid_at is not None


def test_same_payment_completed_twice_at_once(resident1):
    charge = due_charge(resident1)
    payment = resident1.post("/api/payments/checkout", json={"rent_charge_id": charge["id"]}).json()
    codes = at_the_same_time(*[
        lambda outcome=outcome: resident1.post(
            f"/api/payments/{payment['id']}/mock-complete", json={"outcome": outcome}
        ).status_code
        for outcome in ("success", "failure")
    ])
    assert sorted(codes) == [200, 409]
    assert resident1.get(f"/api/payments/{payment['id']}").json()["status"] in ("success", "failed")


def test_cash_and_mock_payment_at_once_pay_rent_once(resident1, owner):
    charge = due_charge(resident1)
    payment = resident1.post("/api/payments/checkout", json={"rent_charge_id": charge["id"]}).json()
    cash, mock = at_the_same_time(
        lambda: owner.post(f"/api/rent/{charge['id']}/record-cash"),
        lambda: resident1.post(f"/api/payments/{payment['id']}/mock-complete", json={"outcome": "success"}),
    )
    paid = [p for p in owner.get("/api/payments?status=success").json() if p["rent_charge_id"] == charge["id"]]
    assert len(paid) == 1
    assert (cash.status_code == 201) != (mock.json().get("status") == "success")


def test_rent_generated_twice_at_once_creates_each_charge_once(owner):
    index = TODAY.year * 12 + TODAY.month  # next month
    period = f"{index // 12:04d}-{index % 12 + 1:02d}"
    clients = owners(3)
    results = at_the_same_time(*[lambda c=c: c.post("/api/rent/generate", json={"period": period}) for c in clients])
    assert [r.status_code for r in results] == [200, 200, 200]
    current_stays = len(owner.get("/api/stays?current_only=true").json())
    assert sum(r.json()["created"] for r in results) == current_stays
    assert len(owner.get(f"/api/rent?period={period}").json()) == current_stays


# ---------------------------------------------------------------- ordinary writes must not fail
def test_parallel_writes_by_different_people_all_succeed(resident1, resident2, owner):
    """Before write requests took the lock up front, these failed with "database is locked" (500)."""
    calls = []
    for client in (resident1, resident2) * 3:
        calls.append(lambda c=client: c.post("/api/support", json={"topic": "Fan", "message": "Noisy fan"}).status_code)
    calls.append(lambda: owner.post("/api/announcements", json={"title": "Hello", "body": "Hi all"}).status_code)
    calls.append(lambda: make_client().post("/api/auth/login", json={"email": OWNER, "password": OWNER_PASSWORD}).status_code)
    assert at_the_same_time(*calls) == [201] * 6 + [201, 200]


def test_same_email_registered_twice_at_once(anon):
    body = {"name": "Twin", "email": "twin@example.com", "password": "longenough1"}
    clients = [make_client() for _ in range(3)]
    codes = at_the_same_time(*[lambda c=c: c.post("/api/auth/register", json=body).status_code for c in clients])
    assert sorted(codes) == [201, 409, 409]
