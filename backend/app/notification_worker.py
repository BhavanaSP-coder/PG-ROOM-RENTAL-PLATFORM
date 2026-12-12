"""Drain the durable email/SMS outbox: ``python -m app.notification_worker``."""
import argparse
import logging
import time
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from .database import WriteSessionLocal
from .models import OutboundDelivery
from .services.messaging import send_email_message, send_sms_message

log = logging.getLogger("sgl.notification_worker")
MAX_ATTEMPTS = 8


def deliver_one() -> bool:
    now = datetime.now(timezone.utc)
    with WriteSessionLocal() as db:
        stale = now - timedelta(minutes=5)
        db.query(OutboundDelivery).filter(
            OutboundDelivery.status == "processing", OutboundDelivery.locked_at < stale
        ).update({OutboundDelivery.status: "pending", OutboundDelivery.locked_at: None}, synchronize_session=False)
        item = db.scalar(select(OutboundDelivery).where(
            OutboundDelivery.status == "pending", OutboundDelivery.next_attempt_at <= now
        ).order_by(OutboundDelivery.id).limit(1).with_for_update(skip_locked=True))
        if item is None:
            db.commit()
            return False
        item.status = "processing"
        item.locked_at = now
        db.commit()
        delivery_id, channel, recipient, subject, body = item.id, item.channel, item.recipient, item.subject, item.body

    ok = send_email_message(recipient, subject, body) if channel == "email" else send_sms_message(recipient, body)
    with WriteSessionLocal() as db:
        item = db.get(OutboundDelivery, delivery_id)
        if item is None:
            return True
        item.attempts += 1
        item.locked_at = None
        item.last_error = "" if ok else "Provider delivery failed; scheduled for retry."
        if ok:
            item.status = "delivered"
            item.delivered_at = datetime.now(timezone.utc)
        elif item.attempts >= MAX_ATTEMPTS:
            item.status = "failed"
        else:
            item.status = "pending"
            item.next_attempt_at = datetime.now(timezone.utc) + timedelta(seconds=min(3600, 15 * 2 ** (item.attempts - 1)))
        db.commit()
    if not ok:
        log.warning("Outbound delivery %s failed (attempt %s)", delivery_id, item.attempts)
    return True


def run_forever(poll_seconds: float = 2.0) -> None:
    while True:
        if not deliver_one():
            time.sleep(poll_seconds)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true", help="process currently due messages and exit")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    if args.once:
        while deliver_one():
            pass
    else:
        run_forever()


if __name__ == "__main__":
    main()
