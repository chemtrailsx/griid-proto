"""SQLAlchemy ORM model for the ``violation_groups`` table.

A group record is created whenever two or more :class:`ViolationRecord`
rows from the same frame share the same ``license_plate_text``, providing
a multi-violation summary for that frame.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, TYPE_CHECKING

from sqlalchemy import ForeignKey, Text, UniqueConstraint
from sqlalchemy import TIMESTAMP as SA_TIMESTAMP
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func

from app.models.base import Base

if TYPE_CHECKING:
    from app.models.camera import Camera


class ViolationGroup(Base):
    """Maps to the ``violation_groups`` table.

    Groups all :class:`~app.models.violation_record.ViolationRecord` rows
    that share a ``frame_id`` where there are ≥ 2 violations on the same
    vehicle (matched by ``license_plate_text``).
    """

    __tablename__ = "violation_groups"
    __table_args__ = (
        UniqueConstraint("frame_id", name="uq_vg_frame_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=func.gen_random_uuid(),
    )
    frame_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        nullable=False,
    )
    camera_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("cameras.id", name="fk_vg_camera_id"),
        nullable=True,
    )
    captured_at: Mapped[datetime] = mapped_column(
        SA_TIMESTAMP(timezone=True),
        nullable=False,
    )
    violation_ids: Mapped[list[uuid.UUID]] = mapped_column(
        ARRAY(UUID(as_uuid=True)),
        nullable=False,
    )
    summary: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB(astext_type=Text()),
        nullable=True,
    )

    # Relationship
    camera: Mapped["Camera | None"] = relationship(
        "Camera", back_populates="violation_groups"
    )

    def __repr__(self) -> str:
        return (
            f"<ViolationGroup id={self.id} frame_id={self.frame_id} "
            f"count={len(self.violation_ids)}>"
        )
