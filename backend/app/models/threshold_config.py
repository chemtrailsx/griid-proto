"""SQLAlchemy ORM model for the ``threshold_config`` table.

Each row records the confidence threshold for a violation type at a
particular point in time.  Historical rows are never mutated so that
``ViolationRecord.threshold_at_detection`` always reflects the value
that was active when the record was created.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, Float, ForeignKey, Text
from sqlalchemy import TIMESTAMP as SA_TIMESTAMP
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func

from app.models.base import Base

if TYPE_CHECKING:
    from app.models.camera import Camera
    from app.models.user import User


class ThresholdConfig(Base):
    """Maps to the ``threshold_config`` table.

    A ``camera_id`` of ``NULL`` means the threshold applies globally to
    that violation type across all cameras.  Camera-specific rows take
    precedence over global ones.
    """

    __tablename__ = "threshold_config"
    __table_args__ = (
        CheckConstraint(
            "threshold BETWEEN 0.5 AND 0.99",
            name="ck_tc_threshold_range",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=func.gen_random_uuid(),
    )
    violation_type: Mapped[str] = mapped_column(Text, nullable=False)
    camera_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("cameras.id", name="fk_tc_camera_id"),
        nullable=True,
        comment="NULL means global threshold for this violation type",
    )
    threshold: Mapped[float] = mapped_column(Float, nullable=False)
    changed_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", name="fk_tc_changed_by"),
        nullable=True,
    )
    changed_at: Mapped[datetime | None] = mapped_column(
        SA_TIMESTAMP(timezone=True),
        server_default=func.now(),
        nullable=True,
    )
    previous_value: Mapped[float | None] = mapped_column(Float, nullable=True)

    # Relationships
    camera: Mapped["Camera | None"] = relationship(
        "Camera", back_populates="threshold_configs"
    )
    changed_by_user: Mapped["User | None"] = relationship(
        "User", back_populates="threshold_changes"
    )

    def __repr__(self) -> str:
        return (
            f"<ThresholdConfig id={self.id} type={self.violation_type!r} "
            f"threshold={self.threshold} camera_id={self.camera_id}>"
        )
