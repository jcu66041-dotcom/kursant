"""Alembic migration environment.

The target database URL is taken from the ``DATABASE_URL_SYNC`` environment
variable (or ``settings.database_url_sync``), and the full ORM metadata is
registered by importing :mod:`app.db.models`.
"""

from __future__ import annotations

import os

from alembic import context
from sqlalchemy import create_engine, pool

from app.core.config import settings
from app.db.models import Base  # noqa: F401  (registers every table)

config = context.config
target_metadata = Base.metadata


def get_url() -> str:
    return os.environ.get("DATABASE_URL_SYNC") or settings.database_url_sync


def run_migrations_offline() -> None:
    context.configure(
        url=get_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = create_engine(get_url(), poolclass=pool.NullPool)
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
