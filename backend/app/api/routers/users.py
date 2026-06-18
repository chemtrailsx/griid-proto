"""
User management and API-key endpoints.

Requirements: 19.2, 23.2
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, require_admin
from app.auth.security import generate_api_key, hash_password
from app.db.session import get_db
from app.models.api_key import APIKey
from app.models.audit_log import AuditLog
from app.models.user import User
from app.schemas.user import UserCreate, UserRead, UserUpdate

router = APIRouter(prefix="/users", tags=["users"])


@router.get("", response_model=list[UserRead])
async def list_users(
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_admin),
):
    rows = (await db.execute(select(User))).scalars().all()
    return [UserRead.model_validate(r) for r in rows]


@router.post("", response_model=UserRead, status_code=201)
async def create_user(
    body: UserCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    existing = (await db.execute(select(User).where(User.username == body.username))).scalar_one_or_none()
    if existing:
        raise HTTPException(status_code=409, detail="Username already exists")
    user = User(
        username=body.username,
        password_hash=hash_password(body.password),
        role=body.role,
    )
    db.add(user)
    db.add(AuditLog(user_id=current_user.id, action="USER_CREATED",
                    target_type="user", detail={"username": body.username, "role": body.role}))
    await db.commit()
    await db.refresh(user)
    return UserRead.model_validate(user)


@router.patch("/{user_id}", response_model=UserRead)
async def update_user(
    user_id: uuid.UUID,
    body: UserUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    user = await db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    if body.role:
        user.role = body.role
        # Invalidate Redis cached permissions
        try:
            import redis as redis_lib
            from app.core.config import settings
            r = redis_lib.from_url(settings.redis_url)
            r.delete(f"user_role:{user_id}")
        except Exception:
            pass
        db.add(AuditLog(user_id=current_user.id, action="ROLE_CHANGED",
                        target_type="user", target_id=user_id,
                        detail={"new_role": body.role}))
    await db.commit()
    await db.refresh(user)
    return UserRead.model_validate(user)


@router.post("/{user_id}/api-keys")
async def create_api_key(
    user_id: uuid.UUID,
    label: str = "default",
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_admin),
):
    user = await db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    raw, hashed = generate_api_key()
    key = APIKey(user_id=user_id, key_hash=hashed, label=label)
    db.add(key)
    await db.commit()
    await db.refresh(key)
    return {"id": str(key.id), "key": raw, "label": key.label,
            "note": "Store this key — it will not be shown again."}


@router.delete("/{user_id}/api-keys/{key_id}", status_code=204)
async def delete_api_key(
    user_id: uuid.UUID,
    key_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_admin),
):
    key = await db.get(APIKey, key_id)
    if key is None or key.user_id != user_id:
        raise HTTPException(status_code=404, detail="API key not found")
    await db.delete(key)
    await db.commit()
