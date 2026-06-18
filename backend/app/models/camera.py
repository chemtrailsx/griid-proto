"""SQLAlchemy ORM model for the ``cameras`` table."""

from __future__ import annotations

import uuid
from typing import Any, TYPE_CHECKING

from sqlalchemy import Boolean, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func

from app.models.base import Base

if TYPE_CHECKING:
    from app.models.violation_record import ViolationRecord
    from app.models.violation_group import ViolationGroup
    from app.models.violation_forecast import ViolationForecast
    from app.models.threshold_config import ThresholdConfig


class Camera(Base):
    """Maps to the ``cameras`` table.

    Represents a physical or virtual camera in the surveillance network.
    Calibration data (stop-line coordinates, lane directions) and
    no-parking zone polygons are stored as JSONB for flexibility.
    """

    __tablename__ = "cameras"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=func.gen_random_uuid(),
    )
    name: Mapped[str] = mapped_column(Text, nullable=False)
    stream_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    latitude: Mapped[float | None] = mapped_column(nullable=True)
    longitude: Mapped[float | None] = mapped_column(nullable=True)
    calibration: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB(astext_type=Text()),
        nullable=True,
        comment="Stop-line coords, lane directions",
    )
    no_parking_zones: Mapped[list[Any] | None] = mapped_column(
        JSONB(astext_type=Text()),
        nullable=True,
        comment="Array of polygon coordinate arrays",
    )
    active: Mapped[bool | None] = mapped_column(
        Boolean,
        server_default="TRUE",
        nullable=True,
    )

    # Relationships
    violation_records: Mapped[list["ViolationRecord"]] = relationship(
        "ViolationRecord", back_populates="camera"
    )
    violation_groups: Mapped[list["ViolationGroup"]] = relationship(
        "ViolationGroup", back_populates="camera"
    )
    violation_forecasts: Mapped[list["ViolationForecast"]] = relationship(
        "ViolationForecast", back_populates="camera"
    )
    threshold_configs: Mapped[list["ThresholdConfig"]] = relationship(
        "ThresholdConfig", back_populates="camera"
    )

    def __repr__(self) -> str:
        return f"<Camera id={self.id} name={self.name!r} active={self.active}>"
