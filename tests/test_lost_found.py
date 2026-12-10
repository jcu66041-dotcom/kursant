"""Tests for the lost & found module: moderation, responses, archiving."""

from datetime import date, timedelta

import pytest

from app.core.exceptions import ValidationError
from app.db.mixins import utcnow
from app.modules.lost_found.enums import (
    LostFoundCategory,
    LostFoundStatus,
    LostFoundType,
)
from app.modules.lost_found.repositories import LostFoundRepository
from app.modules.lost_found.services import lost_found_service
from app.users.services import UserService

user_service = UserService()


async def _user(seeded, tg_id: int, name: str = "A"):
    user, _ = await user_service.register_or_update(
        seeded, telegram_id=tg_id, username=None, first_name=name, last_name=None
    )
    return user


async def test_create_item_pending(seeded):
    reporter = await _user(seeded, 401)
    item = await lost_found_service.create_item(
        seeded,
        item_type=LostFoundType.FOUND.value,
        title="Найден кошелёк",
        description="Чёрный, в столовой",
        category=LostFoundCategory.ACCESSORIES.value,
        event_date=date.today(),
        location="Столовая",
        reporter_id=reporter.id,
    )
    assert item.status == LostFoundStatus.PENDING.value
    assert item.reporter_id == reporter.id


async def test_approve_publish_and_returned(seeded):
    reporter = await _user(seeded, 402)
    moderator = await _user(seeded, 403, "Модератор")
    item = await lost_found_service.create_item(
        seeded, item_type=LostFoundType.LOST.value, title="Ключи",
        description="Связка", category=LostFoundCategory.KEYS.value,
        event_date=date.today(), location="Корпус А", reporter_id=reporter.id,
    )

    published = await lost_found_service.approve_item(seeded, item, moderator_id=moderator.id)
    assert published.status == LostFoundStatus.PUBLISHED.value

    returned = await lost_found_service.mark_returned(seeded, published, moderator_id=moderator.id)
    assert returned.status == LostFoundStatus.RETURNED.value
    assert returned.returned_at is not None


async def test_reject_item(seeded):
    reporter = await _user(seeded, 404)
    moderator = await _user(seeded, 405, "Модератор")
    item = await lost_found_service.create_item(
        seeded, item_type=LostFoundType.FOUND.value, title="Телефон",
        description="", category=LostFoundCategory.ELECTRONICS.value,
        event_date=date.today(), location="—", reporter_id=reporter.id,
    )
    rejected = await lost_found_service.reject_item(seeded, item, moderator_id=moderator.id, reason="спам")
    assert rejected.status == LostFoundStatus.REJECTED.value


async def test_respond_and_match(seeded):
    reporter = await _user(seeded, 406, "Владелец")
    responder = await _user(seeded, 407, "Нашедший")
    moderator = await _user(seeded, 408, "Модератор")
    item = await lost_found_service.create_item(
        seeded, item_type=LostFoundType.LOST.value, title="Рюкзак",
        description="", category=LostFoundCategory.BAGS.value,
        event_date=date.today(), location="Спортзал", reporter_id=reporter.id,
    )
    item = await lost_found_service.approve_item(seeded, item, moderator_id=moderator.id)

    response = await lost_found_service.respond(
        seeded, item, sender_id=responder.id, message="Кажется, я его нашёл"
    )
    assert response.id is not None

    # The reporter cannot respond to their own item.
    with pytest.raises(ValidationError):
        await lost_found_service.respond(
            seeded, item, sender_id=reporter.id, message="Это я"
        )


async def test_archive_expired(seeded):
    reporter = await _user(seeded, 409)
    moderator = await _user(seeded, 410, "Модератор")
    item = await lost_found_service.create_item(
        seeded, item_type=LostFoundType.FOUND.value, title="Шарф",
        description="", category=LostFoundCategory.CLOTHING.value,
        event_date=date.today(), location="—", reporter_id=reporter.id,
    )
    await lost_found_service.approve_item(seeded, item, moderator_id=moderator.id)

    # Force a created_at in the distant past, then archive.
    item = await LostFoundRepository.get(seeded, item.id)
    item.created_at = utcnow() - timedelta(days=200)
    await seeded.flush()

    archived = await lost_found_service.archive_expired(seeded)
    assert archived >= 1

    refreshed = await LostFoundRepository.get(seeded, item.id)
    assert refreshed.archived_at is not None
