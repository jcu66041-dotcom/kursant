"""Shared exception hierarchy for DutyNotify.

Using a small, well-defined exception tree lets middlewares translate errors
into friendly Telegram messages and lets services stay decoupled from aiogram.
"""

from __future__ import annotations


class AppError(Exception):
    """Base class for all expected application errors."""

    #: Message shown to the user when the error bubbles to a Telegram handler.
    user_message: str = "Произошла ошибка. Попробуйте ещё раз."

    def __init__(self, message: str | None = None, *, user_message: str | None = None) -> None:
        super().__init__(message or user_message or self.user_message)
        if user_message is not None:
            self.user_message = user_message


class NotFoundError(AppError):
    user_message = "Объект не найден."


class PermissionDeniedError(AppError):
    user_message = "У вас недостаточно прав для этого действия."


class ValidationError(AppError):
    user_message = "Некорректные данные."


class DuplicateError(AppError):
    user_message = "Такая запись уже существует."


class ModuleError(AppError):
    """Base class for module-system errors."""

    user_message = "Ошибка модуля."


class ModuleNotFoundError(ModuleError):
    user_message = "Модуль не найден."


class ModuleDisabledError(ModuleError):
    user_message = "Модуль отключён."


class EventError(AppError):
    """Base class for event-bus errors."""


class OutboxDeliveryError(AppError):
    """A domain event could not be dispatched to subscribers."""


class TelegramDeliveryError(AppError):
    """A Telegram message could not be delivered."""
