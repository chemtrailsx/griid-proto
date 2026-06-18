"""
FastAPI dependency injection — auth guards and DB session.

Requirements: 19.1 – 19.5
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Annotated

from fastapi import Depends, Header, HTTPException, Request, status
from jose import JWTError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.security import decode_token, hash_api_key
from app.db.session import get_db
from app.models.api_key import APIKey
from app.models.audit_log import AuditLog
from app.models.user import User

# ---------------------------------------------------------------------------
# Role constants
# ---------------------------------------------------------------------------

ROLE_VIEWER = "viewer"
ROLE_OPERATOR = "operator"
ROLE_ADMIN = "administrator"

_ROLE_RANK = {ROLE_VIEWER: 1, ROLE_OPERATOR: 2, ROLE_ADMIN: 3}


# ---------------------------------------------------------------------------
# Current user resolution
# ---------------------------------------------------------------------------


async def get_current_user(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> User:
    """
    Resolve the authenticated user from either:
      - Authorization: Bearer <jwt>
      - X-API-Key: <raw_key>

    Returns the User ORM object.
    Raises HTTP 401 if authentication fails.

    Requirements: 19.1, 19.3
    """
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Authentication required",
        headers={"WWW-Authenticate": "Bearer"},
    )

    # Try JWT first
    auth_header: str | None = request.headers.get("Authorization")
    if auth_header and auth_header.startswith("Bearer "):
        token = auth_header.removeprefix("Bearer ").strip()
        try:
            payload = decode_token(token)
            user_id: str = payload.get("sub", "")
            if not user_id:
                raise credentials_exception
        except JWTError:
            await _log_failed_auth(db, request)
            raise credentials_exception

        result = await db.execute(select(User).where(User.id == uuid.UUID(user_id)))
        user = result.scalar_one_or_none()
        if user is None:
            raise credentials_exception
        return user

    # Try API key
    api_key_header: str | None = request.headers.get("X-API-Key")
    if api_key_header:
        key_hash = hash_api_key(api_key_header)
        result = await db.execute(
            select(APIKey).where(APIKey.key_hash == key_hash)
        )
        api_key_obj = result.scalar_one_or_none()
        if api_key_obj is None:
            await _log_failed_auth(db, request)
            raise credentials_exception
        # Load the associated user
        result2 = await db.execute(select(User).where(User.id == api_key_obj.user_id))
        user = result2.scalar_one_or_none()
        if user is None:
            raise credentials_exception
        return user

    await _log_failed_auth(db, request)
    raise credentials_exception


async def _log_failed_auth(db: AsyncSession, request: Request) -> None:
    """Append a failed-auth entry to audit_log. Requirements: 19.3"""
    try:
        entry = AuditLog(
            action="AUTH_FAILED",
            source_ip=request.client.host if request.client else None,
            detail={"path": str(request.url.path)},
        )
        db.add(entry)
        await db.commit()
    except Exception:  # noqa: BLE001
        pass


# ---------------------------------------------------------------------------
# Role-based access
# ---------------------------------------------------------------------------


def require_role(minimum_role: str):
    """
    FastAPI dependency factory returning a guard that enforces *minimum_role*.

    Usage::
        @router.get("/admin")
        async def admin_only(user: User = Depends(require_role("administrator"))):
            ...
    """

    async def _guard(
        current_user: Annotated[User, Depends(get_current_user)],
    ) -> User:
        user_rank = _ROLE_RANK.get(current_user.role, 0)
        required_rank = _ROLE_RANK.get(minimum_role, 99)
        if user_rank < required_rank:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{minimum_role}' or higher required",
            )
        return current_user

    return _guard


# Convenience aliases
require_viewer = require_role(ROLE_VIEWER)
require_operator = require_role(ROLE_OPERATOR)
require_admin = require_role(ROLE_ADMIN)
