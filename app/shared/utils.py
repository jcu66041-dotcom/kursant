"""Shared helpers with no business logic — usable by every subsystem."""

from __future__ import annotations

import secrets


def generate_token(nbytes: int = 24) -> str:
    """Return a URL-safe random token (e.g. for invitations)."""
    return secrets.token_urlsafe(nbytes)


def chunked(sequence: list, size: int) -> list[list]:
    """Split ``sequence`` into fixed-size chunks."""
    return [sequence[i : i + size] for i in range(0, len(sequence), size)]
