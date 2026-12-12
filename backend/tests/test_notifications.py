"""Outbox creation is transactional and transient provider failures are retried."""
import dataclasses

from sqlalchemy import select

from app.config import settings
from app.models import OutboundDelivery, ResidentNotification, User
from app.services import notification_delivery
from app import notification_worker
from .conftest import RESIDENT1


def test_resident_notice_queues_email_in_same_transaction(db, monkeypatch):
    configured = dataclasses.replace(settings, smtp_host="smtp.example.test", smtp_from="noreply@example.test")
    monkeypatch.setattr(notification_delivery, "settings", configured)
    user = db.scalar(select(User).where(User.email == RESIDENT1))
    db.add(ResidentNotification(user_id=user.id, dedupe_key="test:email", title="Test", body="Notice"))
    db.commit()
    job = db.scalar(select(OutboundDelivery).where(OutboundDelivery.channel == "email"))
    assert job is not None and job.recipient == RESIDENT1 and job.status == "pending"


def test_worker_schedules_retry_after_transient_failure(db, monkeypatch):
    db.add(OutboundDelivery(channel="email", recipient="resident@example.test", subject="Test", body="Notice"))
    db.commit()
    monkeypatch.setattr(notification_worker, "send_email_message", lambda *_args: False)
    assert notification_worker.deliver_one()
    db.expire_all()
    job = db.scalar(select(OutboundDelivery).where(OutboundDelivery.recipient == "resident@example.test"))
    assert job.status == "pending" and job.attempts == 1 and job.next_attempt_at is not None
