"""Rent charges and the mock payment flow: pending, success and failed are kept apart."""
import dataclasses
from datetime import date

from app.routers import payments as payments_router

from .conftest import table_columns


def due_charge(client):
    return next(c for c in client.get("/api/rent").json() if c["status"] in ("due", "overdue"))


def test_resident_sees_rent_with_status_and_history(resident1):
    rent = resident1.get("/api/rent").json()
    assert {c["status"] for c in rent} >= {"paid"}
    paid = next(c for c in rent if c["status"] == "paid")
    # Last month had a failed attempt before the successful one.
    assert [p["status"] for p in paid["payments"]] == ["failed", "success"]
    assert due_charge(resident1)["amount"] == 8500


def test_rent_filters_and_optional_pagination_are_applied(resident1, owner):
    all_charges = resident1.get("/api/rent").json()
    first = resident1.get("/api/rent?limit=1&offset=0").json()
    second = resident1.get("/api/rent?limit=1&offset=1").json()
    assert first == all_charges[:1] and second == all_charges[1:2]
    assert all(c["status"] == "paid" for c in resident1.get("/api/rent?status=paid").json())
    assert all(c["branch_id"] == 1 for c in owner.get("/api/rent?branch_id=1").json())


def test_checkout_creates_pending_mock_payment(resident1):
    charge = due_charge(resident1)
    response = resident1.post("/api/payments/checkout", json={"rent_charge_id": charge["id"]})
    assert response.status_code == 201
    payment = response.json()
    assert payment["status"] == "pending"
    assert payment["is_mock"] is True and payment["payment_mode"] == "mock"
    assert "MOCK" in payment["notice"]
    # A pending payment does not mark the rent as paid.
    assert due_charge(resident1)["id"] == charge["id"]


def test_successful_mock_payment_marks_rent_paid(resident1, owner):
    charge = due_charge(resident1)
    payment = resident1.post("/api/payments/checkout", json={"rent_charge_id": charge["id"]}).json()
    done = resident1.post(f"/api/payments/{payment['id']}/mock-complete", json={"outcome": "success"})
    assert done.status_code == 200
    assert done.json()["status"] == "success"
    assert done.json()["provider_payment_id"].startswith("mock_pay_")
    updated = next(c for c in resident1.get("/api/rent").json() if c["id"] == charge["id"])
    assert updated["status"] == "paid"
    # The owner sees it too.
    assert any(p["id"] == payment["id"] and p["status"] == "success" for p in owner.get("/api/payments").json())


def test_failed_mock_payment_leaves_rent_unpaid(resident1):
    charge = due_charge(resident1)
    payment = resident1.post("/api/payments/checkout", json={"rent_charge_id": charge["id"]}).json()
    done = resident1.post(f"/api/payments/{payment['id']}/mock-complete", json={"outcome": "failure"}).json()
    assert done["status"] == "failed"
    assert done["failure_reason"]
    assert due_charge(resident1)["id"] == charge["id"]
    # The resident can try again.
    retry = resident1.post("/api/payments/checkout", json={"rent_charge_id": charge["id"]})
    assert retry.status_code == 201


def test_payment_result_cannot_be_changed_afterwards(resident1):
    charge = due_charge(resident1)
    payment = resident1.post("/api/payments/checkout", json={"rent_charge_id": charge["id"]}).json()
    resident1.post(f"/api/payments/{payment['id']}/mock-complete", json={"outcome": "failure"})
    again = resident1.post(f"/api/payments/{payment['id']}/mock-complete", json={"outcome": "success"})
    assert again.status_code == 409


def test_paid_rent_cannot_be_paid_again(resident1):
    charge = due_charge(resident1)
    first = resident1.post("/api/payments/checkout", json={"rent_charge_id": charge["id"]}).json()
    second = resident1.post("/api/payments/checkout", json={"rent_charge_id": charge["id"]}).json()
    resident1.post(f"/api/payments/{first['id']}/mock-complete", json={"outcome": "success"})
    # Another payment started before the rent was paid fails instead of charging twice.
    late = resident1.post(f"/api/payments/{second['id']}/mock-complete", json={"outcome": "success"}).json()
    assert late["status"] == "failed" and "already paid" in late["failure_reason"]
    assert resident1.post("/api/payments/checkout", json={"rent_charge_id": charge["id"]}).status_code == 409


