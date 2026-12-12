"""Create durable external delivery jobs in the same transaction as in-app notices."""
from sqlalchemy import event
from sqlalchemy.orm import Session

from ..config import settings
from ..models import OutboundDelivery, ResidentNotification, User


@event.listens_for(Session, "before_flush")
def _queue_committed_notices(session: Session, _flush_context, _instances) -> None:
    queued = session.info.setdefault("queued_notice_objects", set())
    for notice in tuple(session.new):
        if not isinstance(notice, ResidentNotification) or id(notice) in queued:
            continue
        queued.add(id(notice))
        user = session.get(User, notice.user_id) if notice.user_id is not None else notice.user
        if user is None or not user.is_active:
            continue
        if user.email_notifications and settings.smtp_host and settings.smtp_from:
            session.add(OutboundDelivery(notification=notice, channel="email", recipient=user.email,
                                         subject=f"SGL PG · {notice.title}", body=notice.body))
        if (user.sms_notifications and user.phone and settings.twilio_account_sid
                and settings.twilio_auth_token and settings.twilio_from_number):
            session.add(OutboundDelivery(notification=notice, channel="sms", recipient=user.phone,
                                         body=f"SGL PG: {notice.title}. {notice.body}"))
