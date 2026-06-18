"""
Configuration endpoints — thresholds, cameras, no-parking zones.

Requirements: 21.1 – 21.4
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, require_admin
from app.db.session import get_db
from app.models.audit_log import AuditLog
from app.models.camera import Camera
from app.models.threshold_config import ThresholdConfig
from app.models.user import User
from app.schemas.camera import CameraCreate, CameraRead, CameraUpdate
from app.schemas.threshold import ThresholdConfigRead, ThresholdConfigUpdate

router = APIRouter(prefix="/config", tags=["config"])


# ---------------------------------------------------------------------------
# Thresholds
# ---------------------------------------------------------------------------


@router.get("/thresholds", response_model=list[ThresholdConfigRead])
async def get_thresholds(
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    rows = (await db.execute(select(ThresholdConfig))).scalars().all()
    return [ThresholdConfigRead.model_validate(r) for r in rows]


@router.put("/thresholds/{violation_type}", response_model=ThresholdConfigRead)
async def set_threshold(
    violation_type: str,
    body: ThresholdConfigUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    result = await db.execute(
        select(ThresholdConfig).where(
            ThresholdConfig.violation_type == violation_type,
            ThresholdConfig.camera_id.is_(None),
        )
    )
    existing = result.scalar_one_or_none()
    previous = existing.threshold if existing else None

    if existing:
        existing.previous_value = existing.threshold
        existing.threshold = body.threshold
        existing.changed_by = current_user.id
        existing.changed_at = datetime.now(timezone.utc)
    else:
        existing = ThresholdConfig(
            violation_type=violation_type,
            threshold=body.threshold,
            changed_by=current_user.id,
        )
        db.add(existing)

    log = AuditLog(
        user_id=current_user.id,
        action="THRESHOLD_CHANGED",
        target_type="threshold_config",
        detail={
            "violation_type": violation_type,
            "previous_value": previous,
            "new_value": body.threshold,
        },
    )
    db.add(log)
    await db.commit()
    await db.refresh(existing)

    # Publish Redis cache-bust so workers pick up change within 5 s
    try:
        import redis as redis_lib
        from app.core.config import settings
        r = redis_lib.from_url(settings.redis_url)
        r.set(f"threshold:{violation_type}", str(body.threshold), ex=3600)
    except Exception:
        pass

    return ThresholdConfigRead.model_validate(existing)


# ---------------------------------------------------------------------------
# Cameras
# ---------------------------------------------------------------------------


@router.get("/cameras", response_model=list[CameraRead])
async def list_cameras(
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    rows = (await db.execute(select(Camera))).scalars().all()
    return [CameraRead.model_validate(r) for r in rows]


@router.post("/cameras", response_model=CameraRead, status_code=201)
async def create_camera(
    body: CameraCreate,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_admin),
):
    cam = Camera(**body.model_dump())
    db.add(cam)
    await db.commit()
    await db.refresh(cam)
    return CameraRead.model_validate(cam)


@router.patch("/cameras/{camera_id}", response_model=CameraRead)
async def update_camera(
    camera_id: uuid.UUID,
    body: CameraUpdate,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(require_admin),
):
    cam = await db.get(Camera, camera_id)
    if cam is None:
        raise HTTPException(status_code=404, detail="Camera not found")
    for field, value in body.model_dump(exclude_unset=True).items():
        setattr(cam, field, value)
    await db.commit()
    await db.refresh(cam)
    return CameraRead.model_validate(cam)
