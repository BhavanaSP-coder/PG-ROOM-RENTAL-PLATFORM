"""Announcements per branch and the help center."""


def titles(client):
    return {a["title"] for a in client.get("/api/announcements").json()}


def test_residents_see_only_their_branch_and_shared_notices(resident1, resident2, resident3):
    assert titles(resident1) == {"Water tank cleaning on Sunday", "New washing machine"}
    assert titles(resident2) == {"Water tank cleaning on Sunday", "Gym timings"}
    assert titles(resident3) == {"Water tank cleaning on Sunday"}  # no room yet


def test_owner_posts_to_one_branch_or_both(owner, resident1, resident2):
    branch2 = owner.get("/api/branches").json()[1]["id"]
    one = owner.post("/api/announcements", json={"title": "Branch 2 only", "body": "Hi", "branch_id": branch2})
    both = owner.post("/api/announcements", json={"title": "Everyone", "body": "Hello"})
    assert one.status_code == both.status_code == 201
    assert both.json()["audience"] == "Both branches"
    assert "Branch 2 only" not in titles(resident1) and "Everyone" in titles(resident1)
    assert {"Branch 2 only", "Everyone"} <= titles(resident2)
    assert owner.delete(f"/api/announcements/{one.json()['id']}").status_code == 204
    assert "Branch 2 only" not in titles(resident2)


def test_announcement_validation(owner, anon):
    assert owner.post("/api/announcements", json={"title": "", "body": "x"}).status_code == 422
    assert owner.post("/api/announcements", json={"title": "x", "body": "y", "branch_id": 99}).status_code == 404
    assert anon.get("/api/announcements").status_code == 401


def test_help_request_round_trip(resident2, owner):
    created = resident2.post("/api/support", json={"topic": "Leaking tap", "message": "Bathroom tap leaks."})
    assert created.status_code == 201
    request = created.json()
    assert request["status"] == "open"
    assert request["branch_id"] == owner.get("/api/branches").json()[1]["id"]

    assert any(r["id"] == request["id"] for r in owner.get("/api/support?status=open").json())
    replied = owner.post(f"/api/support/{request['id']}/replies", json={"message": "Plumber at 5 pm."}).json()
    assert replied["status"] == "in_progress"
    assert replied["replies"][0]["from_owner"] is True

    follow_up = resident2.post(f"/api/support/{request['id']}/replies", json={"message": "Thank you"})
    assert follow_up.status_code == 201

    resolved = owner.patch(f"/api/support/{request['id']}", json={"status": "resolved"})
    assert resolved.json()["status"] == "resolved"
    mine = resident2.get(f"/api/support/{request['id']}").json()
    assert mine["status"] == "resolved" and len(mine["replies"]) == 2
    # A resolved request takes no more resident messages.
    assert resident2.post(f"/api/support/{request['id']}/replies", json={"message": "x"}).status_code == 409


def test_help_request_validation(resident1, owner):
    assert resident1.post("/api/support", json={"topic": " ", "message": "x"}).status_code == 422
    req = resident1.get("/api/support").json()[0]
    assert owner.patch(f"/api/support/{req['id']}", json={"status": "closed"}).status_code == 422


def test_owner_edits_an_announcement(owner, resident1, resident2):
    branch1, branch2 = (b["id"] for b in owner.get("/api/branches").json())
    item = owner.post("/api/announcements", json={"title": "Lift repair", "body": "Monday", "branch_id": branch1}).json()
    assert "Lift repair" in titles(resident1) and "Lift repair" not in titles(resident2)

    moved = owner.patch(f"/api/announcements/{item['id']}", json={"title": "Lift repair (Branch 2)", "branch_id": branch2})
    assert moved.status_code == 200 and moved.json()["body"] == "Monday"
    assert "Lift repair (Branch 2)" in titles(resident2) and "Lift repair (Branch 2)" not in titles(resident1)

    shared = owner.patch(f"/api/announcements/{item['id']}", json={"branch_id": None}).json()
    assert shared["audience"] == "Both branches"
    assert owner.patch(f"/api/announcements/{item['id']}", json={"title": ""}).status_code == 422
    assert owner.patch(f"/api/announcements/{item['id']}", json={"branch_id": 99}).status_code == 404
    assert owner.patch("/api/announcements/99999", json={"title": "x"}).status_code == 404


def test_owner_reply_to_resolved_request_keeps_it_resolved(resident2, owner):
    request = resident2.post("/api/support", json={"topic": "Key", "message": "Lost my key"}).json()
    owner.patch(f"/api/support/{request['id']}", json={"status": "resolved"})
    reply = owner.post(f"/api/support/{request['id']}/replies", json={"message": "New key at the desk."})
    assert reply.status_code == 201 and reply.json()["status"] == "resolved"
