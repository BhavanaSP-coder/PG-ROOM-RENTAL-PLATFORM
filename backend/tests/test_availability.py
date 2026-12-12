"""Bed status, availability counts and what may be shown as bookable."""
from datetime import date, timedelta

from .conftest import find_bed


def bookable_ids(client, branch_id, move_in, move_out=None, room_type_id=None):
    params = {"branch_id": branch_id, "move_in": str(move_in)}
    if move_out:
        params["move_out"] = str(move_out)
    if room_type_id:
        params["room_type_id"] = room_type_id
    response = client.get("/api/availability", params=params)
    assert response.status_code == 200, response.text
    return {b["bed_id"] for b in response.json()["beds"]}


def test_counts_match_the_starter_sample_data(anon):
    b1, b2 = anon.get("/api/branches").json()
    assert b1["counts"] == {"rooms": 19, "beds": 40, "vacant": 6, "occupied": 31, "maintenance": 3, "occupancy_percent": 78}
    assert b2["counts"] == {"rooms": 14, "beds": 30, "vacant": 3, "occupied": 25, "maintenance": 2, "occupancy_percent": 83}


def test_exactly_two_branches_and_no_way_to_add_one(anon, owner):
    assert len(anon.get("/api/branches").json()) == 2
    assert owner.post("/api/branches", json={"name": "Branch 3"}).status_code == 405


def test_only_vacant_beds_are_bookable_today(anon):
    branches = anon.get("/api/branches").json()
    for branch in branches:
        vacant = {bed["id"] for room in branch["rooms"] for bed in room["beds"] if bed["status"] == "vacant"}
        assert bookable_ids(anon, branch["id"], date.today()) == vacant


def test_maintenance_and_occupied_beds_are_never_bookable(anon):
    maintenance = find_bed(anon, 1, "107", "Bed A")
    occupied = find_bed(anon, 1, "104", "Bed A")
    assert maintenance["status"] == "maintenance"
    assert occupied["status"] == "occupied"
    far = date.today() + timedelta(days=365)
    ids = bookable_ids(anon, maintenance["branch_id"], far, far + timedelta(days=30))
    assert maintenance["id"] not in ids
    # Current residents have open-ended stays, so their beds stay unavailable in the future too.
    assert occupied["id"] not in ids


def test_room_type_filter(anon):
    bed = find_bed(anon, 1, "102", "Bed A")  # single room
    ids = bookable_ids(anon, bed["branch_id"], date.today(), room_type_id=bed["room"]["room_type_id"])
    assert ids == {bed["id"]}


def test_approved_future_booking_blocks_only_overlapping_dates(anon, owner, resident3):
    bed = find_bed(anon, 1, "205", "Bed B")
    start = date.today() + timedelta(days=30)
    end = start + timedelta(days=60)
    booking = resident3.post(
        "/api/bookings",
        json={"branch_id": bed["branch_id"], "bed_id": bed["id"], "move_in": str(start), "move_out": str(end)},
    ).json()
    # A request alone does not block the bed.
    assert bed["id"] in bookable_ids(anon, bed["branch_id"], start, end)
    assert owner.post(f"/api/bookings/{booking['id']}/approve").status_code == 200

    assert bed["id"] not in bookable_ids(anon, bed["branch_id"], start, end)
    assert bed["id"] not in bookable_ids(anon, bed["branch_id"], start - timedelta(days=5))  # open-ended overlaps
    assert bed["id"] not in bookable_ids(anon, bed["branch_id"], end - timedelta(days=1), end + timedelta(days=10))
    # Before and after the booking the bed is free (ranges are [move_in, move_out)).
    assert bed["id"] in bookable_ids(anon, bed["branch_id"], date.today(), start)
    assert bed["id"] in bookable_ids(anon, bed["branch_id"], end, end + timedelta(days=30))
    # Today it is still shown as free, because the booking starts later.
    assert find_bed(anon, 1, "205", "Bed B")["status"] == "vacant"


def test_booking_request_for_unavailable_bed_is_refused(anon, resident3):
    for room, label in (("104", "Bed A"), ("107", "Bed A")):
        bed = find_bed(anon, 1, room, label)
        response = resident3.post(
            "/api/bookings", json={"branch_id": bed["branch_id"], "bed_id": bed["id"], "move_in": str(date.today())}
        )
        assert response.status_code == 409, room


def test_cannot_put_occupied_room_under_maintenance(anon, owner):
    occupied_room = find_bed(anon, 1, "104", "Bed A")["room"]
    response = owner.patch(f"/api/rooms/{occupied_room['id']}", json={"under_maintenance": True})
    assert response.status_code == 409


def test_maintenance_toggle_changes_status_and_availability(anon, owner):
    bed = find_bed(anon, 1, "102", "Bed A")
    assert owner.patch(f"/api/rooms/{bed['room']['id']}", json={"under_maintenance": True}).status_code == 200
    assert find_bed(anon, 1, "102", "Bed A")["status"] == "maintenance"
    assert bed["id"] not in bookable_ids(anon, bed["branch_id"], date.today())
    owner.patch(f"/api/rooms/{bed['room']['id']}", json={"under_maintenance": False})
    assert find_bed(anon, 1, "102", "Bed A")["status"] == "vacant"


