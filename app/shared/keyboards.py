"""Reusable aiogram keyboard builders (no business logic)."""

from __future__ import annotations

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder


def grid(buttons: list[tuple[str, str]], *, columns: int = 2) -> InlineKeyboardMarkup:
    """Build an inline keyboard from ``(text, callback_data)`` pairs."""
    builder = InlineKeyboardBuilder()
    for text, callback in buttons:
        builder.add(InlineKeyboardButton(text=text, callback_data=callback))
    builder.adjust(columns)
    return builder.as_markup()


def with_back(buttons: list[tuple[str, str]], back_callback: str) -> InlineKeyboardMarkup:
    """Build a keyboard and append a single "back" button row."""
    markup = grid(buttons)
    markup.inline_keyboard.append(
        [InlineKeyboardButton(text="◀️ Назад", callback_data=back_callback)]
    )
    return markup
