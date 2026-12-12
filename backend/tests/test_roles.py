"""Role checks on the server, and residents never seeing each other's data."""
import pytest

from .conftest import RESIDENT2, find_bed

OWNER_ONLY = [
    ("get", "/api/residents", None),
    ("get", "/api/residents/2", None),
    ("patch", "/api/branches/1", {"name": "Hacked"}),
    ("post", "/api/room-types?branch_id=1", {"key": "x", "label": "X", "beds_per_room": 1, "monthly_rent": 1, "deposit": 0}),
    ("patch", "/api/room-types/1", {"monthly_rent": 1}),
    ("post", "/api/rooms", {"branch_id": 1, "room_type_id": 1, "number": "999", "floor": 9}),
    ("patch", "/api/rooms/1", {"under_maintenance": True}),
    ("post", "/api/rooms/1/beds", None),
    ("post", "/api/bookings/1/approve", None),
    ("post", "/api/bookings/1/reject", None),
    ("post", "/api/bookings/1/move-in", None),
    ("post", "/api/stays/1/move-out", None),
    ("post", "/api/rent/generate", {"period": "2026-11"}),
    ("post", "/api/rent/1/record-cash", None),
    ("post", "/api/announcements", {"title": "Hi", "body": "Hello"}),
    ("patch", "/api/announcements/1", {"title": "Changed"}),
    ("delete", "/api/announcements/1", None),
    ("patch", "/api/support/1", {"status": "resolved"}),
]


@pytest.mark.parametrize(("method", "url", "body"), OWNER_ONLY)
def test_resident_cannot_use_owner_endpoints(resident1, method, url, body):
    kwargs = {"json": body} if body is not None else {}
    response = getattr(resident1, method)(url, **kwargs)
    assert response.status_code == 403, (url, response.text)


@pytest.mark.parametrize(("method", "url", "body"), OWNER_ONLY)
def test_signed_out_user_cannot_use_owner_endpoints(anon, method, url, body):
    kwargs = {"json": body} if body is not None else {}
    assert getattr(anon, method)(url, **kwargs).status_code == 401


SIGNED_IN_ONLY = [
    ("get", "/api/auth/me"),
    ("post", "/api/auth/change-password"),
    ("get", "/api/bookings"),
    ("get", "/api/bookings/1"),
    ("post", "/api/bookings"),
    ("post", "/api/bookings/1/cancel"),
    ("get", "/api/stays"),
    ("get", "/api/rent"),
    ("get", "/api/payments"),
    ("get", "/api/payments/1"),
    ("post", "/api/payments/checkout"),
    ("post", "/api/payments/1/mock-complete"),
    ("get", "/api/announcements"),
    ("get", "/api/support"),
    ("get", "/api/support/1"),
    ("post", "/api/support"),
    ("post", "/api/support/1/replies"),
]


@pytest.mark.parametrize(("method", "url"), SIGNED_IN_ONLY)
def test_signed_out_user_gets_401_from_private_endpoints(anon, method, url):
    assert getattr(anon, method)(url).status_code == 401, url


def test_owner_cannot_use_resident_only_endpoints(owner):
    assert owner.post("/api/payments/checkout", json={"rent_charge_id": 1}).status_code == 403
    assert owner.post("/api/payments/1/mock-complete", json={"outcome": "success"}).status_code == 403
    assert owner.post("/api/support", json={"topic": "x", "message": "y"}).status_code == 403
    booking = {"branch_id": 1, "room_type_id": 1, "move_in": "2099-01-01"}
    assert owner.post("/api/bookings", json=booking).status_code == 403


def test_public_branch_data_has_no_personal_details(anon):
    text = anon.get("/api/branches").text + anon.get("/api/rooms").text + anon.get("/api/branches/compare").text
    text += anon.get("/api/availability", params={"branch_id": 1}).text + anon.get("/api/branches/1").text
    for private in ("@sgl.example", "Asha", "Sample Resident", "password"):
        assert private not in text


def test_resident_sees_only_own_records(resident1, resident2):
    own_ids = {r["user"]["id"] for r in resident1.get("/api/rent").json()}
    assert len(own_ids) == 1
    for url in ("/api/stays", "/api/payments", "/api/bookings", "/api/support"):
        items = resident1.get(url).json()
        user_ids = {i["user"]["id"] if "user" in i else i["user_id"] for i in items}
        assert user_ids <= own_ids, url


