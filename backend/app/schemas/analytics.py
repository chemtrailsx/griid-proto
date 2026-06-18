"""Pydantic v2 schemas for analytics and reporting endpoints."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


class AggregationResult(BaseModel):
    """A single bucket from the violation hourly rollup.

    Returned by ``GET /analytics/aggregations``.
    Corresponds to one row of the ``violation_hourly`` TimescaleDB
    continuous-aggregate materialised view.
    """

    model_config = ConfigDict(populate_by_name=True)

    bucket: datetime = Field(description="Hour bucket start (UTC)")
    camera_id: uuid.UUID | None = None
    violation_type: str
    count: int = Field(ge=0)
    avg_confidence: float | None = None
    avg_severity: float | None = None

    @field_validator("bucket", mode="before")
    @classmethod
    def _ensure_timezone(cls, v: Any) -> datetime:
        if isinstance(v, datetime) and v.tzinfo is None:
            return v.replace(tzinfo=timezone.utc)
        return v


class HeatmapPoint(BaseModel):
    """A single point on the violation density heatmap.

    Returned as a list inside the ``GET /analytics/heatmap`` GeoJSON
    response payload.
    """

    model_config = ConfigDict(populate_by_name=True)

    camera_id: uuid.UUID
    camera_name: str
    latitude: float = Field(ge=-90.0, le=90.0)
    longitude: float = Field(ge=-180.0, le=180.0)
    count: int = Field(ge=0, description="Total violations at this location")
    intensity: float = Field(
        ge=0.0,
        le=1.0,
        description="Normalised 0–1 intensity for heatmap rendering",
    )


class ForecastPoint(BaseModel):
    """A single hourly prediction from the Prophet forecasting model.

    Returned as a list inside the ``GET /analytics/forecast`` response.
    """

    model_config = ConfigDict(populate_by_name=True)

    id: uuid.UUID
    camera_id: uuid.UUID | None = None
    forecast_hour: datetime
    predicted_count: float = Field(ge=0.0)
    is_hotspot: bool = False
    mape_7d: float | None = Field(
        default=None,
        description="Mean Absolute Percentage Error for the previous 7 days",
    )
    generated_at: datetime | None = None

    @field_validator("forecast_hour", "generated_at", mode="before")
    @classmethod
    def _ensure_timezone(cls, v: Any) -> datetime | None:
        if v is None:
            return None
        if isinstance(v, datetime) and v.tzinfo is None:
            return v.replace(tzinfo=timezone.utc)
        return v


class ModelMetricRead(BaseModel):
    """Read schema for a model performance snapshot.

    Surfaced by the model performance panel in the Dashboard.
    """

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: uuid.UUID
    recorded_at: datetime
    violation_type: str
    precision_score: float | None = None
    recall_score: float | None = None
    f1_score: float | None = None
    map_score: float | None = None
    sample_count: int | None = None

    @field_validator("recorded_at", mode="before")
    @classmethod
    def _ensure_timezone(cls, v: Any) -> datetime:
        if isinstance(v, datetime) and v.tzinfo is None:
            return v.replace(tzinfo=timezone.utc)
        return v


class CoOccurrenceRow(BaseModel):
    """One row of the multi-violation co-occurrence matrix.

    Represents how often violation type A and type B appear together
    in the same camera frame (same ``frame_id``).  Surfaced by the
    analytics co-occurrence heatmap on the Dashboard.
    """

    model_config = ConfigDict(populate_by_name=True)

    violation_type_a: str
    violation_type_b: str
    co_occurrence_count: int = Field(ge=0)
    co_occurrence_rate: float = Field(
        ge=0.0,
        le=1.0,
        description="Fraction of frames with type_a that also have type_b",
    )
