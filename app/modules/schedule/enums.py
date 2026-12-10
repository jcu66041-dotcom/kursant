"""Schedule module enumerations."""

from __future__ import annotations

from enum import StrEnum


class ScheduleType(StrEnum):
    LECTURE = "lecture"
    PRACTICE = "practice"
    LAB = "lab"
    EXAM = "exam"
    CONSULTATION = "consultation"


#: Human-readable labels for schedule types (used in UI).
SCHEDULE_TYPE_LABELS: dict[str, str] = {
    ScheduleType.LECTURE: "Лекция",
    ScheduleType.PRACTICE: "Практика",
    ScheduleType.LAB: "Лабораторная",
    ScheduleType.EXAM: "Экзамен",
    ScheduleType.CONSULTATION: "Консультация",
}
