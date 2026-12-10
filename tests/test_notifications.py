"""Tests for the notification service and delivery."""

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.core.notifications.models import Notification
from app.core.notifications.service import NotificationService
from app.db.enums import DeliveryStatus, NotificationStatus
from app.users.models import User


class FakeSender:
    def __init__(self, fail: bool = False) -> None:
        self.sent: list[tuple[int, str]] = []
        self.fail = fail

    async def send_message(self, chat_id: int, text: str, **kwargs) -> None:
        if self.fail:
            raise RuntimeError("telegram unavailable")
        self.sent.append((chat_id, text))


async def _user(session, *, tg_id: int, blocked: bool = False) -> User:
    user = User(
        telegram_id=tg_id, first_name="X", bot_started=True, is_blocked=blocked
    )
    session.add(user)
    await session.flush()
    return user


async def test_enqueue_creates_notification_and_delivery(session):
    user = await _user(session, tg_id=1)
    service = NotificationService()
    notification = await service.enqueue(
        session, recipient_id=user.id, type="info", title="Title", body="Body"
    )
    await session.commit()

    assert notification.id is not None
    loaded = (
        await session.execute(
            select(Notification)
            .options(selectinload(Notification.deliveries))
            .where(Notification.id == notification.id)
        )
    ).scalar_one()
    assert len(loaded.deliveries) == 1
    assert loaded.deliveries[0].status == DeliveryStatus.PENDING.value


async def test_deliver_success(session):
    user = await _user(session, tg_id=2)
    service = NotificationService()
    await service.enqueue(
        session, recipient_id=user.id, type="info", title="Title", body="Body"
    )
    await session.commit()

    sender = FakeSender()
    await service.deliver_pending(session, sender)

    assert sender.sent == [(2, "Title\n\nBody")]
    notification = (await session.execute(select(Notification))).scalar_one()
    assert notification.status == NotificationStatus.SENT.value


async def test_blocked_recipient_is_not_sent(session):
    user = await _user(session, tg_id=3, blocked=True)
    service = NotificationService()
    await service.enqueue(session, recipient_id=user.id, type="info", body="hi")
    await session.commit()

    sender = FakeSender()
    await service.deliver_pending(session, sender)

    assert sender.sent == []
    notification = (await session.execute(select(Notification))).scalar_one()
    assert notification.status == NotificationStatus.FAILED.value


async def test_failed_delivery_marks_failed(session):
    user = await _user(session, tg_id=4)
    service = NotificationService()
    await service.enqueue(session, recipient_id=user.id, type="info", body="hi")
    await session.commit()

    sender = FakeSender(fail=True)
    await service.deliver_pending(session, sender, max_attempts=1)

    delivery = (await session.execute(select(Notification))).scalar_one().deliveries[0]
    assert delivery.status == DeliveryStatus.FAILED.value
    assert delivery.attempts == 1
