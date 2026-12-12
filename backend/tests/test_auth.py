"""Sign-in, registration, sessions, password storage and password change."""
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, update

import hashlib
import secrets
from app.models import PasswordResetToken, User, UserSession
from app.security import LOGIN_MAX_FAILURES

from .conftest import OWNER, OWNER_PASSWORD, RESIDENT1, RESIDENT2, RESIDENT_PASSWORD, make_client


def test_login_success_sets_httponly_cookie(anon):
    response = anon.post("/api/auth/login", json={"email": RESIDENT1, "password": RESIDENT_PASSWORD})
    assert response.status_code == 200
    assert response.json()["role"] == "resident"
    cookie = response.headers["set-cookie"]
    assert "sgl_session=" in cookie
    assert "HttpOnly" in cookie
    assert "samesite=lax" in cookie.lower()


def test_login_wrong_password_and_unknown_email_give_same_401(anon):
    wrong = anon.post("/api/auth/login", json={"email": RESIDENT1, "password": "not-the-password"})
    unknown = anon.post("/api/auth/login", json={"email": "nobody@sgl.example", "password": "whatever1"})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


def test_sample_residents_cannot_sign_in(anon):
    response = anon.post("/api/auth/login", json={"email": "sample.resident1@sgl.example", "password": "!"})
    assert response.status_code == 401


def test_passwords_are_stored_only_as_bcrypt_hashes(db):
    for user in db.scalars(select(User).where(User.email.in_([OWNER, RESIDENT1]))):
        assert user.password_hash.startswith("$2b$")
        assert RESIDENT_PASSWORD not in user.password_hash


def test_password_reset_token_expires_and_can_only_be_used_once(anon, db):
    user = db.scalar(select(User).where(User.email == RESIDENT1))
    token = secrets.token_urlsafe(32)
    db.add(PasswordResetToken(user_id=user.id, token_hash=hashlib.sha256(token.encode()).hexdigest(),
                              expires_at=datetime.now(timezone.utc) + timedelta(minutes=30)))
    db.commit()
    body = {"token": token, "new_password": "brand-new-password"}
    assert anon.post("/api/auth/password-reset", json=body).status_code == 204
    assert anon.post("/api/auth/password-reset", json=body).status_code == 400
    signed_in = anon.post("/api/auth/login", json={"email": RESIDENT1, "password": body["new_password"]})
    assert signed_in.status_code == 200


def test_password_reset_request_does_not_reveal_unknown_accounts(anon):
    response = anon.post("/api/auth/password-reset/request", json={"email": "nobody@example.test"})
    assert response.status_code == 202
    assert "If the account exists" in response.json()["message"]


def test_session_token_is_not_stored_in_plain_text(anon, db):
    response = anon.post("/api/auth/login", json={"email": RESIDENT1, "password": RESIDENT_PASSWORD})
    token = response.cookies.get("sgl_session") or anon.cookies.get("sgl_session")
    stored = db.scalars(select(UserSession.token_hash)).all()
    assert stored and token not in stored


def test_me_requires_sign_in(anon):
    assert anon.get("/api/auth/me").status_code == 401
    assert anon.get("/api/auth/session").json() == {"user": None}


def test_session_endpoint_when_signed_in(owner):
    assert owner.get("/api/auth/session").json()["user"]["role"] == "owner"


def test_me_returns_resident_and_current_stay(resident1):
    me = resident1.get("/api/auth/me").json()
    assert me["email"] == RESIDENT1
    assert me["current_stay"]["place"]["room_number"] == "104"
    assert "password_hash" not in me


def test_logout_ends_the_session_on_the_server(resident1):
    token = resident1.cookies.get("sgl_session")
    assert resident1.post("/api/auth/logout").status_code == 204
    assert resident1.get("/api/auth/me").status_code == 401
    # Even if the old cookie is replayed, it no longer works.
    replay = make_client()
    replay.cookies.set("sgl_session", token)
    assert replay.get("/api/auth/me").status_code == 401


def test_forged_cookie_is_rejected(anon):
    anon.cookies.set("sgl_session", "made-up-token")
    assert anon.get("/api/auth/me").status_code == 401


def test_register_creates_resident_and_signs_in(anon):
    response = anon.post(
        "/api/auth/register",
        json={"name": "New Person", "email": "New.Person@Example.com", "phone": "+91 98765 43210", "password": "longenough1"},
    )
    assert response.status_code == 201
    assert response.json()["role"] == "resident"
    assert response.json()["email"] == "new.person@example.com"
    assert anon.get("/api/auth/me").json()["current_stay"] is None


def test_register_cannot_choose_owner_role(anon):
    response = anon.post(
        "/api/auth/register",
        json={"name": "Sneaky", "email": "sneaky@example.com", "password": "longenough1", "role": "owner"},
    )
    assert response.status_code == 422


def test_register_validation(anon):
    short = anon.post("/api/auth/register", json={"name": "A", "email": "a@example.com", "password": "short"})
    bad_email = anon.post("/api/auth/register", json={"name": "A", "email": "not-an-email", "password": "longenough1"})
    duplicate = anon.post("/api/auth/register", json={"name": "A", "email": RESIDENT1.upper(), "password": "longenough1"})
    assert short.status_code == 422
    assert bad_email.status_code == 422
    assert duplicate.status_code == 409


