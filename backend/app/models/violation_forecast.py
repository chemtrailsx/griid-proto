"""SQLAlchemy ORM model for the ``violation_forecasts`` table.

Stores Prophet-generated hourly violation count predictions and hotspot
flags produced by the nightly retraining Celery beat task.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, Float, ForeignKey, Text
from sqlalchemy import TIMESTAMP as SA_TIMESTAMP
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func

from app.models.base import Base

if TYPE_CHECKING:
    from app.models.camera import Camera


class ViolationForecast(Base):
    """Maps to the ``violation_forecasts`` table.

    One row per camera × forecast_hour pair.  ``is_hotspot`` is ``True``
    when ``predicted_count`` exceeds 150 % of the historical hourly average
    for that location.
    """

    __tablename__ = "violation_forecasts"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=func.gen_random_uuid(),
    )
    camera_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("cameras.id", name="fk_vf_camera_id"),
        nullable=True,
    )
    forecast_hour: Mapped[datetime] = mapped_column(
        SA_TIMESTAMP(timezone=True),
        nullable=False,
    )
    predicted_count: Mapped[float] = mapped_column(Float, nullable=False)
    is_hotspot: Mapped[bool | None] = mapped_column(
        Boolean,
        server_default="FALSE",
        nullable=True,
    )
    mape_7d: Mapped[float | None] = mapped_column(Float, nullable=True)
    generated_at: Mapped[datetime | None] = mapped_column(
        SA_TIMESTAMP(timezone=True),
        server_default=func.now(),
        nullable=True,
    )

    # Relationship
    camera: Mapped["Camera | None"] = relationship(
        "Camera", back_populates="violation_forecasts"
    )

    def __repr__(self) -> str:
        return (
            f"<ViolationForecast id={self.id} camera_id={self.camera_id} "
            f"forecast_hour={self.forecast_hour} hotspot={self.is_hotspot}>"
        )
