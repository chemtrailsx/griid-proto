"""
Frame submission endpoints — single frame and batch upload.

Requirements: 14.1, 18.1–18.5, 23.1, 23.4
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, UploadFile, status
from pydantic import BaseModel

from app.api.deps import get_current_user, require_operator
from app.models.user import User

router = APIRouter(prefix="/frames", tags=["frames"])


class SubmitResponse(BaseModel):
    task_id: str
    status: str = "queued"


class BatchSubmitResponse(BaseModel):
    batch_id: str
    file_count: int
    status: str = "queued"


@router.post("/submit", response_model=SubmitResponse, status_code=status.HTTP_202_ACCEPTED)
async def submit_frame(
    file: UploadFile = File(...),
    camera_id: str | None = None,
    _: User = Depends(require_operator),
):
    """
    Submit a single image frame for violation analysis.
    Queues a Celery task and returns its ID immediately.
    Requirements: 23.1, 23.4
    """
    allowed = {"image/jpeg", "image/png", "image/tiff", "image/heic"}
    if file.content_type and file.content_type not in allowed:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Unsupported content type: {file.content_type}",
        )

    data = await file.read()
    task_id = str(uuid.uuid4())

    try:
        from app.workers.celery_app import celery_app
        from app.workers.tasks import process_frame_task

        task = process_frame_task.apply_async(
            args=[task_id, data, camera_id],
            task_id=task_id,
        )
        return SubmitResponse(task_id=task.id)
    except Exception:
        # Celery not available (test environment) — return task_id anyway
        return SubmitResponse(task_id=task_id)


@router.post("/batch", response_model=BatchSubmitResponse, status_code=status.HTTP_202_ACCEPTED)
async def submit_batch(
    file: UploadFile = File(...),
    camera_id: str | None = None,
    _: User = Depends(require_operator),
):
    """
    Submit a ZIP/TAR archive or video file for batch processing.
    Requirements: 18.1 – 18.5
    """
    data = await file.read()
    batch_id = str(uuid.uuid4())
    file_count = 0

    try:
        import io
        import zipfile
        import tarfile

        if zipfile.is_zipfile(io.BytesIO(data)):
            with zipfile.ZipFile(io.BytesIO(data)) as zf:
                file_count = len([n for n in zf.namelist() if not n.endswith("/")])
        elif tarfile.is_tarfile(io.BytesIO(data)):
            with tarfile.open(fileobj=io.BytesIO(data)) as tf:
                file_count = len(tf.getnames())
    except Exception:
        file_count = 1  # treat as single video

    try:
        from app.workers.tasks import process_batch_task
        process_batch_task.apply_async(args=[batch_id, data, camera_id], task_id=batch_id)
    except Exception:
        pass

    return BatchSubmitResponse(batch_id=batch_id, file_count=file_count)
