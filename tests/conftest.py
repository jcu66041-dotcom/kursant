"""Pytest fixtures: an isolated SQLite database per test.

The real application runs on PostgreSQL via Alembic; tests use in-memory
SQLite (aiosqlite) with ``Base.metadata.create_all`` so they are fast and need
no external services.
"""

from __future__ import annotations

from collections.abc import AsyncIterator

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import StaticPool

import app.db.models  # noqa: F401  (registers all tables)
from app.core.bootstrap import bootstrap
from app.core.database import Base
from app.core.modules.registry import module_registry


@pytest.fixture(scope="session", autouse=True)
def _discover_modules() -> None:
    """Discover functional modules once for the whole test session."""
    module_registry.discover()


@pytest_asyncio.fixture
async def engine() -> AsyncIterator[AsyncEngine]:
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:", poolclass=StaticPool
    )
    yield engine
    await engine.dispose()


@pytest_asyncio.fixture
async def session(engine: AsyncEngine) -> AsyncIterator[AsyncSession]:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        yield session
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


@pytest_asyncio.fixture
async def seeded(session: AsyncSession) -> AsyncSession:
    """A session with roles, permissions and modules seeded (bootstrap)."""
    await bootstrap(session)
    return session
