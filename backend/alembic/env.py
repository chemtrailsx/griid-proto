"""
Alembic environment configuration for ATVDS.

Supports both offline (SQL generation) and online (direct DB) migration modes.
DATABASE_URL env var overrides the value in alembic.ini at runtime.
"""

from __future__ import annotations

import os
from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

# ---------------------------------------------------------------------------
# Alembic Config object — gives access to values in alembic.ini
# ---------------------------------------------------------------------------
config = context.config

# Override sqlalchemy.url from environment variable when present
_db_url = os.environ.get("DATABASE_URL")
if _db_url:
    # asyncpg DSNs must be converted to the synchronous psycopg2 variant for
    # Alembic, which uses synchronous SQLAlchemy under the hood.
    if _db_url.startswith("postgresql+asyncpg://"):
        _db_url = _db_url.replace("postgresql+asyncpg://", "postgresql://", 1)
    config.set_main_option("sqlalchemy.url", _db_url)

# Interpret the config file for Python logging.
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# ---------------------------------------------------------------------------
# Import ORM metadata so autogenerate can detect model changes.
# We import lazily to avoid circular imports when models aren't yet written.
# ---------------------------------------------------------------------------
try:
    from app.models.base import Base  # noqa: F401 – registers all mappers
    target_metadata = Base.metadata
except ImportError:
    # Models not yet implemented — autogenerate won't detect model changes,
    # but migrations created manually will still run fine.
    target_metadata = None

# ---------------------------------------------------------------------------
# Offline migration — write SQL to stdout / file instead of executing
# ---------------------------------------------------------------------------

def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode.

    Configures the context with just a URL and not an Engine.  By skipping
    the Engine creation we don't even need a DBAPI to be available.
    """
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        # Include schemas so TimescaleDB extension objects are captured
        include_schemas=True,
        compare_type=True,
        compare_server_default=True,
    )

    with context.begin_transaction():
        context.run_migrations()


# ---------------------------------------------------------------------------
# Online migration — connect to the real database and execute
# ---------------------------------------------------------------------------

def run_migrations_online() -> None:
    """Run migrations in 'online' mode using a real DB connection."""
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,  # no connection pooling during migrations
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            include_schemas=True,
            compare_type=True,
            compare_server_default=True,
        )

        with context.begin_transaction():
            context.run_migrations()


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
