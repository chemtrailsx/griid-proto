"""
SQLAlchemy declarative base for all ORM models.

All mapped classes must inherit from ``Base`` to participate in
schema creation and Alembic migrations.
"""

from __future__ import annotations

from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """Project-wide SQLAlchemy declarative base.

    Using the modern :class:`~sqlalchemy.orm.DeclarativeBase` API
    (SQLAlchemy 2.0+) instead of the legacy ``declarative_base()`` helper.
    """
