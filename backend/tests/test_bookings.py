"""Booking requests, approval, move-in, history and double-booking protection."""
import sqlite3
import threading
import time
from datetime import date, timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.database import SessionLocal, begin_write_transaction, engine
from app.models import Booking, RentCharge, Stay, User
from app.services import availability

from .conftest import OWNER, OWNER_PASSWORD, RESIDENT_PASSWORD, find_bed, make_client

TODAY = date.today()


def request_bed(client, bed, move_in=None, move_out=None):
    body = {"branch_id": bed["branch_id"], "bed_id": bed["id"], "move_in": str(move_in or TODAY)}
    if move_out:
        body["move_out"] = str(move_out)
    return client.post("/api/bookings", json=body)


def new_resident(email):
    client = make_client()
    response = client.post("/api/auth/register", json={"name": email, "email": email, "password": RESIDENT_PASSWORD})
    assert response.status_code == 201
    return client


# ---------------------------------------------------------------- the normal flow
def test_full_booking_flow_updates_occupancy(anon, owner, resident3):
    bed = find_bed(anon, 1, "205", "Bed B")
    before = anon.get("/api/branches").json()[0]["counts"]

    booking = request_bed(resident3, bed, TODAY).json()
    assert booking["status"] == "requested"
    assert owner.get("/api/bookings?status=requested").json()[0]["id"] == booking["id"]

    approved = owner.post(f"/api/bookings/{booking['id']}/approve", json={"note": "Welcome"})
    assert approved.status_code == 200 and approved.json()["status"] == "approved"

    stay = owner.post(f"/api/bookings/{booking['id']}/move-in", json={"date": str(TODAY)})
    assert stay.status_code == 201
    after = anon.get("/api/branches").json()[0]["counts"]
    assert after["occupied"] == before["occupied"] + 1
    assert after["vacant"] == before["vacant"] - 1
    assert find_bed(anon, 1, "205", "Bed B")["status"] == "occupied"

    me = resident3.get("/api/auth/me").json()
    assert me["current_stay"]["place"]["room_number"] == "205"
    assert resident3.get(f"/api/bookings/{booking['id']}").json()["status"] == "moved_in"
    # The first month's rent is created at move-in.
    rent = resident3.get("/api/rent").json()
    assert len(rent) == 1 and rent[0]["amount"] == 8500 and rent[0]["status"] == "due"


def test_request_by_room_type_needs_a_bed_on_approval(anon, owner, resident3):
    bed = find_bed(anon, 2, "203", "Bed A")
    body = {"branch_id": bed["branch_id"], "room_type_id": bed["room"]["room_type_id"], "move_in": str(TODAY)}
    booking = resident3.post("/api/bookings", json=body).json()
    assert booking["bed"] is None
    assert owner.post(f"/api/bookings/{booking['id']}/approve").status_code == 400
    wrong_branch_bed = find_bed(anon, 1, "205", "Bed B")
    response = owner.post(f"/api/bookings/{booking['id']}/approve", json={"bed_id": wrong_branch_bed["id"]})
    assert response.status_code == 400
    response = owner.post(f"/api/bookings/{booking['id']}/approve", json={"bed_id": bed["id"]})
    assert response.status_code == 200 and response.json()["bed"]["bed_id"] == bed["id"]


def test_reject_and_cancel(anon, owner, resident3):
    bed = find_bed(anon, 1, "205", "Bed B")
    booking = request_bed(resident3, bed).json()
    rejected = owner.post(f"/api/bookings/{booking['id']}/reject", json={"reason": "Bed reserved for staff"})
    assert rejected.json()["status"] == "rejected"
    assert rejected.json()["decision_note"] == "Bed reserved for staff"
    assert owner.post(f"/api/bookings/{booking['id']}/approve").status_code == 409

    second = request_bed(resident3, bed).json()
    assert resident3.post(f"/api/bookings/{second['id']}/cancel").json()["status"] == "cancelled"
    assert resident3.post(f"/api/bookings/{second['id']}/cancel").status_code == 409
    # History is kept: both requests are still listed.
    assert {b["status"] for b in resident3.get("/api/bookings").json()} == {"rejected", "cancelled"}


