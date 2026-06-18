"""
Violations CRUD endpoints.

Requirements: 10.3, 10.4, 15.2–15.4, 15.8, 19.2, 23.1, 23.4
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import and_, select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, require_operator
from app.db.session import get_db
from app.models.audit_log import AuditLog
from app.models.user import User
from app.models.violation_record import ViolationRecord
from app.schemas.violation import ViolationRecordList, ViolationRecordRead, ViolationRecordUpdate

router = APIRouter(prefix="/violations", tags=["violations"])


@router.get("", response_model=ViolationRecordList)
async def list_violations(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=500),
    violation_type: Optional[str] = Query(None),
    camera_id: Optional[uuid.UUID] = Query(None),
    plate_substring: Optional[str] = Query(None),
    min_confidence: Optional[float] = Query(None, ge=0.0, le=1.0),
    min_severity: Optional[int] = Query(None, ge=1, le=5),
    date_from: Optional[datetime] = Query(None),
    date_to: Optional[datetime] = Query(None),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    filters = []
    if violation_type:
        filters.append(ViolationRecord.violation_type == violation_type)
    if camera_id:
        filters.append(ViolationRecord.camera_id == camera_id)
    if plate_substring:
        filters.append(ViolationRecord.license_plate_text.ilike(f"%{plate_substring}%"))
    if min_confidence is not None:
        filters.append(ViolationRecord.confidence_score >= min_confidence)
    if min_severity is not None:
        filters.append(ViolationRecord.severity_score >= min_severity)
    if date_from:
        filters.append(ViolationRecord.captured_at >= date_from)
    if date_to:
        filters.append(ViolationRecord.captured_at <= date_to)

    count_q = select(func.count(ViolationRecord.id))
    if filters:
        count_q = count_q.where(and_(*filters))
    total = (await db.execute(count_q)).scalar_one()

    data_q = (
        select(ViolationRecord)
        .order_by(ViolationRecord.severity_score.desc(), ViolationRecord.captured_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    if filters:
        data_q = data_q.where(and_(*filters))
    rows = (await db.execute(data_q)).scalars().all()

    return ViolationRecordList(
        items=[ViolationRecordRead.model_validate(r) for r in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/{violation_id}", response_model=ViolationRecordRead)
async def get_violation(
    violation_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    row = await db.get(ViolationRecord, violation_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Violation not found")
    return ViolationRecordRead.model_validate(row)


@router.patch("/{violation_id}/status", response_model=ViolationRecordRead)
async def update_violation_status(
    violation_id: uuid.UUID,
    body: ViolationRecordUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_operator),
):
    from datetime import timezone
    row = await db.get(ViolationRecord, violation_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Violation not found")

    row.operator_status = body.operator_status
    row.reviewed_by = current_user.id
    row.reviewed_at = datetime.now(timezone.utc)

    log = AuditLog(
        user_id=current_user.id,
        action=f"VIOLATION_{body.operator_status}",
        target_type="violation_record",
        target_id=violation_id,
        detail={"status": body.operator_status},
    )
    db.add(log)
    await db.commit()
    await db.refresh(row)
    return ViolationRecordRead.model_validate(row)
