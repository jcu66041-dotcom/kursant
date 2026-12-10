"""Translate unhandled exceptions into friendly Telegram replies."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import Message, TelegramObject

from app.core.exceptions import AppError
from app.core.logging import get_logger

logger = get_logger(__name__)


class ErrorHandlerMiddleware(BaseMiddleware):
    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        try:
            return await handler(event, data)
        except AppError as exc:
            logger.info("Expected error: %s", exc)
            if isinstance(event, Message):
                await event.answer(exc.user_message)
        except Exception:  # noqa: BLE001 - last-resort safety net
            logger.exception("Unhandled error while processing update")
            if isinstance(event, Message):
                await event.answer("⚠️ Произошла непредвиденная ошибка. Попробуйте позже.")
            raise
        return None
