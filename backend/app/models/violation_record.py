"""SQLAlchemy ORM model for the ``violation_records`` table.

This is the central time-series entity — partitioned by ``captured_at``
as a TimescaleDB hypertable (configured in the Alembic migration).
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, TYPE_CHECKING

from sqlalchemy import Boolean, CheckConstraint, Float, ForeignKey, SmallInteger, Text
from sqlalchemy import TIMESTAMP as SA_TIMESTAMP
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func

from app.models.base import Base

if TYPE_CHECKING:
    from app.models.camera import Camera
    from app.models.user import User


class ViolationRecord(Base):
    """Maps to the ``violation_records`` TimescaleDB hypertable.

    One row per detected violation.  Multiple records from the same camera
    frame share an identical ``frame_id`` and are additionally linked via
    a :class:`~app.models.violation_group.ViolationGroup` summary when
    there are ≥ 2 violations with the same ``license_plate_text``.
    """

    __tablename__ = "violation_records"
    __table_args__ = (
        CheckConstraint("severity_score BETWEEN 1 AND 5", name="ck_vr_severity_score"),
        CheckConstraint(
            "plate_status IN ('VERIFIED','UNVERIFIED','PLATE_UNREADABLE')",
            name="ck_vr_plate_status",
        ),
        CheckConstraint(
            "operator_status IN ('PENDING','CONFIRMED','DISMISSED')",
            name="ck_vr_operator_status",
        ),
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
        ForeignKey("cameras.id", name="fk_vr_camera_id"),
        nullable=True,
    )
    captured_at: Mapped[datetime] = mapped_column(
        SA_TIMESTAMP(timezone=True),
        nullable=False,
    )
    violation_type: Mapped[str] = mapped_column(Text, nullable=False)
    confidence_score: Mapped[float] = mapped_column(Float, nullable=False)
    severity_score: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    license_plate_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    plate_status: Mapped[str | None] = mapped_column(Text, nullable=True)
    annotated_image_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    annotated_image_hash: Mapped[str | None] = mapped_column(Text, nullable=True)
    raw_metadata: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB(astext_type=Text()),
        nullable=True,
    )
    xai_justification: Mapped[str | None] = mapped_column(Text, nullable=True)
    xai_overlay_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    confidence_lower: Mapped[float | None] = mapped_column(Float, nullable=True)
    confidence_upper: Mapped[float | None] = mapped_column(Float, nullable=True)
    threshold_at_detection: Mapped[float | None] = mapped_column(Float, nullable=True)
    operator_status: Mapped[str | None] = mapped_column(
        Text,
        server_default="PENDING",
        nullable=True,
    )
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", name="fk_vr_reviewed_by"),
        nullable=True,
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(
        SA_TIMESTAMP(timezone=True),
        nullable=True,
    )
    is_gdpr_blurred: Mapped[bool | None] = mapped_column(
        Boolean,
        server_default="FALSE",
        nullable=True,
    )
    created_at: Mapped[datetime | None] = mapped_column(
        SA_TIMESTAMP(timezone=True),
        server_default=func.now(),
        nullable=True,
    )

    # Relationships
    camera: Mapped["Camera | None"] = relationship(
        "Camera", back_populates="violation_records"
    )
    reviewer: Mapped["User | None"] = relationship(
        "User",
        foreign_keys=[reviewed_by],
        back_populates="reviewed_violations",
    )

    def __repr__(self) -> str:
        return (
            f"<ViolationRecord id={self.id} type={self.violation_type!r} "
            f"captured_at={self.captured_at}>"
        )
