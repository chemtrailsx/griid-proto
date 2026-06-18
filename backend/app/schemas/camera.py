"""Pydantic v2 schemas for Camera endpoints."""

from __future__ import annotations

import uuid
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class CameraCreate(BaseModel):
    """Request body for registering a new camera."""

    model_config = ConfigDict(populate_by_name=True)

    name: str = Field(min_length=1, max_length=255)
    stream_url: str | None = None
    latitude: float | None = Field(default=None, ge=-90.0, le=90.0)
    longitude: float | None = Field(default=None, ge=-180.0, le=180.0)
    calibration: dict[str, Any] | None = Field(
        default=None,
        description="Stop-line coordinates, lane directions, etc.",
    )
    no_parking_zones: list[Any] | None = Field(
        default=None,
        description="Array of polygon coordinate arrays",
    )
    active: bool = True


class CameraRead(BaseModel):
    """Full read schema for a camera record."""

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: uuid.UUID
    name: str
    stream_url: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    calibration: dict[str, Any] | None = None
    no_parking_zones: list[Any] | None = None
    active: bool | None = None


class CameraUpdate(BaseModel):
    """Patch schema for updating camera configuration.

    All fields are optional; only provided fields are updated.
    """

    model_config = ConfigDict(populate_by_name=True)

    name: str | None = Field(default=None, min_length=1, max_length=255)
    stream_url: str | None = None
    latitude: float | None = Field(default=None, ge=-90.0, le=90.0)
    longitude: float | None = Field(default=None, ge=-180.0, le=180.0)
    calibration: dict[str, Any] | None = None
    no_parking_zones: list[Any] | None = None
    active: bool | None = None
