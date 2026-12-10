"""Canteen Telegram handlers: user menu, admin FSM and publishing.

Business logic lives in :class:`~app.modules.canteen.services.CanteenService`;
handlers only parse input, drive the FSM and format replies. Permission checks
are always performed server-side.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton, Message

from app.core.authorization import has_permission
from app.core.exceptions import PermissionDeniedError, ValidationError
from app.groups.repositories import GroupRepository
from app.modules.canteen.keyboards import (
    admin_menu_keyboard,
    groups_keyboard,
    meal_type_keyboard,
    menu_picker_keyboard,
    more_dishes_keyboard,
    publish_choice_keyboard,
    user_menu_keyboard,
)
from app.modules.canteen.repositories import DailyMenuRepository
from app.modules.canteen.services import (
    CanteenConflictError,
    canteen_service,
)
from app.modules.canteen.texts import (
    empty_menu_text,
    format_date,
    meal_title,
    menu_summary,
    menu_text,
)
from app.shared.keyboards import grid

router = Router(name="canteen")


class CreateMenuForm(StatesGroup):
    date = State()
    title = State()
    description = State()
    groups = State()
    meal_type = State()
    dish_title = State()
    dish_description = State()
    more_dishes = State()
    publish = State()


class EditMenuForm(StatesGroup):
    title = State()
    description = State()


class UrgentForm(StatesGroup):
    text = State()


class PublishRangeForm(StatesGroup):
    start = State()
    end = State()


class MenuDateForm(StatesGroup):
    date = State()


async def _require_manage(session: Any, user: Any) -> None:
    if user.is_superadmin or await has_permission(session, user, "canteen.manage"):
        return
    raise PermissionDeniedError()


async def _is_manager(session: Any, user: Any) -> bool:
    return user.is_superadmin or await has_permission(session, user, "canteen.manage")


async def _user_keyboard(session: Any, user: Any):
    if await _is_manager(session, user):
        markup = user_menu_keyboard()
        markup.inline_keyboard.append(
            [
                InlineKeyboardButton(
                    text="⚙️ Управление меню", callback_data="canteen:admin:menu"
                )
            ]
        )
        return markup
    return user_menu_keyboard()


def _parse_date(text: str) -> date:
    raw = text.strip()
    for fmt in ("%d.%m.%Y", "%d.%m.%y", "%Y-%m-%d"):
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            continue
    raise ValidationError("Не удалось разобрать дату. Введите в формате ДД.ММ.ГГГГ.")


async def _render_day(
    query: CallbackQuery, session: Any, user: Any, day: date, label: str
) -> None:
    menus = await DailyMenuRepository.list_for_date(session, day, user_id=user.id)
    if not menus:
        await query.message.edit_text(
            empty_menu_text(label), reply_markup=await _user_keyboard(session, user)
        )
        await query.answer()
        return
    lines = [f"🍽 <b>Меню на {label} ({format_date(day)})</b>", ""]
    buttons: list[tuple[str, str]] = []
    for menu in menus:
        lines.append(menu_text(menu, show_status=False))
        lines.append("")
        buttons.append((f"👁 {menu.title or 'Меню'}", f"canteen:view:{menu.id}"))
    buttons.append(("◀️ Назад", "canteen:menu"))
    await query.message.edit_text(
        "\n".join(lines).strip(), reply_markup=grid(buttons, columns=1)
    )
    await query.answer()


# ===========================================================================
# User menu
# ===========================================================================


@router.callback_query(F.data == "canteen:menu")
async def on_user_menu(query: CallbackQuery, session: Any, user: Any) -> None:
    text = (
        "🍽 <b>Столовая</b>\n\n"
        "Смотрите меню на сегодня, завтра или выберите дату. "
        "При публикации нового меню придёт уведомление."
    )
    await query.message.edit_text(text, reply_markup=await _user_keyboard(session, user))
    await query.answer()


@router.message(Command("canteen"))
async def on_canteen_command(message: Message, session: Any, user: Any) -> None:
    await message.answer(
        "🍽 <b>Столовая</b>", reply_markup=await _user_keyboard(session, user)
    )


@router.callback_query(F.data == "canteen:today")
async def on_today(query: CallbackQuery, session: Any, user: Any) -> None:
    await _render_day(query, session, user, date.today(), "сегодня")


@router.callback_query(F.data == "canteen:tomorrow")
async def on_tomorrow(query: CallbackQuery, session: Any, user: Any) -> None:
    await _render_day(query, session, user, date.today() + timedelta(days=1), "завтра")


@router.callback_query(F.data == "canteen:date")
async def on_pick_date(query: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(MenuDateForm.date)
    await query.message.edit_text(
        "🗓 Введите дату в формате <b>ДД.ММ.ГГГГ</b>:",
        reply_markup=grid([("❌ Отмена", "canteen:menu")], columns=1),
    )
    await query.answer()


@router.message(MenuDateForm.date)
async def on_date_entered(
    message: Message, session: Any, user: Any, state: FSMContext
) -> None:
    day = _parse_date(message.text or "")
    await state.clear()
    menus = await DailyMenuRepository.list_for_date(session, day, user_id=user.id)
    if not menus:
        await message.answer(
            empty_menu_text(format_date(day)),
            reply_markup=await _user_keyboard(session, user),
        )
        return
    buttons = [(f"👁 {m.title or 'Меню'}", f"canteen:view:{m.id}") for m in menus]
    buttons.append(("◀️ Назад", "canteen:menu"))
    await message.answer(
        "\n\n".join(menu_text(m, show_status=False) for m in menus),
        reply_markup=grid(buttons, columns=1),
    )


@router.callback_query(F.data.startswith("canteen:view:"))
async def on_menu_view(query: CallbackQuery, session: Any, user: Any) -> None:
    menu_id = int(query.data.split(":")[2])
    menu = await DailyMenuRepository.get(session, menu_id)
    if menu is None:
        await query.answer("Меню не найдено.", show_alert=True)
        return
    if not menu.is_published and not await _is_manager(session, user):
        await query.answer("Меню не найдено.", show_alert=True)
        return
    buttons = [("◀️ Назад", "canteen:menu")]
    if await _is_manager(session, user):
        buttons.insert(0, ("⚙️ Управление", "canteen:admin:menu"))
    await query.message.edit_text(menu_text(menu), reply_markup=grid(buttons, columns=1))
    await query.answer()


# ===========================================================================
# Admin menu
# ===========================================================================


@router.callback_query(F.data == "canteen:admin:menu")
async def on_admin_menu(query: CallbackQuery, session: Any, user: Any) -> None:
    await _require_manage(session, user)
    await query.message.edit_text(
        "🍽 <b>Столовая — администрирование</b>", reply_markup=admin_menu_keyboard()
    )
    await query.answer()


@router.message(Command("newmenu"))
async def on_newmenu_command(
    message: Message, session: Any, user: Any, state: FSMContext
) -> None:
    await _require_manage(session, user)
    await state.clear()
    await state.set_state(CreateMenuForm.date)
    await message.answer(
        "➕ <b>Новое меню</b>\n\nВведите дату меню в формате <b>ДД.ММ.ГГГГ</b>:",
        reply_markup=grid([("❌ Отмена", "canteen:fsm:cancel")], columns=1),
    )


@router.callback_query(F.data == "canteen:admin:create")
async def on_create(query: CallbackQuery, session: Any, user: Any, state: FSMContext) -> None:
    await _require_manage(session, user)
    await state.clear()
    await state.set_state(CreateMenuForm.date)
    await query.message.edit_text(
        "➕ <b>Новое меню</b>\n\nВведите дату меню в формате <b>ДД.ММ.ГГГГ</b>:",
        reply_markup=grid([("❌ Отмена", "canteen:fsm:cancel")], columns=1),
    )
    await query.answer()


@router.callback_query(F.data == "canteen:fsm:cancel")
async def on_cancel(query: CallbackQuery, session: Any, user: Any, state: FSMContext) -> None:
    await state.clear()
    await query.message.edit_text(
        "Действие отменено.", reply_markup=admin_menu_keyboard()
    )
    await query.answer()


@router.message(CreateMenuForm.date)
async def on_create_date(message: Message, state: FSMContext) -> None:
    day = _parse_date(message.text or "")
    await state.update_data(menu_date=day.isoformat())
    await state.set_state(CreateMenuForm.title)
    await message.answer("Введите заголовок меню (например, «Меню дня»):")


@router.message(CreateMenuForm.title)
async def on_create_title(message: Message, state: FSMContext) -> None:
    await state.update_data(title=(message.text or "").strip())
    await state.set_state(CreateMenuForm.description)
    await message.answer("Введите описание меню или отправьте <b>-</b>, чтобы пропустить:")


@router.message(CreateMenuForm.description)
async def on_create_description(
    message: Message, session: Any, state: FSMContext
) -> None:
    text = (message.text or "").strip()
    await state.update_data(
        description="" if text == "-" else text, items=[], selected_groups=[]
    )
    await state.set_state(CreateMenuForm.groups)
    groups = await GroupRepository.list_groups(session, limit=100)
    if not groups:
        await state.clear()
        await message.answer("Сначала создайте хотя бы одну группу.")
        return
    await message.answer(
        "Выберите группы, которым доступно меню:",
        reply_markup=groups_keyboard(groups, set(), "canteen:fsm:group"),
    )


@router.callback_query(CreateMenuForm.groups, F.data.startswith("canteen:fsm:group:"))
async def on_toggle_group(query: CallbackQuery, session: Any, state: FSMContext) -> None:
    group_id = int(query.data.split(":")[3])
    data = await state.get_data()
    selected = set(data.get("selected_groups", []))
    if group_id in selected:
        selected.discard(group_id)
    else:
        selected.add(group_id)
    await state.update_data(selected_groups=sorted(selected))
    groups = await GroupRepository.list_groups(session, limit=100)
    await query.message.edit_reply_markup(
        reply_markup=groups_keyboard(groups, selected, "canteen:fsm:group")
    )
    await query.answer()


@router.callback_query(CreateMenuForm.groups, F.data == "canteen:fsm:groups_done")
async def on_groups_done(query: CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()
    if not data.get("selected_groups"):
        await query.answer("Выберите хотя бы одну группу.", show_alert=True)
        return
    await state.set_state(CreateMenuForm.meal_type)
    await query.message.edit_text(
        "Добавьте блюда. Выберите приём пищи:",
        reply_markup=meal_type_keyboard(),
    )
    await query.answer()


@router.callback_query(CreateMenuForm.meal_type, F.data.startswith("canteen:fsm:meal:"))
async def on_pick_meal(query: CallbackQuery, state: FSMContext) -> None:
    meal = query.data.split(":")[3]
    await state.update_data(current_meal=meal)
    await state.set_state(CreateMenuForm.dish_title)
    await query.message.edit_text(
        f"{meal_title(meal)}: введите название блюда:",
        reply_markup=grid([("❌ Отмена", "canteen:fsm:cancel")], columns=1),
    )
    await query.answer()


@router.message(CreateMenuForm.dish_title)
async def on_dish_title(message: Message, state: FSMContext) -> None:
    title = (message.text or "").strip()
    if not title:
        await message.answer("Название не может быть пустым.")
        return
    await state.update_data(dish_title=title)
    await state.set_state(CreateMenuForm.dish_description)
    await message.answer("Введите описание блюда или отправьте <b>-</b>:")


@router.message(CreateMenuForm.dish_description)
async def on_dish_description(message: Message, state: FSMContext) -> None:
    text = (message.text or "").strip()
    data = await state.get_data()
    description = "" if text == "-" else text
    items = list(data.get("items", []))
    items.append(
        {
            "meal_type": data.get("current_meal"),
            "title": data.get("dish_title"),
            "description": description,
        }
    )
    await state.update_data(items=items, dish_title=None, current_meal=None)
    await state.set_state(CreateMenuForm.more_dishes)
    await message.answer(
        f"Блюд добавлено: {len(items)}.", reply_markup=more_dishes_keyboard()
    )


@router.callback_query(CreateMenuForm.more_dishes, F.data == "canteen:fsm:add_dish")
async def on_add_dish(query: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(CreateMenuForm.meal_type)
    await query.message.edit_text(
        "Выберите приём пищи для следующего блюда:", reply_markup=meal_type_keyboard()
    )
    await query.answer()


@router.callback_query(CreateMenuForm.more_dishes, F.data == "canteen:fsm:dishes_done")
async def on_dishes_done(query: CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()
    items = list(data.get("items", []))
    if not items:
        await query.answer("Добавьте хотя бы одно блюдо.", show_alert=True)
        return
    await state.set_state(CreateMenuForm.publish)
    lines = [
        "🍽 <b>Предпросмотр меню</b>",
        f"📅 {format_date(date.fromisoformat(data['menu_date']))}",
        f"Заголовок: {data.get('title') or '—'}",
        "",
    ]
    for item in items:
        lines.append(
            f"• <b>{meal_title(item['meal_type'])}</b>: {item['title']}"
            + (f" — {item['description']}" if item.get("description") else "")
        )
    lines.append("")
    lines.append("Опубликовать меню сейчас?")
    await query.message.edit_text(
        "\n".join(lines), reply_markup=publish_choice_keyboard()
    )
    await query.answer()


@router.callback_query(CreateMenuForm.publish, F.data == "canteen:fsm:publish_yes")
async def on_publish_yes(query: CallbackQuery, session: Any, user: Any, state: FSMContext) -> None:
    await _finalize_create(query, session, user, state, is_published=True)


@router.callback_query(CreateMenuForm.publish, F.data == "canteen:fsm:publish_no")
async def on_publish_no(query: CallbackQuery, session: Any, user: Any, state: FSMContext) -> None:
    await _finalize_create(query, session, user, state, is_published=False)


async def _finalize_create(
    query: CallbackQuery, session: Any, user: Any, state: FSMContext, *, is_published: bool
) -> None:
    data = await state.get_data()
    await state.clear()
    kwargs = {
        "menu_date": date.fromisoformat(data["menu_date"]),
        "title": data.get("title") or "",
        "description": data.get("description") or "",
        "group_ids": list(data.get("selected_groups") or []),
        "created_by": user.id,
        "items": list(data.get("items") or []),
        "is_published": is_published,
    }
    try:
        menu = await canteen_service.create_menu(session, **kwargs)
    except CanteenConflictError:
        menu = await canteen_service.create_menu(session, allow_conflicts=True, **kwargs)
    suffix = " и опубликовано" if is_published else " (черновик)"
    await query.message.edit_text(
        f"✅ Меню создано{suffix}.\n\n{menu_text(menu)}",
        reply_markup=admin_menu_keyboard(),
    )
    await query.answer()


# ===========================================================================
# Admin: list / view
# ===========================================================================


@router.callback_query(F.data == "canteen:admin:all")
async def on_admin_all(query: CallbackQuery, session: Any, user: Any) -> None:
    await _require_manage(session, user)
    menus = await DailyMenuRepository.list_menus(
        session, include_unpublished=True, limit=50
    )
    if not menus:
        await query.message.edit_text("Меню ещё нет.", reply_markup=admin_menu_keyboard())
        await query.answer()
        return
    lines = ["📋 <b>Все меню</b>", ""]
    for menu in menus:
        lines.append(menu_summary(menu))
    lines.append("")
    lines.append("Выберите меню для просмотра:")
    await query.message.edit_text(
        "\n".join(lines),
        reply_markup=menu_picker_keyboard(menus, "canteen:admin:view"),
    )
    await query.answer()


@router.callback_query(F.data == "canteen:admin:today")
async def on_admin_today(query: CallbackQuery, session: Any, user: Any) -> None:
    await _require_manage(session, user)
    today = date.today()
    menus = await DailyMenuRepository.list_for_date(
        session, today, include_unpublished=True
    )
    if not menus:
        await query.message.edit_text("На сегодня меню нет.", reply_markup=admin_menu_keyboard())
        await query.answer()
        return
    lines = [f"📅 <b>Меню на сегодня ({format_date(today)})</b>", ""]
    for menu in menus:
        lines.append(menu_text(menu))
        lines.append("")
    await query.message.edit_text("\n".join(lines), reply_markup=admin_menu_keyboard())
    await query.answer()


@router.callback_query(F.data.startswith("canteen:admin:view:"))
async def on_admin_view(query: CallbackQuery, session: Any, user: Any) -> None:
    await _require_manage(session, user)
    menu_id = int(query.data.split(":")[3])
    menu = await DailyMenuRepository.get(session, menu_id)
    if menu is None:
        await query.answer("Меню не найдено.", show_alert=True)
        return
    buttons: list[tuple[str, str]] = []
    if not menu.is_published:
        buttons.append(("🔔 Опубликовать", f"canteen:admin:publish:{menu.id}"))
    buttons.append(("✏️ Редактировать", f"canteen:admin:edit:{menu.id}"))
    buttons.append(("🗓 На несколько дней", f"canteen:admin:range_menu:{menu.id}"))
    if menu.is_published:
        buttons.append(("📣 Срочное объявление", f"canteen:admin:urgent:{menu.id}"))
        buttons.append(("🗑 Убрать из показа", f"canteen:admin:unpublish:{menu.id}"))
    buttons.append(("◀️ Назад", "canteen:admin:all"))
    await query.message.edit_text(menu_text(menu), reply_markup=grid(buttons, columns=1))
    await query.answer()


# ===========================================================================
# Admin: publish
# ===========================================================================


@router.callback_query(F.data == "canteen:admin:publish")
async def on_publish_list(query: CallbackQuery, session: Any, user: Any) -> None:
    await _require_manage(session, user)
    menus = await DailyMenuRepository.list_menus(
        session, include_unpublished=True, limit=50
    )
    drafts = [m for m in menus if not m.is_published]
    if not drafts:
        await query.message.edit_text(
            "Черновиков нет.", reply_markup=admin_menu_keyboard()
        )
        await query.answer()
        return
    await query.message.edit_text(
        "🔔 <b>Выберите меню для публикации</b>",
        reply_markup=menu_picker_keyboard(drafts, "canteen:admin:publish"),
    )
    await query.answer()


@router.callback_query(F.data.startswith("canteen:admin:publish:"))
async def on_publish_menu(query: CallbackQuery, session: Any, user: Any) -> None:
    await _require_manage(session, user)
    menu_id = int(query.data.split(":")[3])
    menu = await DailyMenuRepository.get(session, menu_id)
    if menu is None:
        await query.answer("Меню не найдено.", show_alert=True)
        return
    menu = await canteen_service.publish_menu(session, menu, actor_id=user.id)
    await query.message.edit_text(
        f"✅ Меню опубликовано.\n\n{menu_text(menu)}",
        reply_markup=admin_menu_keyboard(),
    )
    await query.answer()


@router.callback_query(F.data == "canteen:admin:publish_range")
async def on_range_list(query: CallbackQuery, session: Any, user: Any) -> None:
    await _require_manage(session, user)
    menus = await DailyMenuRepository.list_menus(session, limit=50)
    if not menus:
        await query.message.edit_text(
            "Нет опубликованных меню для копирования.",
            reply_markup=admin_menu_keyboard(),
        )
        await query.answer()
        return
    await query.message.edit_text(
        "🗓 <b>Выберите меню-образец</b>",
        reply_markup=menu_picker_keyboard(menus, "canteen:admin:range_menu"),
    )
    await query.answer()


@router.callback_query(F.data.startswith("canteen:admin:range_menu:"))
async def on_range_menu(query: CallbackQuery, state: FSMContext) -> None:
    menu_id = int(query.data.split(":")[3])
    await state.update_data(source_menu_id=menu_id)
    await state.set_state(PublishRangeForm.start)
    await query.message.edit_text(
        "Введите дату начала периода в формате <b>ДД.ММ.ГГГГ</b>:",
        reply_markup=grid([("❌ Отмена", "canteen:fsm:cancel")], columns=1),
    )
    await query.answer()


@router.message(PublishRangeForm.start)
async def on_range_start(message: Message, state: FSMContext) -> None:
    start = _parse_date(message.text or "")
    await state.update_data(start=start.isoformat())
    await state.set_state(PublishRangeForm.end)
    await message.answer("Введите дату окончания периода в формате <b>ДД.ММ.ГГГГ</b>:")


@router.message(PublishRangeForm.end)
async def on_range_end(
    message: Message, session: Any, user: Any, state: FSMContext
) -> None:
    end = _parse_date(message.text or "")
    data = await state.get_data()
    await state.clear()
    source = await DailyMenuRepository.get(session, int(data["source_menu_id"]))
    if source is None:
        await message.answer("Меню-образец не найдено.")
        return
    try:
        created = await canteen_service.publish_menu_range(
            session,
            source,
            start_date=date.fromisoformat(data["start"]),
            end_date=end,
            actor_id=user.id,
        )
    except CanteenConflictError:
        await message.answer(
            "На некоторые дни уже есть опубликованное меню. "
            "Сначала уберите его из показа.",
            reply_markup=admin_menu_keyboard(),
        )
        return
    days = ", ".join(format_date(m.menu_date) for m in created)
    await message.answer(
        f"✅ Меню опубликовано на {len(created)} дн.: {days}",
        reply_markup=admin_menu_keyboard(),
    )


# ===========================================================================
# Admin: edit / urgent / unpublish
# ===========================================================================


@router.callback_query(F.data.startswith("canteen:admin:edit:"))
async def on_edit_menu(
    query: CallbackQuery, session: Any, user: Any, state: FSMContext
) -> None:
    await _require_manage(session, user)
    menu_id = int(query.data.split(":")[3])
    menu = await DailyMenuRepository.get(session, menu_id)
    if menu is None:
        await query.answer("Меню не найдено.", show_alert=True)
        return
    await state.update_data(edit_menu_id=menu.id)
    await state.set_state(EditMenuForm.title)
    await query.message.edit_text(
        f"✏️ Текущий заголовок: <b>{menu.title or '—'}</b>\n"
        "Введите новый заголовок:",
        reply_markup=grid([("❌ Отмена", "canteen:fsm:cancel")], columns=1),
    )
    await query.answer()


@router.message(EditMenuForm.title)
async def on_edit_title(message: Message, state: FSMContext) -> None:
    await state.update_data(edit_title=(message.text or "").strip())
    await state.set_state(EditMenuForm.description)
    await message.answer(
        "Введите новое описание или <b>-</b>, чтобы оставить пустым:"
    )


@router.message(EditMenuForm.description)
async def on_edit_description(
    message: Message, session: Any, user: Any, state: FSMContext
) -> None:
    text = (message.text or "").strip()
    data = await state.get_data()
    await state.clear()
    menu = await DailyMenuRepository.get(session, int(data["edit_menu_id"]))
    if menu is None:
        await message.answer("Меню не найдено.")
        return
    menu = await canteen_service.update_menu(
        session,
        menu,
        title=data.get("edit_title") or "",
        description="" if text == "-" else text,
        group_ids=[g.id for g in menu.groups],
        actor_id=user.id,
    )
    await message.answer(
        f"✅ Меню обновлено.\n\n{menu_text(menu)}",
        reply_markup=admin_menu_keyboard(),
    )


@router.callback_query(F.data.startswith("canteen:admin:urgent:"))
async def on_urgent_menu(query: CallbackQuery, state: FSMContext) -> None:
    menu_id = int(query.data.split(":")[3])
    await state.update_data(urgent_menu_id=menu_id)
    await state.set_state(UrgentForm.text)
    await query.message.edit_text(
        "📣 Введите текст срочного объявления о питании:",
        reply_markup=grid([("❌ Отмена", "canteen:fsm:cancel")], columns=1),
    )
    await query.answer()


@router.message(UrgentForm.text)
async def on_urgent_text(
    message: Message, session: Any, user: Any, state: FSMContext
) -> None:
    data = await state.get_data()
    await state.clear()
    menu = await DailyMenuRepository.get(session, int(data["urgent_menu_id"]))
    if menu is None:
        await message.answer("Меню не найдено.")
        return
    await canteen_service.set_urgent_announcement(
        session, menu, text=message.text or "", actor_id=user.id
    )
    await message.answer(
        "✅ Объявление отправлено группам меню.",
        reply_markup=admin_menu_keyboard(),
    )


@router.callback_query(F.data.startswith("canteen:admin:unpublish:"))
async def on_unpublish(query: CallbackQuery, session: Any, user: Any) -> None:
    await _require_manage(session, user)
    menu_id = int(query.data.split(":")[3])
    menu = await DailyMenuRepository.get(session, menu_id)
    if menu is None:
        await query.answer("Меню не найдено.", show_alert=True)
        return
    await canteen_service.delete_menu(
        session, menu, actor_id=user.id, reason="Снято администратором."
    )
    await query.message.edit_text(
        "🗑 Меню убрано из показа.", reply_markup=admin_menu_keyboard()
    )
    await query.answer()
