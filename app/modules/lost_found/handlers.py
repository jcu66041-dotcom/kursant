"""Lost & found Telegram handlers: user announcements, moderation and responses."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from app.core.authorization import has_permission
from app.core.exceptions import PermissionDeniedError, ValidationError
from app.modules.lost_found.enums import (
    CATEGORY_LABELS,
)
from app.modules.lost_found.keyboards import (
    admin_menu_keyboard,
    browse_keyboard,
    category_keyboard,
    confirm_keyboard,
    consent_keyboard,
    item_keyboard,
    item_picker_keyboard,
    moderation_keyboard,
    photo_keyboard,
    user_menu_keyboard,
)
from app.modules.lost_found.repositories import (
    LostFoundRepository,
)
from app.modules.lost_found.services import lost_found_service
from app.modules.lost_found.texts import (
    category_label,
    item_detail,
    item_summary,
    response_text,
)
from app.shared.keyboards import grid

router = Router(name="lost_found")


class CreateItemForm(StatesGroup):
    title = State()
    description = State()
    category = State()
    event_date = State()
    location = State()
    photo = State()
    consent = State()
    contact = State()
    confirm = State()


class RespondForm(StatesGroup):
    message = State()


class EditItemForm(StatesGroup):
    title = State()
    description = State()


class ModerationReasonForm(StatesGroup):
    reason = State()


async def _require_moderator(session: Any, user: Any) -> None:
    if user.is_superadmin or await has_permission(session, user, "lost_found.manage"):
        return
    raise PermissionDeniedError()


async def _is_moderator(session: Any, user: Any) -> bool:
    return user.is_superadmin or await has_permission(session, user, "lost_found.manage")


def _parse_date(text: str) -> date:
    raw = text.strip()
    for fmt in ("%d.%m.%Y", "%d.%m.%y", "%Y-%m-%d"):
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            continue
    raise ValidationError("Введите дату в формате ДД.ММ.ГГГГ.")


def _preview(data: dict[str, Any]) -> str:
    type_label = "🔎 Найдено" if data.get("item_type") == "found" else "🆘 Потеряно"
    return (
        "<b>Проверьте объявление</b>\n\n"
        f"{type_label}: {data.get('title')}\n"
        f"Категория: {CATEGORY_LABELS.get(data.get('category'), data.get('category'))}\n"
        f"📅 {data.get('event_date')}\n"
        f"📍 {data.get('location') or '—'}\n\n"
        f"{data.get('description') or 'Без описания'}\n\n"
        + ("📷 Фото приложено\n" if data.get("photo_file_id") else "")
        + (
            "📞 Контакт можно показать откликнувшимся.\n"
            if data.get("contact_consent")
            else "🔒 Контакт скрыт, связь через бота.\n"
        )
        + "\nПосле проверки модератором объявление будет опубликовано."
    )


# ===========================================================================
# User menu
# ===========================================================================


@router.callback_query(F.data == "lost_found:menu")
async def on_menu(query: CallbackQuery, session: Any, user: Any) -> None:
    is_mod = await _is_moderator(session, user)
    markup = user_menu_keyboard()
    if is_mod:
        from aiogram.types import InlineKeyboardButton

        markup.inline_keyboard.append(
            [
                InlineKeyboardButton(
                    text="🛠 Модерация", callback_data="lost_found:admin:menu"
                )
            ]
        )
    await query.message.edit_text(
        "🔎 <b>Бюро находок</b>\n\n"
        "Сообщите о находке или потере, просматривайте объявления и "
        "отвечайте через бота — контакты не публикуются без согласия.",
        reply_markup=markup,
    )
    await query.answer()


@router.message(Command("lost_found"))
async def on_command(message: Message, session: Any, user: Any) -> None:
    is_mod = await _is_moderator(session, user)
    markup = user_menu_keyboard()
    if is_mod:
        from aiogram.types import InlineKeyboardButton

        markup.inline_keyboard.append(
            [
                InlineKeyboardButton(
                    text="🛠 Модерация", callback_data="lost_found:admin:menu"
                )
            ]
        )
    await message.answer("🔎 <b>Бюро находок</b>", reply_markup=markup)


@router.callback_query(F.data == "lost_found:browse")
async def on_browse_all(query: CallbackQuery, session: Any) -> None:
    await _show_browse(query, session, item_type=None)


@router.callback_query(F.data == "lost_found:browse:found")
async def on_browse_found(query: CallbackQuery, session: Any) -> None:
    await _show_browse(query, session, item_type="found")


@router.callback_query(F.data == "lost_found:browse:lost")
async def on_browse_lost(query: CallbackQuery, session: Any) -> None:
    await _show_browse(query, session, item_type="lost")


async def _show_browse(query: CallbackQuery, session: Any, *, item_type: str | None) -> None:
    items = await LostFoundRepository.list_public(session, item_type=item_type)
    if not items:
        await query.message.edit_text(
            "Объявлений пока нет.", reply_markup=browse_keyboard()
        )
        await query.answer()
        return
    lines = ["🔎 <b>Объявления бюро находок</b>", ""]
    buttons: list[tuple[str, str]] = []
    for item in items:
        lines.append(item_summary(item))
        lines.append("")
        buttons.append((f"👁 {item.title}", f"lost_found:view:{item.id}"))
    buttons.append(("◀️ Назад", "lost_found:menu"))
    await query.message.edit_text(
        "\n".join(lines).strip(), reply_markup=grid(buttons, columns=1)
    )
    await query.answer()


@router.callback_query(F.data.startswith("lost_found:view:"))
async def on_view_item(query: CallbackQuery, session: Any, user: Any) -> None:
    item_id = int(query.data.split(":")[2])
    item = await LostFoundRepository.get(session, item_id)
    if item is None:
        await query.answer("Объявление не найдено.", show_alert=True)
        return
    is_mod = await _is_moderator(session, user)
    if not item.is_public and item.reporter_id != user.id and not is_mod:
        await query.answer("Объявление недоступно.", show_alert=True)
        return
    text = item_detail(item, show_private=is_mod)
    await query.message.edit_text(
        text, reply_markup=item_keyboard(item, is_moderator=is_mod)
    )
    await query.answer()


@router.callback_query(F.data == "lost_found:my")
async def on_my_items(query: CallbackQuery, session: Any, user: Any) -> None:
    items = await LostFoundRepository.list_for_user(session, user.id)
    if not items:
        await query.message.edit_text(
            "У вас пока нет объявлений.", reply_markup=user_menu_keyboard()
        )
        await query.answer()
        return
    lines = ["📄 <b>Мои объявления</b>", ""]
    for item in items:
        lines.append(item_summary(item))
        lines.append("")
    await query.message.edit_text(
        "\n".join(lines).strip(),
        reply_markup=item_picker_keyboard(items, "lost_found:view"),
    )
    await query.answer()


# ===========================================================================
# Create announcement
# ===========================================================================


@router.callback_query(F.data == "lost_found:create:found")
async def on_create_found(
    query: CallbackQuery, session: Any, user: Any, state: FSMContext
) -> None:
    await _start_create(query, state, "found")


@router.callback_query(F.data == "lost_found:create:lost")
async def on_create_lost(
    query: CallbackQuery, session: Any, user: Any, state: FSMContext
) -> None:
    await _start_create(query, state, "lost")


@router.message(Command("lost"))
async def on_lost_command(message: Message, state: FSMContext) -> None:
    await state.clear()
    await state.update_data(item_type="lost")
    await state.set_state(CreateItemForm.title)
    await message.answer("🆘 <b>Потерянная вещь</b>\n\nВведите название вещи:")


@router.message(Command("found"))
async def on_found_command(message: Message, state: FSMContext) -> None:
    await state.clear()
    await state.update_data(item_type="found")
    await state.set_state(CreateItemForm.title)
    await message.answer("🔎 <b>Найденная вещь</b>\n\nВведите название вещи:")


async def _start_create(query: CallbackQuery, state: FSMContext, item_type: str) -> None:
    await state.clear()
    await state.update_data(item_type=item_type)
    await state.set_state(CreateItemForm.title)
    title = "🔎 Найденная вещь" if item_type == "found" else "🆘 Потерянная вещь"
    await query.message.edit_text(
        f"<b>{title}</b>\n\nВведите название вещи:",
        reply_markup=grid([("❌ Отмена", "lost_found:fsm:cancel")], columns=1),
    )
    await query.answer()


@router.callback_query(F.data == "lost_found:fsm:cancel")
async def on_cancel(query: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await query.message.edit_text("Действие отменено.", reply_markup=user_menu_keyboard())
    await query.answer()


@router.message(CreateItemForm.title)
async def on_title(message: Message, state: FSMContext) -> None:
    title = (message.text or "").strip()
    if not title:
        await message.answer("Название не может быть пустым.")
        return
    await state.update_data(title=title)
    await state.set_state(CreateItemForm.description)
    await message.answer("Введите описание (или <b>-</b>, чтобы пропустить):")


@router.message(CreateItemForm.description)
async def on_description(message: Message, state: FSMContext) -> None:
    text = (message.text or "").strip()
    await state.update_data(description="" if text == "-" else text)
    await state.set_state(CreateItemForm.category)
    await message.answer("Выберите категорию:", reply_markup=category_keyboard())


@router.callback_query(CreateItemForm.category, F.data.startswith("lost_found:fsm:category:"))
async def on_category(query: CallbackQuery, state: FSMContext) -> None:
    category = query.data.split(":")[3]
    await state.update_data(category=category)
    await state.set_state(CreateItemForm.event_date)
    await query.message.edit_text(
        f"Категория: {category_label(category)}\n\n"
        "Введите дату потери/находки в формате <b>ДД.ММ.ГГГГ</b>:",
        reply_markup=grid([("❌ Отмена", "lost_found:fsm:cancel")], columns=1),
    )
    await query.answer()


@router.message(CreateItemForm.event_date)
async def on_event_date(message: Message, state: FSMContext) -> None:
    day = _parse_date(message.text or "")
    if day > date.today():
        raise ValidationError("Дата не может быть в будущем.")
    await state.update_data(event_date=day.isoformat())
    await state.set_state(CreateItemForm.location)
    await message.answer("Укажите место потери/находки:")


@router.message(CreateItemForm.location)
async def on_location(message: Message, state: FSMContext) -> None:
    await state.update_data(location=(message.text or "").strip())
    await state.set_state(CreateItemForm.photo)
    await message.answer(
        "Пришлите фотографию вещи или нажмите «Без фото»:",
        reply_markup=photo_keyboard(),
    )


@router.message(CreateItemForm.photo, F.photo)
async def on_photo(message: Message, state: FSMContext) -> None:
    file_id = message.photo[-1].file_id
    await state.update_data(photo_file_id=file_id)
    await state.set_state(CreateItemForm.consent)
    await message.answer(
        "Разрешить показывать ваш контакт откликнувшимся? "
        "Если нет — связь будет только через бота.",
        reply_markup=consent_keyboard(),
    )


@router.callback_query(CreateItemForm.photo, F.data == "lost_found:fsm:skip_photo")
async def on_skip_photo(query: CallbackQuery, state: FSMContext) -> None:
    await state.update_data(photo_file_id=None)
    await state.set_state(CreateItemForm.consent)
    await query.message.edit_text(
        "Разрешить показывать ваш контакт откликнувшимся?",
        reply_markup=consent_keyboard(),
    )
    await query.answer()


@router.message(CreateItemForm.photo)
async def on_photo_text(message: Message, state: FSMContext) -> None:
    await state.update_data(photo_file_id=None)
    await state.set_state(CreateItemForm.consent)
    await message.answer(
        "Фото не приложено. Разрешить показывать ваш контакт откликнувшимся?",
        reply_markup=consent_keyboard(),
    )


@router.callback_query(CreateItemForm.consent, F.data == "lost_found:fsm:consent:no")
async def on_consent_no(query: CallbackQuery, state: FSMContext) -> None:
    await state.update_data(contact_consent=False, contact=None)
    await _show_preview(query, state)


@router.callback_query(CreateItemForm.consent, F.data == "lost_found:fsm:consent:yes")
async def on_consent_yes(query: CallbackQuery, state: FSMContext) -> None:
    await state.update_data(contact_consent=True)
    await state.set_state(CreateItemForm.contact)
    await query.message.edit_text(
        "Введите контакт для связи (телефон или @username).\n"
        "Он будет показан только тем, кто откликнется на объявление.",
        reply_markup=grid([("❌ Отмена", "lost_found:fsm:cancel")], columns=1),
    )
    await query.answer()


@router.message(CreateItemForm.contact)
async def on_contact(message: Message, state: FSMContext) -> None:
    contact = (message.text or "").strip()
    if not contact:
        await message.answer("Контакт не может быть пустым.")
        return
    await state.update_data(contact=contact)
    await _show_preview(message, state)


async def _show_preview(target: Message | CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()
    await state.set_state(CreateItemForm.confirm)
    text = _preview(data)
    if isinstance(target, CallbackQuery):
        await target.message.edit_text(text, reply_markup=confirm_keyboard())
        await target.answer()
    else:
        await target.answer(text, reply_markup=confirm_keyboard())


@router.callback_query(CreateItemForm.confirm, F.data == "lost_found:fsm:submit")
async def on_submit(query: CallbackQuery, session: Any, user: Any, state: FSMContext) -> None:
    data = await state.get_data()
    await state.clear()
    await lost_found_service.create_item(
        session,
        item_type=data["item_type"],
        title=data["title"],
        description=data.get("description") or "",
        category=data["category"],
        event_date=date.fromisoformat(data["event_date"]),
        location=data.get("location") or "",
        reporter_id=user.id,
        photo_file_id=data.get("photo_file_id"),
        contact=data.get("contact"),
        contact_consent=bool(data.get("contact_consent")),
    )
    await query.message.edit_text(
        "✅ Объявление отправлено на модерацию.\n"
        "После проверки оно появится в списке, а вам придёт уведомление.",
        reply_markup=user_menu_keyboard(),
    )
    await query.answer()


# ===========================================================================
# Responses
# ===========================================================================


@router.callback_query(F.data.startswith("lost_found:respond:"))
async def on_respond(query: CallbackQuery, session: Any, user: Any, state: FSMContext) -> None:
    item_id = int(query.data.split(":")[2])
    item = await LostFoundRepository.get(session, item_id)
    if item is None or not item.can_respond:
        await query.answer("На это объявление нельзя ответить.", show_alert=True)
        return
    if item.reporter_id == user.id:
        await query.answer("Это ваше объявление.", show_alert=True)
        return
    await state.clear()
    await state.update_data(respond_item_id=item.id)
    await state.set_state(RespondForm.message)
    await query.message.edit_text(
        f"💬 <b>Обращение по объявлению</b>\n«{item.title}»\n\n"
        "Напишите сообщение автору. Ваши личные контакты не публикуются.",
        reply_markup=grid([("❌ Отмена", "lost_found:fsm:cancel")], columns=1),
    )
    await query.answer()


@router.message(RespondForm.message)
async def on_response_message(
    message: Message, session: Any, user: Any, state: FSMContext
) -> None:
    data = await state.get_data()
    await state.clear()
    item = await LostFoundRepository.get(session, int(data["respond_item_id"]))
    if item is None:
        await message.answer("Объявление не найдено.")
        return
    name = " ".join(part for part in (user.first_name, user.last_name) if part)
    await lost_found_service.respond(
        session,
        item,
        sender_id=user.id,
        message=message.text or "",
        sender_name=name,
        sender_username=user.username,
    )
    await message.answer(
        "✅ Сообщение отправлено автору через бота.",
        reply_markup=user_menu_keyboard(),
    )


# ===========================================================================
# Moderation
# ===========================================================================


@router.callback_query(F.data == "lost_found:admin:menu")
async def on_admin_menu(query: CallbackQuery, session: Any, user: Any) -> None:
    await _require_moderator(session, user)
    await query.message.edit_text(
        "🛠 <b>Бюро находок — модерация</b>", reply_markup=admin_menu_keyboard()
    )
    await query.answer()


@router.message(Command("lfmoderate"))
async def on_moderate_command(message: Message, session: Any, user: Any) -> None:
    await _require_moderator(session, user)
    await message.answer(
        "🛠 <b>Бюро находок — модерация</b>", reply_markup=admin_menu_keyboard()
    )


@router.callback_query(F.data == "lost_found:admin:pending")
async def on_pending(query: CallbackQuery, session: Any, user: Any) -> None:
    await _require_moderator(session, user)
    items = await LostFoundRepository.list_pending(session)
    if not items:
        await query.message.edit_text(
            "Объявлений на модерации нет.", reply_markup=admin_menu_keyboard()
        )
        await query.answer()
        return
    lines = ["⏳ <b>На модерации</b>", ""]
    for item in items:
        lines.append(item_summary(item))
        lines.append("")
    await query.message.edit_text(
        "\n".join(lines).strip(),
        reply_markup=item_picker_keyboard(
            items, "lost_found:admin:item", back="lost_found:admin:menu"
        ),
    )
    await query.answer()


@router.callback_query(F.data == "lost_found:admin:all")
async def on_admin_all(query: CallbackQuery, session: Any, user: Any) -> None:
    await _require_moderator(session, user)
    items = await LostFoundRepository.list_all(session, limit=50)
    if not items:
        await query.message.edit_text(
            "Объявлений нет.", reply_markup=admin_menu_keyboard()
        )
        await query.answer()
        return
    lines = ["📋 <b>Все объявления</b>", ""]
    for item in items:
        lines.append(item_summary(item))
        lines.append("")
    await query.message.edit_text(
        "\n".join(lines).strip(),
        reply_markup=item_picker_keyboard(
            items, "lost_found:admin:item", back="lost_found:admin:menu"
        ),
    )
    await query.answer()


@router.callback_query(F.data.startswith("lost_found:admin:item:"))
async def on_admin_item(query: CallbackQuery, session: Any, user: Any) -> None:
    await _require_moderator(session, user)
    item_id = int(query.data.split(":")[3])
    item = await LostFoundRepository.get(session, item_id)
    if item is None:
        await query.answer("Объявление не найдено.", show_alert=True)
        return
    await query.message.edit_text(
        item_detail(item, show_private=True), reply_markup=moderation_keyboard(item)
    )
    await query.answer()


async def _refresh_admin_item(query: CallbackQuery, item, message: str = "") -> None:
    text = item_detail(item, show_private=True)
    if message:
        text = f"{message}\n\n{text}"
    await query.message.edit_text(text, reply_markup=moderation_keyboard(item))
    await query.answer()


@router.callback_query(F.data.startswith("lost_found:admin:approve:"))
async def on_approve(query: CallbackQuery, session: Any, user: Any) -> None:
    await _require_moderator(session, user)
    item = await LostFoundRepository.get(session, int(query.data.split(":")[3]))
    if item is None:
        await query.answer("Объявление не найдено.", show_alert=True)
        return
    item = await lost_found_service.approve_item(session, item, moderator_id=user.id)
    await _refresh_admin_item(query, item, "✅ Объявление опубликовано.")


@router.callback_query(F.data.startswith("lost_found:admin:matched:"))
async def on_matched(query: CallbackQuery, session: Any, user: Any) -> None:
    await _require_moderator(session, user)
    item = await LostFoundRepository.get(session, int(query.data.split(":")[3]))
    if item is None:
        await query.answer("Объявление не найдено.", show_alert=True)
        return
    item = await lost_found_service.mark_matched(session, item, moderator_id=user.id)
    await _refresh_admin_item(query, item, "🤝 Отмечено совпадение.")


@router.callback_query(F.data.startswith("lost_found:admin:returned:"))
async def on_returned(query: CallbackQuery, session: Any, user: Any) -> None:
    await _require_moderator(session, user)
    item = await LostFoundRepository.get(session, int(query.data.split(":")[3]))
    if item is None:
        await query.answer("Объявление не найдено.", show_alert=True)
        return
    item = await lost_found_service.mark_returned(session, item, moderator_id=user.id)
    await _refresh_admin_item(query, item, "✅ Вещь возвращена владельцу.")


@router.callback_query(F.data.startswith("lost_found:admin:reject:"))
async def on_reject(query: CallbackQuery, session: Any, user: Any, state: FSMContext) -> None:
    await _require_moderator(session, user)
    item = await LostFoundRepository.get(session, int(query.data.split(":")[3]))
    if item is None:
        await query.answer("Объявление не найдено.", show_alert=True)
        return
    await state.clear()
    await state.update_data(moderation_item_id=item.id, moderation_action="reject")
    await state.set_state(ModerationReasonForm.reason)
    await query.message.edit_text(
        "⛔ Укажите причину отклонения:",
        reply_markup=grid([("❌ Отмена", "lost_found:fsm:cancel")], columns=1),
    )
    await query.answer()


@router.callback_query(F.data.startswith("lost_found:admin:close:"))
async def on_close(query: CallbackQuery, session: Any, user: Any, state: FSMContext) -> None:
    await _require_moderator(session, user)
    item = await LostFoundRepository.get(session, int(query.data.split(":")[3]))
    if item is None:
        await query.answer("Объявление не найдено.", show_alert=True)
        return
    await state.clear()
    await state.update_data(moderation_item_id=item.id, moderation_action="close")
    await state.set_state(ModerationReasonForm.reason)
    await query.message.edit_text(
        "🔒 Укажите причину закрытия (или <b>-</b>):",
        reply_markup=grid([("❌ Отмена", "lost_found:fsm:cancel")], columns=1),
    )
    await query.answer()


@router.callback_query(F.data.startswith("lost_found:admin:hide:"))
async def on_hide(query: CallbackQuery, session: Any, user: Any) -> None:
    await _require_moderator(session, user)
    item = await LostFoundRepository.get(session, int(query.data.split(":")[3]))
    if item is None:
        await query.answer("Объявление не найдено.", show_alert=True)
        return
    item = await lost_found_service.hide_item(
        session, item, moderator_id=user.id, reason="Скрыто модератором."
    )
    await _refresh_admin_item(query, item, "🙈 Объявление скрыто.")


@router.message(ModerationReasonForm.reason)
async def on_moderation_reason(
    message: Message, session: Any, user: Any, state: FSMContext
) -> None:
    data = await state.get_data()
    await state.clear()
    item = await LostFoundRepository.get(session, int(data["moderation_item_id"]))
    if item is None:
        await message.answer("Объявление не найдено.")
        return
    reason = (message.text or "").strip()
    if reason == "-":
        reason = ""
    if data.get("moderation_action") == "reject":
        item = await lost_found_service.reject_item(
            session, item, moderator_id=user.id, reason=reason
        )
        prefix = "⛔ Объявление отклонено."
    else:
        item = await lost_found_service.close_item(
            session, item, moderator_id=user.id, reason=reason
        )
        prefix = "🔒 Объявление закрыто."
    await message.answer(
        f"{prefix}\n\n{item_detail(item, show_private=True)}",
        reply_markup=moderation_keyboard(item),
    )


@router.callback_query(F.data.startswith("lost_found:admin:edit:"))
async def on_edit(query: CallbackQuery, session: Any, user: Any, state: FSMContext) -> None:
    await _require_moderator(session, user)
    item = await LostFoundRepository.get(session, int(query.data.split(":")[3]))
    if item is None:
        await query.answer("Объявление не найдено.", show_alert=True)
        return
    await state.clear()
    await state.update_data(edit_item_id=item.id)
    await state.set_state(EditItemForm.title)
    await query.message.edit_text(
        f"✏️ Текущее название: <b>{item.title}</b>\nВведите новое название:"
    )
    await query.answer()


@router.message(EditItemForm.title)
async def on_edit_title(message: Message, state: FSMContext) -> None:
    await state.update_data(edit_title=(message.text or "").strip())
    await state.set_state(EditItemForm.description)
    await message.answer("Введите новое описание:")


@router.message(EditItemForm.description)
async def on_edit_description(
    message: Message, session: Any, user: Any, state: FSMContext
) -> None:
    data = await state.get_data()
    await state.clear()
    item = await LostFoundRepository.get(session, int(data["edit_item_id"]))
    if item is None:
        await message.answer("Объявление не найдено.")
        return
    item = await lost_found_service.update_item(
        session,
        item,
        title=data.get("edit_title") or item.title,
        description=(message.text or "").strip(),
        category=item.category,
        event_date=item.event_date,
        location=item.location,
        actor_id=user.id,
    )
    await message.answer(
        "✅ Объявление обновлено.",
        reply_markup=moderation_keyboard(item),
    )


@router.callback_query(F.data.startswith("lost_found:admin:history:"))
async def on_history(query: CallbackQuery, session: Any, user: Any) -> None:
    await _require_moderator(session, user)
    item_id = int(query.data.split(":")[3])
    entries = await lost_found_service.history(session, item_id)
    if not entries:
        await query.answer("История пуста.", show_alert=True)
        return
    lines = [f"🕓 <b>История объявления #{item_id}</b>", ""]
    for entry in entries:
        lines.append(f"{entry.created_at:%d.%m.%Y %H:%M} — {entry.action}")
    await query.message.edit_text(
        "\n".join(lines),
        reply_markup=grid(
            [("◀️ К объявлению", f"lost_found:admin:item:{item_id}")], columns=1
        ),
    )
    await query.answer()


@router.callback_query(F.data.startswith("lost_found:admin:responses:"))
async def on_responses(query: CallbackQuery, session: Any, user: Any) -> None:
    await _require_moderator(session, user)
    item_id = int(query.data.split(":")[3])
    item = await LostFoundRepository.get(session, item_id)
    if item is None:
        await query.answer("Объявление не найдено.", show_alert=True)
        return
    responses = await lost_found_service.get_item_responses(
        session, item, user_id=user.id, is_moderator=True, mark_read=True
    )
    if not responses:
        await query.answer("Обращений нет.", show_alert=True)
        return
    lines = [f"💬 <b>Обращения по «{item.title}»</b>", ""]
    for response in responses:
        lines.append(response_text(response))
        lines.append("")
    await query.message.edit_text(
        "\n".join(lines).strip(),
        reply_markup=grid(
            [("◀️ К объявлению", f"lost_found:admin:item:{item_id}")], columns=1
        ),
    )
    await query.answer()
