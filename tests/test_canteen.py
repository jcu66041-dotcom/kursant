"""Tests for the canteen module."""

from datetime import date, timedelta

import pytest
from sqlalchemy import select

from app.groups.services import GroupService
from app.modules.canteen.models import MenuItem
from app.modules.canteen.services import CanteenConflictError, canteen_service
from app.users.services import UserService

user_service = UserService()
group_service = GroupService()


async def _user(seeded, tg_id: int):
    user, _ = await user_service.register_or_update(
        seeded, telegram_id=tg_id, username=None, first_name="A", last_name=None
    )
    return user


async def _group(seeded, name: str):
    return await group_service.create_group(seeded, name=name)


async def test_create_menu_with_items_and_publish(seeded):
    group = await _group(seeded, "211")
    user = await _user(seeded, 201)

    menu = await canteen_service.create_menu(
        seeded,
        menu_date=date.today() + timedelta(days=1),
        title="Меню на завтра",
        description="Описание",
        group_ids=[group.id],
        created_by=user.id,
        items=[
            {"meal_type": "breakfast", "title": "Каша"},
            {"meal_type": "lunch", "title": "Борщ", "description": "Со сметаной"},
            {"meal_type": "dinner", "title": "Пюре с котлетой"},
        ],
    )
    assert menu.id is not None
    assert menu.is_published is False

    items = (
        (await seeded.execute(select(MenuItem).where(MenuItem.daily_menu_id == menu.id))).scalars().all()
    )
    assert len(items) == 3

    published = await canteen_service.publish_menu(seeded, menu, actor_id=user.id)
    assert published.is_published is True
    assert published.published_at is not None


async def test_conflict_on_same_day_and_group(seeded):
    group = await _group(seeded, "212")
    user = await _user(seeded, 202)
    menu_date = date.today() + timedelta(days=2)

    first = await canteen_service.create_menu(
        seeded, menu_date=menu_date, title="A", description="",
        group_ids=[group.id], created_by=user.id,
    )
    await canteen_service.publish_menu(seeded, first, actor_id=user.id)

    with pytest.raises(CanteenConflictError):
        await canteen_service.create_menu(
            seeded, menu_date=menu_date, title="B", description="",
            group_ids=[group.id], created_by=user.id, is_published=True,
        )


async def test_create_menu_requires_groups(seeded):
    user = await _user(seeded, 203)
    from app.core.exceptions import ValidationError

    with pytest.raises(ValidationError):
        await canteen_service.create_menu(
            seeded, menu_date=date.today() + timedelta(days=1), title="X",
            description="", group_ids=[], created_by=user.id,
        )
