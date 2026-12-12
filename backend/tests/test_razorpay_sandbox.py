"""Provider contract coverage with sandbox-shaped order/payment responses."""
import dataclasses
import hashlib
import hmac

from app.routers import payments as payments_router
from app.services import razorpay

def test_checkout_and_captured_payment_are_verified_with_provider_data(resident1, monkeypatch):
    settings = dataclasses.replace(
        payments_router.settings, payment_mode="razorpay", razorpay_key_id="rzp_test_key",
        razorpay_key_secret="sandbox-secret",
    )
    monkeypatch.setattr(payments_router, "settings", settings)
    monkeypatch.setattr(razorpay, "settings", settings)
    monkeypatch.setattr(razorpay, "create_order", lambda amount, receipt, user_id, charge_id, method: {
        "id": "order_sandbox_123", "amount": amount * 100, "currency": "INR",
    })
    monkeypatch.setattr(razorpay, "fetch_payment", lambda _payment_id: {
        "id": "pay_sandbox_123", "order_id": "order_sandbox_123", "status": "captured",
        "currency": "INR", "amount": 850000,
    })
    charge = next(c for c in resident1.get("/api/rent").json() if c["status"] in ("due", "overdue"))
    checkout = resident1.post("/api/payments/checkout", json={"rent_charge_id": charge["id"]})
    assert checkout.status_code == 201
    payment = checkout.json()
    assert payment["payment_mode"] == "razorpay" and payment["order_id"] == "order_sandbox_123"
    signature = hmac.new(settings.razorpay_key_secret.encode(), b"order_sandbox_123|pay_sandbox_123", hashlib.sha256).hexdigest()
    verified = resident1.post("/api/payments/razorpay/verify", json={
        "payment_record_id": payment["id"], "razorpay_order_id": "order_sandbox_123",
        "razorpay_payment_id": "pay_sandbox_123", "razorpay_signature": signature,
    })
    assert verified.status_code == 200
    assert verified.json()["status"] == "success"


def test_razorpay_verification_rejects_bad_signature(resident1, monkeypatch):
    settings = dataclasses.replace(
        payments_router.settings, payment_mode="razorpay", razorpay_key_id="rzp_test_key",
        razorpay_key_secret="sandbox-secret",
    )
    monkeypatch.setattr(payments_router, "settings", settings)
    monkeypatch.setattr(razorpay, "settings", settings)
    monkeypatch.setattr(razorpay, "create_order", lambda *_args: {
        "id": "order_sandbox_bad", "amount": 850000, "currency": "INR",
    })
    charge = next(c for c in resident1.get("/api/rent").json() if c["status"] in ("due", "overdue"))
    payment = resident1.post("/api/payments/checkout", json={"rent_charge_id": charge["id"]}).json()
    response = resident1.post("/api/payments/razorpay/verify", json={
        "payment_record_id": payment["id"], "razorpay_order_id": "order_sandbox_bad",
        "razorpay_payment_id": "pay_sandbox_bad", "razorpay_signature": "invalid",
    })
    assert response.status_code == 409
