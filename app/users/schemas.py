"""Pydantic schemas for user import and service return values."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class UserImportRow(BaseModel):
    """One row of a users CSV import.

    ``telegram_id`` is required; other columns are optional. The CSV header may
    use ``telegram_id`` / ``tg_id`` / ``id`` interchangeably.
    """

    model_config = ConfigDict(extra="ignore")

    telegram_id: int
    username: str | None = None
    first_name: str | None = None
    last_name: str | None = None
    group: str | None = None
    role: str | None = None

    @classmethod
    def from_mapping(cls, mapping: dict[str, str]) -> UserImportRow:
        raw = {k.strip().lower(): v.strip() for k, v in mapping.items()}
        tg = raw.get("telegram_id") or raw.get("tg_id") or raw.get("id") or ""
        return cls(
            telegram_id=int(tg),
            username=raw.get("username") or None,
            first_name=raw.get("first_name") or None,
            last_name=raw.get("last_name") or None,
            group=raw.get("group") or None,
            role=raw.get("role") or None,
        )


class ImportResult(BaseModel):
    """Summary of a CSV import run."""

    created: int = 0
    updated: int = 0
    skipped: int = 0
    errors: list[str] = Field(default_factory=list)
