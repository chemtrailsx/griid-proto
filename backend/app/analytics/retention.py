"""Data retention cleanup task. Req 22.1–22.3"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone


def run_cleanup() -> None:
    """Delete data objects older than their configured retention periods."""
    from app.core.config import settings
    from app.db.session import AsyncSessionLocal
    from app.storage.minio_client import minio_client
    from app.models.audit_log import AuditLog
    from sqlalchemy import text, delete
    from app.models.violation_record import ViolationRecord

    async def _run():
        async with AsyncSessionLocal() as db:
            now = datetime.now(timezone.utc)

            # Delete expired violation records
            vr_cutoff = now - timedelta(days=settings.retention_violation_records_days)
            result = await db.execute(
                delete(ViolationRecord).where(ViolationRecord.captured_at < vr_cutoff)
                .returning(ViolationRecord.id, ViolationRecord.annotated_image_path)
            )
            deleted_rows = result.fetchall()

            # Delete associated MinIO objects
            for row_id, img_path in deleted_rows:
                if img_path:
                    try:
                        parts = img_path.split("/", 1)
                        if len(parts) == 2:
                            minio_client.delete_object(parts[0], parts[1])
                    except Exception:
                        pass
                log = AuditLog(
                    action="DATA_DELETED",
                    target_type="violation_record",
                    target_id=row_id,
                    detail={"reason": "retention_policy_expired"},
                )
                db.add(log)

            await db.commit()

    asyncio.run(_run())