def test_one_open_request_per_resident(anon, resident3):
    assert request_bed(resident3, find_bed(anon, 1, "205", "Bed B")).status_code == 201
    assert request_bed(resident3, find_bed(anon, 1, "207", "Bed C")).status_code == 409


@pytest.mark.parametrize(
    "body",
    [
        {"move_in": str(TODAY + timedelta(days=10)), "move_out": str(TODAY + timedelta(days=5))},
        {"move_in": str(TODAY - timedelta(days=1))},
        {"move_in": "not-a-date"},
        {"move_in": str(TODAY), "card_number": "4111111111111111"},
    ],
)
def test_booking_validation(anon, resident3, body):
    bed = find_bed(anon, 1, "205", "Bed B")
    response = resident3.post("/api/bookings", json={"branch_id": bed["branch_id"], "bed_id": bed["id"], **body})
    assert response.status_code == 422


def test_room_change_keeps_history(anon, owner, resident1):
    old_bed = find_bed(anon, 1, "104", "Bed A")
    new_bed = find_bed(anon, 1, "104", "Bed B")
    booking = request_bed(resident1, new_bed).json()
    owner.post(f"/api/bookings/{booking['id']}/approve")
    owner.post(f"/api/bookings/{booking['id']}/move-in")
    stays = resident1.get("/api/stays").json()
    assert len(stays) == 2
    assert {s["place"]["bed_id"]: s["current"] for s in stays} == {new_bed["id"]: True, old_bed["id"]: False}
    assert find_bed(anon, 1, "104", "Bed A")["status"] == "vacant"


# ---------------------------------------------------------------- double booking
def test_second_approval_for_same_bed_and_dates_is_refused(anon, owner, resident3):
    bed = find_bed(anon, 1, "205", "Bed B")
    other = new_resident("other@example.com")
    first = request_bed(resident3, bed, TODAY + timedelta(days=10), TODAY + timedelta(days=40)).json()
    second = request_bed(other, bed, TODAY + timedelta(days=20), TODAY + timedelta(days=50)).json()

    assert owner.post(f"/api/bookings/{first['id']}/approve").status_code == 200
    response = owner.post(f"/api/bookings/{second['id']}/approve")
    assert response.status_code == 409
    assert "already taken" in response.json()["detail"]
    assert owner.get(f"/api/bookings/{second['id']}").json()["status"] == "requested"


def test_non_overlapping_bookings_for_same_bed_can_both_be_approved(anon, owner, resident3):
    bed = find_bed(anon, 1, "205", "Bed B")
    other = new_resident("other@example.com")
    first = request_bed(resident3, bed, TODAY + timedelta(days=10), TODAY + timedelta(days=40)).json()
    second = request_bed(other, bed, TODAY + timedelta(days=40), TODAY + timedelta(days=70)).json()
    assert owner.post(f"/api/bookings/{first['id']}/approve").status_code == 200
    assert owner.post(f"/api/bookings/{second['id']}/approve").status_code == 200