def test_resident_cannot_open_another_residents_items(resident1, resident2):
    other_charge = resident2.get("/api/rent").json()[0]
    other_payment = resident2.get("/api/payments").json()[0]
    asha_request = resident1.get("/api/support").json()[0]

    assert resident1.get(f"/api/payments/{other_payment['id']}").status_code == 404
    assert resident1.post("/api/payments/checkout", json={"rent_charge_id": other_charge["id"]}).status_code == 404
    assert resident2.get(f"/api/support/{asha_request['id']}").status_code == 404
    reply = resident2.post(f"/api/support/{asha_request['id']}/replies", json={"message": "hi"})
    assert reply.status_code == 404


def test_resident_cannot_see_or_cancel_others_bookings(resident3, resident2, anon):
    bed = find_bed(anon, 1, "205", "Bed B")
    booking = resident3.post(
        "/api/bookings", json={"branch_id": bed["branch_id"], "bed_id": bed["id"], "move_in": "2099-01-01"}
    ).json()
    assert resident2.get(f"/api/bookings/{booking['id']}").status_code == 404
    assert resident2.post(f"/api/bookings/{booking['id']}/cancel").status_code == 404
    assert all(b["user"]["email"] == RESIDENT2 for b in resident2.get("/api/bookings").json())


def test_owner_sees_everything(owner):
    assert len(owner.get("/api/residents").json()) > 50
    assert len(owner.get("/api/rent").json()) > 100
    assert owner.get("/api/support").json()


def test_resident_filters_never_widen_what_they_see(resident1, owner):
    """Query parameters cannot be used by a resident to reach other people's data."""
    branch2 = owner.get("/api/branches").json()[1]["id"]
    for url in (f"/api/stays?branch_id={branch2}", f"/api/rent?branch_id={branch2}",
                f"/api/bookings?branch_id={branch2}", f"/api/support?branch_id={branch2}"):
        assert resident1.get(url).json() == [], url
    # Asking for Branch 2's notices still gives only Branch 1's and the shared ones.
    titles = {a["title"] for a in resident1.get(f"/api/announcements?branch_id={branch2}").json()}
    assert "Gym timings" not in titles


def test_resident_cannot_act_on_another_residents_items(resident1, resident2, owner):
    asha_request = resident1.get("/api/support").json()[0]
    ravi_charge = next(c for c in resident2.get("/api/rent").json() if c["status"] != "paid")
    ravi_payment = resident2.post("/api/payments/checkout", json={"rent_charge_id": ravi_charge["id"]}).json()
    # Every answer is 404, exactly as for something that does not exist.
    assert resident1.post(f"/api/payments/{ravi_payment['id']}/mock-complete", json={"outcome": "success"}).status_code == 404
    assert resident1.get(f"/api/payments/{ravi_payment['id']}").status_code == 404
    assert resident2.get(f"/api/support/{asha_request['id']}").status_code == 404
    assert resident1.get("/api/payments/999999").status_code == 404
    # Ravi's payment is untouched.
    assert owner.get(f"/api/payments/{ravi_payment['id']}").json()["status"] == "pending"


def test_resident_answers_contain_only_their_own_personal_details(resident1):
    text = "".join(resident1.get(url).text for url in
                   ("/api/auth/me", "/api/stays", "/api/rent", "/api/payments", "/api/bookings", "/api/support"))
    assert "resident1@sgl.example" in text or "Asha" in text
    for other in ("resident2@sgl.example", "Ravi", "Sample Resident", "Meera", "password_hash", "token"):
        assert other not in text, other


def test_owner_cannot_be_registered_or_promoted(anon, resident1):
    assert anon.post("/api/auth/register",
                     json={"name": "X", "email": "x@example.com", "password": "longenough1", "role": "owner"}).status_code == 422
    # There is no endpoint that changes a role.
    assert resident1.patch("/api/auth/me", json={"role": "owner"}).status_code == 405
    assert resident1.get("/api/residents").status_code == 403