def test_move_out_frees_the_bed(anon, owner):
    bed = find_bed(anon, 1, "104", "Bed A")
    stay = next(s for s in owner.get("/api/stays?current_only=true").json() if s["place"]["bed_id"] == bed["id"])
    response = owner.post(f"/api/stays/{stay['id']}/move-out", json={"date": str(date.today())})
    assert response.status_code == 200
    assert find_bed(anon, 1, "104", "Bed A")["status"] == "vacant"
    assert bed["id"] in bookable_ids(anon, bed["branch_id"], date.today())
    # The stay is kept as history.
    history = owner.get("/api/stays").json()
    assert any(s["id"] == stay["id"] and s["end_date"] == str(date.today()) for s in history)
    # Moving out twice is refused.
    assert owner.post(f"/api/stays/{stay['id']}/move-out").status_code == 409


def test_owner_can_edit_branch_rooms_and_prices(anon, owner):
    response = owner.patch("/api/branches/1", json={"name": "Koramangala", "amenities": ["Wi-Fi", "Gym"]})
    assert response.status_code == 200
    assert anon.get("/api/branches").json()[0]["name"] == "Koramangala"
    assert anon.get("/api/branches").json()[0]["amenities"] == ["Wi-Fi", "Gym"]

    assert owner.patch("/api/room-types/1", json={"monthly_rent": 12000}).json()["monthly_rent"] == 12000
    room = owner.post("/api/rooms", json={"branch_id": 1, "room_type_id": 2, "number": "301", "floor": 3})
    assert room.status_code == 201
    assert [b["status"] for b in room.json()["beds"]] == ["vacant", "vacant"]
    assert owner.post("/api/rooms", json={"branch_id": 1, "room_type_id": 2, "number": "301", "floor": 3}).status_code == 409
    # A room type from the other branch is refused.
    assert owner.post("/api/rooms", json={"branch_id": 1, "room_type_id": 4, "number": "302", "floor": 3}).status_code == 400


def test_compare_endpoint(anon):
    b1, b2 = anon.get("/api/branches/compare").json()
    assert b1["rent_from"] == 7000 and b2["rent_from"] == 6500
    assert b1["has_ac"] is False and b2["has_ac"] is True
    assert sum(rt["free_beds"] for rt in b1["room_types"]) == b1["counts"]["vacant"]
    assert "Small gym" in b2["facilities"]


def test_availability_validation(anon):
    bad_range = anon.get("/api/availability", params={"branch_id": 1, "move_in": "2099-01-10", "move_out": "2099-01-05"})
    assert bad_range.status_code == 422
    assert anon.get("/api/availability", params={"branch_id": 99}).status_code == 404
    assert anon.get("/api/availability").status_code == 422  # branch_id is required


def test_availability_room_type_must_belong_to_the_branch(anon):
    b1, b2 = anon.get("/api/branches").json()
    other_type = b2["room_types"][0]["id"]
    assert anon.get("/api/availability", params={"branch_id": b1["id"], "room_type_id": other_type}).status_code == 404


def test_rooms_can_have_at_most_twelve_beds(owner, anon):
    room = find_bed(anon, 1, "102", "Bed A")["room"]
    codes = [owner.post(f"/api/rooms/{room['id']}/beds").status_code for _ in range(12)]
    assert codes == [201] * 11 + [409]
    assert len(find_bed(anon, 1, "102", "Bed A")["room"]["beds"]) == 12


def test_refused_maintenance_changes_nothing_else(owner, anon):
    room = find_bed(anon, 1, "104", "Bed A")["room"]  # someone lives here
    response = owner.patch(f"/api/rooms/{room['id']}", json={"floor": 7, "under_maintenance": True})
    assert response.status_code == 409
    assert find_bed(anon, 1, "104", "Bed A")["room"]["floor"] == room["floor"]


def test_room_for_unknown_branch_is_404(owner):
    assert owner.post("/api/rooms", json={"branch_id": 99, "room_type_id": 1, "number": "1", "floor": 1}).status_code == 404


def test_owner_edits_facilities_and_house_rules(owner, anon):
    response = owner.patch("/api/branches/2", json={"facilities": ["Gym", "Library"], "house_rules": ["Quiet after 10 pm"]})
    assert response.status_code == 200
    compare = anon.get("/api/branches/compare").json()[1]
    assert compare["facilities"] == ["Gym", "Library"] and compare["house_rules"] == ["Quiet after 10 pm"]
    assert owner.patch("/api/branches/2", json={"facilities": [""]}).status_code == 422
    assert owner.patch("/api/branches/2", json={"phone": "123"}).status_code == 422
    assert owner.patch("/api/branches/9", json={"name": "X"}).status_code == 404
