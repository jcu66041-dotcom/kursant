"""Resolve the Telegram user into a ``User`` and gate unregistered/blocked users.

The user is attached to the handler ``data`` as ``user``. Anyone who has not
run ``/start`` yet (and therefore has no DB row) is asked to do so — the bot
cannot DM a user before they start it, which is a hard Telegram requirement.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import Message, TelegramObject

from app.core.logging import get_logger
from app.users.repositories import UserRepository

logger = get_logger(__name__)

START_COMMANDS = {"start", "help"}


def _is_start_message(event: TelegramObject) -> bool:
    if not isinstance(event, Message) or not event.text:
        return False
    command = event.text.split()[0].lstrip("/")
    return command.split("@")[0] in START_COMMANDS


class UserMiddleware(BaseMiddleware):
    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        tg_user = data.get("event_from_user")
        if tg_user is None:  # non-user update (channel post, etc.)
            return await handler(event, data)

        session = data["session"]
        user = await UserRepository.get_by_telegram_id(session, tg_user.id)
        data["user"] = user

        if user is None and not _is_start_message(event):
            await event.answer(
                "👋 Добро пожаловать! Пожалуйста, сначала нажмите /start, "
                "чтобы зарегистрироваться."
            )
            return None

        if user is not None and user.is_blocked:
            await event.answer("⛔ Ваш доступ заблокирован. Обратитесь к администратору.")
            return None

        return await handler(event, data)
