"""Canteen module enumerations."""

from __future__ import annotations

from enum import StrEnum


class MealType(StrEnum):
    BREAKFAST = "breakfast"
    LUNCH = "lunch"
    DINNER = "dinner"


#: Human-readable labels for meal types.
MEAL_TYPE_LABELS: dict[str, str] = {
    MealType.BREAKFAST: "Завтрак",
    MealType.LUNCH: "Обед",
    MealType.DINNER: "Ужин",
}

#: Default order of meals in the menu.
MEAL_TYPE_ORDER: dict[str, int] = {
    MealType.BREAKFAST: 1,
    MealType.LUNCH: 2,
    MealType.DINNER: 3,
}