def test_simultaneous_approvals_only_one_wins(anon, resident3, monkeypatch):
    """Two owners' browsers approve two requests for the same bed at the same moment."""
    bed = find_bed(anon, 1, "205", "Bed B")
    other = new_resident("other@example.com")
    ids = [
        request_bed(resident3, bed, TODAY + timedelta(days=5)).json()["id"],
        request_bed(other, bed, TODAY + timedelta(days=6)).json()["id"],
    ]

    # Widen the race window: the overlap check now takes 0.3 s.
    real_check = availability.blocking_bed_ids

    def slow_check(*args, **kwargs):
        time.sleep(0.3)
        return real_check(*args, **kwargs)

    monkeypatch.setattr(availability, "blocking_bed_ids", slow_check)

    clients = [make_client(OWNER, OWNER_PASSWORD) for _ in ids]
    barrier = threading.Barrier(len(ids))
    results = {}

    def approve(client, booking_id):
        barrier.wait()
        results[booking_id] = client.post(f"/api/bookings/{booking_id}/approve").status_code

    threads = [threading.Thread(target=approve, args=pair) for pair in zip(clients, ids)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert sorted(results.values()) == [200, 409]
    statuses = sorted(clients[0].get(f"/api/bookings/{i}").json()["status"] for i in ids)
    assert statuses == ["approved", "requested"]


def test_write_transaction_holds_the_database_write_lock():
    """While an approval is running, no other connection can start writing."""
    db = SessionLocal()
    try:
        begin_write_transaction(db)
        db.execute(text("SELECT 1"))
        other = sqlite3.connect(engine.url.database, timeout=0.1, isolation_level=None)
        with pytest.raises(sqlite3.OperationalError, match="locked"):
            other.execute("BEGIN IMMEDIATE")
        other.close()
    finally:
        db.rollback()
        db.close()


def test_database_trigger_refuses_overlapping_approved_bookings(anon, resident3):
    """Even code that skips the service checks cannot create a double booking."""
    bed = find_bed(anon, 1, "205", "Bed B")
    with SessionLocal() as db:
        user = db.query(User).filter_by(email="resident3@sgl.example").one()
        db.add(Booking(user_id=user.id, branch_id=bed["branch_id"], bed_id=bed["id"],
                       move_in=TODAY + timedelta(days=1), status="approved"))
        db.commit()
        db.add(Booking(user_id=user.id, branch_id=bed["branch_id"], bed_id=bed["id"],
                       move_in=TODAY + timedelta(days=3), move_out=TODAY + timedelta(days=9), status="approved"))
        with pytest.raises(IntegrityError, match="double booking"):
            db.commit()


def test_database_trigger_refuses_overlapping_stays(anon):
    bed = find_bed(anon, 1, "104", "Bed A")  # occupied by an open-ended stay
    with SessionLocal() as db:
        user = db.query(User).filter_by(email="resident3@sgl.example").one()
        with pytest.raises(IntegrityError, match="double booking"):
            db.execute(
                text("INSERT INTO stays (user_id, bed_id, start_date, monthly_rent) VALUES (:u, :b, :d, 8500)"),
                {"u": user.id, "b": bed["id"], "d": str(TODAY + timedelta(days=100))},
            )
            db.commit()


def test_cannot_move_in_twice_or_without_approval(anon, owner, resident3):
    bed = find_bed(anon, 1, "205", "Bed B")
    booking = request_bed(resident3, bed).json()
    assert owner.post(f"/api/bookings/{booking['id']}/move-in").status_code == 409  # not approved yet
    owner.post(f"/api/bookings/{booking['id']}/approve")
    assert owner.post(f"/api/bookings/{booking['id']}/move-in").status_code == 201
    assert owner.post(f"/api/bookings/{booking['id']}/move-in").status_code == 409


def test_database_refuses_two_open_requests_for_one_resident(anon):
    """The one-open-request rule is also a unique index, so even code that skips the check cannot break it."""
    bed = find_bed(anon, 1, "205", "Bed B")
    with SessionLocal() as db:
        user = db.query(User).filter_by(email="resident3@sgl.example").one()
        db.add(Booking(user_id=user.id, branch_id=bed["branch_id"], bed_id=bed["id"], move_in=TODAY))
        db.commit()
        db.add(Booking(user_id=user.id, branch_id=bed["branch_id"], room_type_id=1, move_in=TODAY))
        with pytest.raises(IntegrityError, match="UNIQUE"):
            db.commit()


def test_database_refuses_two_stays_at_once_for_one_resident(anon):
    """One person never has two beds at the same time, even if code skips the move-in service."""
    free_bed = find_bed(anon, 1, "205", "Bed B")
    with SessionLocal() as db:
        user = db.query(User).filter_by(email="resident1@sgl.example").one()  # lives in 104 A, open-ended
        with pytest.raises(IntegrityError, match="overlapping stays"):
            db.execute(
                text("INSERT INTO stays (user_id, bed_id, start_date, monthly_rent) VALUES (:u, :b, :d, 8500)"),
                {"u": user.id, "b": free_bed["id"], "d": str(TODAY + timedelta(days=10))},
            )
            db.commit()


def test_room_change_bills_each_month_once(anon, owner, resident1):
    this_month = f"{TODAY:%Y-%m}"
    before = [c for c in resident1.get("/api/rent").json() if c["period"] == this_month]
    assert len(before) == 1
    booking = request_bed(resident1, find_bed(anon, 1, "104", "Bed B")).json()
    owner.post(f"/api/bookings/{booking['id']}/approve")
    assert owner.post(f"/api/bookings/{booking['id']}/move-in").status_code == 201
    after = [c for c in resident1.get("/api/rent").json() if c["period"] == this_month]
    assert [c["id"] for c in after] == [before[0]["id"]]
    # Generating this month's rent afterwards does not add a second charge for the new room either.
    owner.post("/api/rent/generate", json={"period": this_month})
    assert len([c for c in resident1.get("/api/rent").json() if c["period"] == this_month]) == 1


def test_move_in_ends_a_stay_with_a_planned_later_move_out(anon, owner, resident1):
    """The resident gave notice (move-out in 20 days) but moves to another room today."""
    old_stay = resident1.get("/api/auth/me").json()["current_stay"]
    owner.post(f"/api/stays/{old_stay['id']}/move-out", json={"date": str(TODAY + timedelta(days=20))})
    booking = request_bed(resident1, find_bed(anon, 1, "104", "Bed B")).json()
    owner.post(f"/api/bookings/{booking['id']}/approve")
    assert owner.post(f"/api/bookings/{booking['id']}/move-in").status_code == 201
    stays = {s["id"]: s for s in resident1.get("/api/stays").json()}
    assert stays[old_stay["id"]]["end_date"] == str(TODAY)
    with SessionLocal() as db:
        user = db.query(User).filter_by(email="resident1@sgl.example").one()
        assert db.query(Stay).filter(Stay.user_id == user.id, Stay.end_date.is_(None)).count() == 1


def test_cancelling_an_approved_booking_frees_the_bed(anon, owner, resident3):
    bed = find_bed(anon, 1, "205", "Bed B")
    booking = request_bed(resident3, bed, TODAY + timedelta(days=3)).json()
    owner.post(f"/api/bookings/{booking['id']}/approve")
    other = new_resident("other@example.com")
    assert request_bed(other, bed, TODAY + timedelta(days=5)).status_code == 409
    assert resident3.post(f"/api/bookings/{booking['id']}/cancel").json()["status"] == "cancelled"
    assert request_bed(other, bed, TODAY + timedelta(days=5)).status_code == 201
    # A moved-in booking can no longer be cancelled.
    assert owner.post(f"/api/bookings/{booking['id']}/move-in").status_code == 409


@pytest.mark.parametrize(
    "url",
    ["/api/bookings?status=bogus", "/api/rent?status=late", "/api/rent?period=2026-13",
     "/api/payments?status=done", "/api/support?status=closed"],
)
def test_status_filters_are_checked(owner, url):
    response = owner.get(url)
    assert response.status_code == 422
    assert isinstance(response.json()["detail"], list)


def test_booking_errors_name_the_problem(anon, resident3):
    bed = find_bed(anon, 1, "205", "Bed B")
    other_branch_bed = find_bed(anon, 2, "203", "Bed A")
    wrong_branch = resident3.post("/api/bookings",
                                  json={"branch_id": bed["branch_id"], "bed_id": other_branch_bed["id"], "move_in": str(TODAY)})
    assert wrong_branch.status_code == 400 and "branch" in wrong_branch.json()["detail"]
    no_branch = resident3.post("/api/bookings", json={"branch_id": 99, "bed_id": bed["id"], "move_in": str(TODAY)})
    assert no_branch.status_code == 404
    nothing = resident3.post("/api/bookings", json={"branch_id": bed["branch_id"], "move_in": str(TODAY)})
    assert nothing.status_code == 422
