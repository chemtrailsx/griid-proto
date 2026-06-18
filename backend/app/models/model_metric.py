"""SQLAlchemy ORM model for the ``model_metrics`` table.

A TimescaleDB hypertable (partitioned by ``recorded_at``) that stores
rolling precision/recall/F1/mAP metrics computed every 24 hours from
Operator-reviewed violation records.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Float, Integer, Text
from sqlalchemy import TIMESTAMP as SA_TIMESTAMP
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql import func

from app.models.base import Base


class ModelMetric(Base):
    """Maps to the ``model_metrics`` TimescaleDB hypertable.

    Each row captures a snapshot of model performance for a single
    violation detection class measured over a rolling 24-hour window.
    """

    __tablename__ = "model_metrics"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=func.gen_random_uuid(),
    )
    recorded_at: Mapped[datetime] = mapped_column(
        SA_TIMESTAMP(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    violation_type: Mapped[str] = mapped_column(Text, nullable=False)
    precision_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    recall_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    f1_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    map_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    sample_count: Mapped[int | None] = mapped_column(Integer, nullable=True)

    def __repr__(self) -> str:
        return (
            f"<ModelMetric id={self.id} type={self.violation_type!r} "
            f"f1={self.f1_score} recorded_at={self.recorded_at}>"
        )