def test_card_details_are_rejected_and_never_stored(resident1):
    charge = due_charge(resident1)
    response = resident1.post(
        "/api/payments/checkout",
        json={"rent_charge_id": charge["id"], "card_number": "4111111111111111", "cvv": "123"},
    )
    assert response.status_code == 422
    for table in ("payments", "rent_charges", "users"):
        columns = table_columns(table)
        assert columns, table
        assert not columns & {"card_number", "cvv", "card", "pin", "card_password"}, table


def test_invalid_outcome_is_rejected(resident1):
    charge = due_charge(resident1)
    payment = resident1.post("/api/payments/checkout", json={"rent_charge_id": charge["id"]}).json()
    response = resident1.post(f"/api/payments/{payment['id']}/mock-complete", json={"outcome": "paid"})
    assert response.status_code == 422


def test_resident_cannot_complete_someone_elses_payment(resident1, resident2):
    charge = due_charge(resident1)
    payment = resident1.post("/api/payments/checkout", json={"rent_charge_id": charge["id"]}).json()
    response = resident2.post(f"/api/payments/{payment['id']}/mock-complete", json={"outcome": "success"})
    assert response.status_code == 404


def test_owner_filters_and_cash_payment(owner):
    pending_before = owner.get("/api/payments?status=pending").json()
    assert pending_before == []
    unpaid = [c for c in owner.get("/api/rent").json() if c["status"] != "paid"]
    assert unpaid
    response = owner.post(f"/api/rent/{unpaid[0]['id']}/record-cash")
    assert response.status_code == 201 and response.json()["provider"] == "cash"
    assert owner.post(f"/api/rent/{unpaid[0]['id']}/record-cash").status_code == 409
    assert all(c["status"] == "paid" for c in owner.get("/api/rent?status=paid").json())


def test_generate_rent_is_idempotent(owner):
    today = date.today()
    index = today.year * 12 + today.month  # next month
    period = f"{index // 12:04d}-{index % 12 + 1:02d}"
    first = owner.post("/api/rent/generate", json={"period": period}).json()
    current_stays = len(owner.get("/api/stays?current_only=true").json())
    assert first["created"] == current_stays
    assert owner.post("/api/rent/generate", json={"period": period}).json()["created"] == 0
    assert owner.post("/api/rent/generate", json={"period": "2026-13"}).status_code == 422


def test_cash_payment_makes_a_pending_mock_payment_fail(resident1, owner):
    charge = due_charge(resident1)
    payment = resident1.post("/api/payments/checkout", json={"rent_charge_id": charge["id"]}).json()
    owner.post(f"/api/rent/{charge['id']}/record-cash")
    late = resident1.post(f"/api/payments/{payment['id']}/mock-complete", json={"outcome": "success"}).json()
    assert late["status"] == "failed" and "already paid" in late["failure_reason"]
    statuses = [p["status"] for p in next(c for c in resident1.get("/api/rent").json() if c["id"] == charge["id"])["payments"]]
    assert sorted(statuses) == ["failed", "success"]


def test_payment_status_filters(resident1):
    charge = due_charge(resident1)
    resident1.post("/api/payments/checkout", json={"rent_charge_id": charge["id"]})
    assert [p["status"] for p in resident1.get("/api/payments?status=pending").json()] == ["pending"]
    assert all(p["status"] == "failed" for p in resident1.get("/api/payments?status=failed").json())
    assert all(p["status"] == "success" for p in resident1.get("/api/payments?status=success").json())


def test_mock_completion_is_switched_off_outside_mock_mode(resident1, monkeypatch):
    charge = due_charge(resident1)
    payment = resident1.post("/api/payments/checkout", json={"rent_charge_id": charge["id"]}).json()
    monkeypatch.setattr(payments_router, "settings", dataclasses.replace(payments_router.settings, payment_mode="live"))
    response = resident1.post(f"/api/payments/{payment['id']}/mock-complete", json={"outcome": "success"})
    assert response.status_code == 404
    assert resident1.get(f"/api/payments/{payment['id']}").json()["status"] == "pending"
