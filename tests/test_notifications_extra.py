"""Tests for broadcast batches, dedup, retries and requeue in NotificationService."""


from sqlalchemy import select

from app.core.notifications.models import Notification, NotificationBatch, NotificationDelivery
from app.core.notifications.service import NotificationService
from app.db.enums import (
    DeliveryStatus,
    NotificationBatchStatus,
    NotificationStatus,
    NotificationTargetType,
)
from app.db.mixins import utcnow
from app.groups.models import Group, GroupMember
from app.users.models import User


class FakeSender:
    def __init__(self, error: Exception | None = None) -> None:
        self.sent: list[tuple[int, str]] = []
        self.error = error

    async def send_message(self, chat_id: int, text: str, reply_markup=None, **kwargs):
        if self.error is not None:
            raise self.error
        self.sent.append((chat_id, text))
        return type("Msg", (), {"message_id": 123})()


class RetryAfterError(Exception):
    def __init__(self) -> None:
        self.retry_after = 3
        super().__init__("rate limited")


class TelegramForbiddenError(Exception):
    pass


async def _user(session, tg_id: int, blocked: bool = False) -> User:
    user = User(telegram_id=tg_id, first_name="X", bot_started=True, is_blocked=blocked)
    session.add(user)
    await session.flush()
    return user


async def _group(session, name: str, member_ids: list[int]) -> Group:
    group = Group(name=name)
    session.add(group)
    await session.flush()
    for user_id in member_ids:
        session.add(GroupMember(group_id=group.id, user_id=user_id))
    await session.flush()
    return group


async def test_dedup_key_prevents_duplicate(session):
    user = await _user(session, 1)
    service = NotificationService()

    first = await service.enqueue(
        session, recipient_id=user.id, type="info", body="hi", dedup_key="once:1"
    )
    second = await service.enqueue(
        session, recipient_id=user.id, type="info", body="hi", dedup_key="once:1"
    )
    await session.commit()

    assert first is not None
    assert second is None
    count = len((await session.execute(select(Notification))).scalars().all())
    assert count == 1


async def test_batch_expands_to_group_members(session):
    u1 = await _user(session, 2)
    u2 = await _user(session, 3)
    group = await _group(session, "211", [u1.id, u2.id])

    service = NotificationService()
    batch = await service.enqueue_batch(
        session,
        type="duty.broadcast",
        title="T",
        body="B",
        target_type=NotificationTargetType.GROUPS.value,
        target_ids=[group.id],
    )
    await session.commit()
    assert batch is not None

    expanded = await service.expand_pending_batches(session)
    assert expanded == 1

    notifications = (await session.execute(select(Notification))).scalars().all()
    assert {n.recipient_id for n in notifications} == {u1.id, u2.id}

    batch = (await session.execute(select(NotificationBatch))).scalar_one()
    assert batch.status == NotificationBatchStatus.EXPANDED.value


async def test_batch_expansion_is_idempotent(session):
    u1 = await _user(session, 4)
    group = await _group(session, "212", [u1.id])
    service = NotificationService()
    await service.enqueue_batch(
        session, type="t", body="b", target_type=NotificationTargetType.GROUPS.value,
        target_ids=[group.id],
    )
    await session.commit()

    assert await service.expand_pending_batches(session) == 1
    assert await service.expand_pending_batches(session) == 0  # nothing pending

    count = len((await session.execute(select(Notification))).scalars().all())
    assert count == 1


async def test_broadcast_to_all_users(session):
    await _user(session, 5)
    await _user(session, 6, blocked=True)  # blocked users are skipped
    service = NotificationService()
    await service.enqueue_batch(
        session, type="t", body="b", target_type=NotificationTargetType.ALL.value
    )
    await session.commit()
    await service.expand_pending_batches(session)

    notifications = (await session.execute(select(Notification))).scalars().all()
    assert len(notifications) == 1


async def test_retry_after_requeues(session):
    user = await _user(session, 7)
    service = NotificationService()
    await service.enqueue(session, recipient_id=user.id, type="t", body="b")
    await session.commit()

    await service.deliver_pending(session, FakeSender(RetryAfterError()))
    delivery = (await session.execute(select(NotificationDelivery))).scalar_one()
    notification = (await session.execute(select(Notification))).scalar_one()

    assert delivery.status == DeliveryStatus.PENDING.value
    assert delivery.attempts == 1
    assert delivery.available_at > utcnow()
    assert notification.status == NotificationStatus.QUEUED.value


async def test_permanent_error_marks_failed(session):
    user = await _user(session, 8)
    service = NotificationService()
    await service.enqueue(session, recipient_id=user.id, type="t", body="b")
    await session.commit()

    await service.deliver_pending(session, FakeSender(TelegramForbiddenError()))
    delivery = (await session.execute(select(NotificationDelivery))).scalar_one()
    assert delivery.status == DeliveryStatus.FAILED.value


async def test_requeue_failed(session):
    user = await _user(session, 9)
    service = NotificationService()
    await service.enqueue(session, recipient_id=user.id, type="t", body="b")
    await session.commit()

    await service.deliver_pending(session, FakeSender(TelegramForbiddenError()))
    delivery = (await session.execute(select(NotificationDelivery))).scalar_one()
    assert delivery.status == DeliveryStatus.FAILED.value

    requeued = await service.requeue_failed(session)
    assert requeued == 1
    delivery = (await session.execute(select(NotificationDelivery))).scalar_one()
    assert delivery.status == DeliveryStatus.PENDING.value
    assert delivery.attempts == 0


async def test_mark_acknowledged(session):
    user = await _user(session, 10)
    service = NotificationService()
    notification = await service.enqueue(
        session, recipient_id=user.id, type="duty.assigned", body="b", dedup_key="duty:1:10:assign"
    )
    await session.commit()

    assert await service.mark_acknowledged(session, notification.id) is True
    notification = (await session.execute(select(Notification))).scalar_one()
    assert notification.status == NotificationStatus.ACKNOWLEDGED.value
    assert notification.acknowledged_at is not None


async def test_deliver_success_sets_sending_then_sent(session):
    user = await _user(session, 11)
    service = NotificationService()
    await service.enqueue(session, recipient_id=user.id, type="t", title="T", body="B")
    await session.commit()

    sender = FakeSender()
    await service.deliver_pending(session, sender)
    assert sender.sent == [(11, "T\n\nB")]

    delivery = (await session.execute(select(NotificationDelivery))).scalar_one()
    notification = (await session.execute(select(Notification))).scalar_one()
    assert delivery.status == DeliveryStatus.SENT.value
    assert delivery.external_id == "123"
    assert notification.status == NotificationStatus.SENT.value
