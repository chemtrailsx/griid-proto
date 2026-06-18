"""SQLAlchemy ORM model for the ``api_keys`` table."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import ForeignKey, Text
from sqlalchemy import TIMESTAMP as SA_TIMESTAMP
from sqlalchemy import UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func

from app.models.base import Base

if TYPE_CHECKING:
    from app.models.user import User


class APIKey(Base):
    """Maps to the ``api_keys`` table.

    Stores hashed API bearer tokens issued to operators and external
    integration clients.  The plaintext key is never stored — only the
    SHA-256 hash is persisted.
    """

    __tablename__ = "api_keys"
    __table_args__ = (
        UniqueConstraint("key_hash", name="uq_api_keys_key_hash"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=func.gen_random_uuid(),
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE", name="fk_api_keys_user_id"),
        nullable=True,
    )
    key_hash: Mapped[str] = mapped_column(Text, nullable=False)
    label: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime | None] = mapped_column(
        SA_TIMESTAMP(timezone=True),
        server_default=func.now(),
        nullable=True,
    )
    expires_at: Mapped[datetime | None] = mapped_column(
        SA_TIMESTAMP(timezone=True),
        nullable=True,
    )

    # Relationship
    user: Mapped["User | None"] = relationship("User", back_populates="api_keys")

    def __repr__(self) -> str:
        return f"<APIKey id={self.id} user_id={self.user_id} label={self.label!r}>"
