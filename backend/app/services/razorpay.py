"""Server-side Razorpay Orders and payment verification."""
import base64
import json
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from ..config import settings
from ..errors import AppError

API_ROOT = "https://api.razorpay.com/v1"

def _request(method: str, path: str, payload: dict | None = None) -> dict:
    credentials = f"{settings.razorpay_key_id}:{settings.razorpay_key_secret}".encode()
    token = base64.b64encode(credentials).decode()
    body = json.dumps(payload).encode() if payload is not None else None
    request = Request(f"{API_ROOT}{path}", data=body, method=method, headers={
        "Authorization": f"Basic {token}", "Content-Type": "application/json",
    })
    try:
        with urlopen(request, timeout=12) as response:
            result = json.loads(response.read().decode())
    except (HTTPError, URLError, TimeoutError, OSError, ValueError):
        raise AppError("The payment provider could not complete this request. Please try again.") from None
    if not isinstance(result, dict):
        raise AppError("The payment provider returned an unexpected response.")
    return result

def create_order(amount_rupees: int, receipt: str, user_id: int, rent_charge_id: int, method: str) -> dict:
    return _request("POST", "/orders", {
        "amount": amount_rupees * 100, "currency": "INR", "receipt": receipt,
        "notes": {"user_id": str(user_id), "rent_charge_id": str(rent_charge_id), "preferred_method": method},
    })

def fetch_payment(payment_id: str) -> dict:
    return _request("GET", f"/payments/{payment_id}")