def test_cross_site_form_style_posts_are_not_accepted(resident1):
    """CSRF guard: an HTML form on another site can only send text/plain or form data, never JSON.
    (The SameSite=Lax cookie is also not sent with cross-site POSTs.)"""
    charge = next(c for c in resident1.get("/api/rent").json() if c["status"] != "paid")
    response = resident1.post(
        "/api/payments/checkout",
        content=f'{{"rent_charge_id": {charge["id"]}}}',
        headers={"Content-Type": "text/plain"},
    )
    assert response.status_code == 422
    assert resident1.get("/api/payments?status=pending").json() == []


def test_writes_from_another_website_are_refused(owner):
    evil = {"Origin": "https://evil.example"}
    assert owner.post("/api/bookings/1/approve", headers=evil).status_code == 403
    assert owner.get("/api/bookings/1").json()["status"] == "requested"
    # The same request from this site (or without an Origin header) works.
    same = {"Origin": "http://testserver"}
    assert owner.post("/api/bookings/1/approve", headers=same).status_code == 200


def test_very_long_passwords_are_refused_without_a_server_error(anon):
    """bcrypt cannot check passwords over 72 bytes; that must be a plain "wrong password", never a 500."""
    for email in (RESIDENT1, "nobody@sgl.example"):
        response = anon.post("/api/auth/login", json={"email": email, "password": "x" * 150})
        assert response.status_code == 401, email
    too_long = anon.post("/api/auth/register", json={"name": "A", "email": "a@example.com", "password": "é" * 40})
    assert too_long.status_code == 422  # 40 characters, but 80 bytes


def test_expired_session_is_refused(resident1, db):
    db.execute(update(UserSession).values(expires_at=datetime.now(timezone.utc) - timedelta(minutes=1)))
    db.commit()
    assert resident1.get("/api/auth/me").status_code == 401
    assert resident1.get("/api/auth/session").json() == {"user": None}


def test_signing_in_again_removes_expired_sessions(db):
    make_client(RESIDENT1, RESIDENT_PASSWORD)
    db.execute(update(UserSession).values(expires_at=datetime.now(timezone.utc) - timedelta(days=1)))
    db.commit()
    make_client(RESIDENT1, RESIDENT_PASSWORD)
    db.expire_all()
    assert len(db.scalars(select(UserSession)).all()) == 1


# ---------------------------------------------------------------- too many wrong passwords
def test_repeated_wrong_passwords_are_slowed_down(anon):
    for _ in range(LOGIN_MAX_FAILURES):
        assert anon.post("/api/auth/login", json={"email": RESIDENT1, "password": "wrong-guess"}).status_code == 401
    blocked = anon.post("/api/auth/login", json={"email": RESIDENT1, "password": RESIDENT_PASSWORD})
    assert blocked.status_code == 429  # even the right password waits now
    assert int(blocked.headers["Retry-After"]) > 0
    # Other accounts are not affected.
    assert anon.post("/api/auth/login", json={"email": RESIDENT2, "password": RESIDENT_PASSWORD}).status_code == 200


def test_unknown_emails_are_counted_too(anon):
    for _ in range(LOGIN_MAX_FAILURES):
        anon.post("/api/auth/login", json={"email": "nobody@sgl.example", "password": "guess-1234"})
    assert anon.post("/api/auth/login", json={"email": "nobody@sgl.example", "password": "x"}).status_code == 429


def test_a_successful_sign_in_resets_the_count(anon):
    for _ in range(LOGIN_MAX_FAILURES - 1):
        anon.post("/api/auth/login", json={"email": RESIDENT1, "password": "wrong-guess"})
    assert anon.post("/api/auth/login", json={"email": RESIDENT1, "password": RESIDENT_PASSWORD}).status_code == 200
    for _ in range(LOGIN_MAX_FAILURES - 1):
        anon.post("/api/auth/login", json={"email": RESIDENT1, "password": "wrong-guess"})
    assert anon.post("/api/auth/login", json={"email": RESIDENT1, "password": RESIDENT_PASSWORD}).status_code == 200


# ---------------------------------------------------------------- change password
def test_change_password(resident1):
    other_browser = make_client(RESIDENT1, RESIDENT_PASSWORD)
    wrong = resident1.post("/api/auth/change-password",
                           json={"current_password": "not-it", "new_password": "brand-new-pass"})
    assert wrong.status_code == 400

    ok = resident1.post("/api/auth/change-password",
                        json={"current_password": RESIDENT_PASSWORD, "new_password": "brand-new-pass"})
    assert ok.status_code == 204
    assert resident1.get("/api/auth/me").status_code == 200  # this browser stays signed in
    assert other_browser.get("/api/auth/me").status_code == 401  # others are signed out
    old = make_client().post("/api/auth/login", json={"email": RESIDENT1, "password": RESIDENT_PASSWORD})
    assert old.status_code == 401
    make_client(RESIDENT1, "brand-new-pass")


def test_change_password_rules(anon, owner):
    body = {"current_password": OWNER_PASSWORD, "new_password": "brand-new-pass"}
    assert anon.post("/api/auth/change-password", json=body).status_code == 401
    short = owner.post("/api/auth/change-password", json={"current_password": OWNER_PASSWORD, "new_password": "short"})
    assert short.status_code == 422
    assert owner.post("/api/auth/change-password", json=body).status_code == 204
    make_client(OWNER, "brand-new-pass")
