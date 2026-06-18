"""Pydantic v2 schemas for ThresholdConfig endpoints."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ThresholdConfigRead(BaseModel):
    """Read schema for a threshold configuration record."""

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: uuid.UUID
    violation_type: str
    camera_id: uuid.UUID | None = Field(
        default=None,
        description="None means this is a global threshold",
    )
    threshold: float = Field(ge=0.5, le=0.99)
    changed_by: uuid.UUID | None = None
    changed_at: datetime | None = None
    previous_value: float | None = None

    @field_validator("changed_at", mode="before")
    @classmethod
    def _ensure_timezone(cls, v: Any) -> datetime | None:
        if v is None:
            return None
        if isinstance(v, datetime) and v.tzinfo is None:
            return v.replace(tzinfo=timezone.utc)
        return v


class ThresholdConfigUpdate(BaseModel):
    """Request body for updating a confidence threshold.

    Administrators set ``threshold`` for a given ``violation_type``.
    Providing ``camera_id`` overrides the global threshold for that camera.
    """

    model_config = ConfigDict(populate_by_name=True)

    violation_type: str
    camera_id: uuid.UUID | None = Field(
        default=None,
        description="Omit for a global threshold; provide UUID for camera-specific",
    )
    threshold: float = Field(
        ge=0.5,
        le=0.99,
        description="New confidence threshold in range [0.50, 0.99]",
    )
