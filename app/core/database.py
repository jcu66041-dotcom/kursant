"""Async SQLAlchemy engine and session management.

The application uses a single async engine created from ``settings.database_url``.
Tests build their own engine/session via :func:`create_engine_and_sessionmaker`
so they can run against SQLite/aiosqlite without touching PostgreSQL.
"""

from __future__ import annotations

from collections.abc import AsyncIterator

from sqlalchemy.ext.asyncio import (
    AsyncAttrs,
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from app.core.config import settings


class Base(AsyncAttrs, DeclarativeBase):
    """Declarative base for every ORM model in the project.

    Inherits :class:`AsyncAttrs` so relationship attributes can be lazily
    loaded within asyncio contexts (handlers, workers and async tests).
    """

    # All tables use snake_case plural names by default (overridable per model).
    __abstract__ = True


def create_engine_and_sessionmaker(
    url: str,
    *,
    echo: bool = False,
) -> tuple[AsyncEngine, async_sessionmaker[AsyncSession]]:
    """Create an async engine and session factory for a given URL."""
    engine = create_async_engine(url, echo=echo, pool_pre_ping=True)
    factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    return engine, factory


# Process-wide engine/factory used by the bot, worker and migrations.
engine: AsyncEngine
session_factory: async_sessionmaker[AsyncSession]
engine, session_factory = create_engine_and_sessionmaker(settings.database_url)


async def get_session() -> AsyncIterator[AsyncSession]:
    """FastAPI-style dependency for obtaining a scoped async session."""
    async with session_factory() as session:
        yield session


async def create_all() -> None:
    """Create all tables (dev/test convenience; production uses Alembic)."""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def drop_all() -> None:
    """Drop all tables (test teardown only)."""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
