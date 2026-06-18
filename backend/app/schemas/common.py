"""Common / shared Pydantic v2 schemas used across multiple endpoints."""

from __future__ import annotations

from typing import Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field

T = TypeVar("T")


class PaginatedResponse(BaseModel, Generic[T]):
    """Generic paginated list wrapper returned by collection endpoints.

    Example::

        PaginatedResponse[ViolationRecordRead](
            items=[...],
            total=1042,
            page=1,
            page_size=20,
        )
    """

    model_config = ConfigDict(populate_by_name=True)

    items: list[T] = Field(description="Page of results")
    total: int = Field(ge=0, description="Total number of matching records")
    page: int = Field(ge=1, description="Current page number (1-indexed)")
    page_size: int = Field(ge=1, le=500, description="Number of items per page")


class ErrorResponse(BaseModel):
    """Structured error envelope returned by all error responses.

    Matches the API contract defined in the design document::

        {
            "error": "VIOLATION_NOT_FOUND",
            "message": "No ViolationRecord with id abc123 was found",
            "request_id": "req_xyz"
        }
    """

    model_config = ConfigDict(populate_by_name=True)

    error: str = Field(description="Machine-readable error code")
    message: str = Field(description="Human-readable error description")
    request_id: str | None = Field(
        default=None,
        description="Correlation ID for tracing; present when available",
    )
