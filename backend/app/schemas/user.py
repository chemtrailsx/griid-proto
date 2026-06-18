"""Pydantic v2 schemas for User, authentication, and token endpoints."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


class UserCreate(BaseModel):
    """Request body for creating a new user (administrator only)."""

    model_config = ConfigDict(populate_by_name=True)

    username: str = Field(min_length=3, max_length=64)
    password: str = Field(
        min_length=8,
        description="Plaintext password — hashed server-side before storage",
    )
    role: str = Field(
        pattern="^(viewer|operator|administrator)$",
        description="One of: viewer, operator, administrator",
    )


class UserRead(BaseModel):
    """Read schema for a user record.  Never exposes the password hash."""

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: uuid.UUID
    username: str
    role: str
    created_at: datetime | None = None
    updated_at: datetime | None = None

    @field_validator("created_at", "updated_at", mode="before")
    @classmethod
    def _ensure_timezone(cls, v: Any) -> datetime | None:
        if v is None:
            return None
        if isinstance(v, datetime) and v.tzinfo is None:
            return v.replace(tzinfo=timezone.utc)
        return v


class UserUpdate(BaseModel):
    """Patch schema for updating a user's role or password.

    Only an administrator can change roles.  A user may change their own
    password by providing the ``password`` field.
    """

    model_config = ConfigDict(populate_by_name=True)

    role: str | None = Field(
        default=None,
        pattern="^(viewer|operator|administrator)$",
    )
    password: str | None = Field(
        default=None,
        min_length=8,
        description="New plaintext password — hashed server-side",
    )


class UserLogin(BaseModel):
    """Request body for the POST /auth/login endpoint."""

    model_config = ConfigDict(populate_by_name=True)

    username: str
    password: str


class TokenResponse(BaseModel):
    """Response from POST /auth/login and POST /auth/refresh."""

    model_config = ConfigDict(populate_by_name=True)

    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int = Field(
        default=3600,
        description="Access token lifetime in seconds",
    )
