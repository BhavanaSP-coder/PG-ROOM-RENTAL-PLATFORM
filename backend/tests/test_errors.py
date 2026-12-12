"""Error answers: always JSON with a "detail" message, the right status code, and no internal details."""
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from app.main import app
from app.routers import branches


def test_validation_errors_list_each_field(owner):
    response = owner.post("/api/announcements", json={"body": "", "extra": 1})
    assert response.status_code == 422
    fields = {tuple(item["loc"])[-1] for item in response.json()["detail"]}
    assert {"title", "body", "extra"} <= fields


def test_unknown_api_address_is_json_404(anon):
    response = anon.get("/api/does-not-exist")
    assert response.status_code == 404
    assert response.headers["content-type"].startswith("application/json")


def test_unexpected_error_is_a_plain_500_without_details(monkeypatch):
    def broken(*_args, **_kwargs):
        raise RuntimeError("secret internal detail")

    monkeypatch.setattr(branches, "bed_statuses", broken)
    response = TestClient(app, raise_server_exceptions=False).get("/api/branches")
    assert response.status_code == 500
    assert response.json() == {"detail": "Something went wrong on the server."}
    assert "secret" not in response.text


def test_busy_database_is_503_with_retry_after(monkeypatch):
    def locked(*_args, **_kwargs):
        raise OperationalError("SELECT 1", {}, Exception("database is locked"))

    monkeypatch.setattr(branches, "bed_statuses", locked)
    response = TestClient(app, raise_server_exceptions=False).get("/api/branches")
    assert response.status_code == 503
    assert response.headers["Retry-After"]


def test_api_docs_describe_sign_in_and_configured_payment_modes(anon):
    schema = anon.get("/openapi.json").json()
    assert "PAYMENT_MODE=razorpay" in schema["info"]["description"]
    assert "Session cookie" in schema["components"]["securitySchemes"]
    assert anon.get("/docs").status_code == 200
