"""SQLAlchemy ORM model for the ``users`` table."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, Text, UniqueConstraint
from sqlalchemy import TIMESTAMP as SA_TIMESTAMP
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func

from app.models.base import Base

if TYPE_CHECKING:
    from app.models.api_key import APIKey
    from app.models.violation_record import ViolationRecord
    from app.models.threshold_config import ThresholdConfig
    from app.models.audit_log import AuditLog


class User(Base):
    """Maps to the ``users`` table.

    Stores operator credentials and role information for RBAC.
    Role is one of: ``viewer``, ``operator``, ``administrator``.
    """

    __tablename__ = "users"
    __table_args__ = (
        UniqueConstraint("username", name="uq_users_username"),
        CheckConstraint(
            "role IN ('viewer','operator','administrator')",
            name="ck_users_role",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=func.gen_random_uuid(),
    )
    username: Mapped[str] = mapped_column(Text, nullable=False)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    role: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime | None] = mapped_column(
        SA_TIMESTAMP(timezone=True),
        server_default=func.now(),
        nullable=True,
    )
    updated_at: Mapped[datetime | None] = mapped_column(
        SA_TIMESTAMP(timezone=True),
        server_default=func.now(),
        nullable=True,
    )

    # Relationships
    api_keys: Mapped[list["APIKey"]] = relationship(
        "APIKey", back_populates="user", cascade="all, delete-orphan"
    )
    reviewed_violations: Mapped[list["ViolationRecord"]] = relationship(
        "ViolationRecord",
        foreign_keys="ViolationRecord.reviewed_by",
        back_populates="reviewer",
    )
    threshold_changes: Mapped[list["ThresholdConfig"]] = relationship(
        "ThresholdConfig", back_populates="changed_by_user"
    )

    def __repr__(self) -> str:
        return f"<User id={self.id} username={self.username!r} role={self.role!r}>"
