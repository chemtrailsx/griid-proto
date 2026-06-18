"""Pydantic v2 schemas for ViolationRecord and ViolationGroup endpoints.

Requirement 23.6 mandates that serialising a ViolationRecord to JSON,
deserialising it, and re-serialising it produces an identical JSON document.
This is achieved by:
  - Using ``uuid.UUID`` (not plain str) for all UUID fields so round-trip
    parsing is always consistent.
  - Using timezone-aware ``datetime`` so ISO-8601 formatting is stable.
  - Setting ``model_config`` with ``json_encoders`` that guarantee
    deterministic formatting (UUIDs as lowercase strings, datetimes as
    ISO-8601 with 'Z' suffix).
  - Using ``populate_by_name=True`` so both alias and field names can be used.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _utc_isoformat(dt: datetime) -> str:
    """Render a datetime as ISO-8601 with Z suffix, always in UTC."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


_JSON_ENCODERS: dict[type, Any] = {
    uuid.UUID: str,
    datetime: _utc_isoformat,
}


# ---------------------------------------------------------------------------
# ViolationRecord schemas
# ---------------------------------------------------------------------------

class ViolationRecordCreate(BaseModel):
    """Input schema for creating a new ViolationRecord.

    Used internally by pipeline workers — not exposed directly via a
    public creation endpoint (records are created by the ML pipeline).
    """

    model_config = ConfigDict(
        populate_by_name=True,
        json_encoders=_JSON_ENCODERS,
    )

    frame_id: uuid.UUID
    camera_id: uuid.UUID | None = None
    captured_at: datetime
    violation_type: str
    confidence_score: float = Field(ge=0.0, le=1.0)
    severity_score: int | None = Field(default=None, ge=1, le=5)
    license_plate_text: str | None = None
    plate_status: str | None = Field(
        default=None,
        pattern="^(VERIFIED|UNVERIFIED|PLATE_UNREADABLE)$",
    )
    annotated_image_path: str | None = None
    annotated_image_hash: str | None = None
    raw_metadata: dict[str, Any] | None = None
    xai_justification: str | None = None
    xai_overlay_url: str | None = None
    confidence_lower: float | None = Field(default=None, ge=0.0, le=1.0)
    confidence_upper: float | None = Field(default=None, ge=0.0, le=1.0)
    threshold_at_detection: float | None = Field(default=None, ge=0.0, le=1.0)
    operator_status: str = Field(
        default="PENDING",
        pattern="^(PENDING|CONFIRMED|DISMISSED)$",
    )
    is_gdpr_blurred: bool = False

    @field_validator("captured_at", mode="before")
    @classmethod
    def _ensure_timezone(cls, v: Any) -> datetime:
        """Guarantee captured_at is timezone-aware."""
        if isinstance(v, datetime) and v.tzinfo is None:
            return v.replace(tzinfo=timezone.utc)
        return v


class ViolationRecordRead(BaseModel):
    """Full read schema for a ViolationRecord — matches the design JSON exactly.

    Property 15 (API ViolationRecord JSON Round-Trip) requires that
    ``record.model_dump_json()`` → ``ViolationRecordRead.model_validate_json()``
    → ``model_dump_json()`` produces the **same** bytes (modulo consistent
    key ordering, which is guaranteed by ``dict`` insertion order in Python 3.7+).

    ``json_encoders`` ensures UUIDs are always lowercase hyphenated strings
    and datetimes are always ``YYYY-MM-DDTHH:MM:SS.mmmZ`` format.
    """

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True,
        json_encoders=_JSON_ENCODERS,
    )

    id: uuid.UUID
    frame_id: uuid.UUID
    camera_id: uuid.UUID | None = None
    captured_at: datetime
    violation_type: str
    confidence_score: float
    confidence_lower: float | None = None
    confidence_upper: float | None = None
    severity_score: int | None = None
    license_plate_text: str | None = None
    plate_status: str | None = None
    annotated_image_path: str | None = None
    annotated_image_hash: str | None = None
    xai_justification: str | None = None
    xai_overlay_url: str | None = None
    raw_metadata: dict[str, Any] | None = None
    operator_status: str | None = None
    threshold_at_detection: float | None = None
    reviewed_by: uuid.UUID | None = None
    reviewed_at: datetime | None = None
    is_gdpr_blurred: bool | None = None
    created_at: datetime | None = None

    @field_validator("captured_at", "reviewed_at", "created_at", mode="before")
    @classmethod
    def _ensure_timezone(cls, v: Any) -> datetime | None:
        if v is None:
            return None
        if isinstance(v, datetime) and v.tzinfo is None:
            return v.replace(tzinfo=timezone.utc)
        return v


class ViolationRecordUpdate(BaseModel):
    """Patch schema for operator confirm/dismiss status update.

    Only ``operator_status`` is mutable by operators; ``reviewed_by``
    and ``reviewed_at`` are set server-side from the authenticated user.
    """

    model_config = ConfigDict(populate_by_name=True)

    operator_status: str = Field(
        pattern="^(CONFIRMED|DISMISSED)$",
        description="New operator review decision — CONFIRMED or DISMISSED",
    )


# ---------------------------------------------------------------------------
# ViolationGroup schemas
# ---------------------------------------------------------------------------

class ViolationGroupRead(BaseModel):
    """Read schema for a multi-violation frame summary record."""

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True,
        json_encoders=_JSON_ENCODERS,
    )

    id: uuid.UUID
    frame_id: uuid.UUID
    camera_id: uuid.UUID | None = None
    captured_at: datetime
    violation_ids: list[uuid.UUID]
    summary: dict[str, Any] | None = None

    @field_validator("captured_at", mode="before")
    @classmethod
    def _ensure_timezone(cls, v: Any) -> datetime:
        if isinstance(v, datetime) and v.tzinfo is None:
            return v.replace(tzinfo=timezone.utc)
        return v


# ---------------------------------------------------------------------------
# Paginated list response
# ---------------------------------------------------------------------------

class ViolationRecordList(BaseModel):
    """Paginated ViolationRecord list response (alias for PaginatedResponse)."""

    model_config = ConfigDict(
        populate_by_name=True,
        json_encoders=_JSON_ENCODERS,
    )

    items: list[ViolationRecordRead] = Field(description="Page of violation records")
    total: int = Field(ge=0, description="Total matching records")
    page: int = Field(ge=1, description="Current page (1-indexed)")
    page_size: int = Field(ge=1, le=500, description="Items per page")
