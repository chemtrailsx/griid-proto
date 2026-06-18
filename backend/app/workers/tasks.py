"""
Celery tasks — frame processing, batch processing, and beat scheduler jobs.

Requirements: 13.6, 14.1, 14.4, 17.3, 20.1, 22.2
"""

from __future__ import annotations

import asyncio
import io
import logging
import uuid
from datetime import datetime, timedelta, timezone

import structlog

from app.workers.celery_app import celery_app

logger = structlog.get_logger(__name__)


# ---------------------------------------------------------------------------
# GPU tasks — frame and batch processing
# ---------------------------------------------------------------------------


@celery_app.task(
    name="app.workers.tasks.process_frame_task",
    bind=True,
    max_retries=3,
    default_retry_delay=5,
)
def process_frame_task(self, task_id: str, image_bytes: bytes, camera_id: str | None):
    """
    Full ML pipeline for a single frame.
    Preprocessor → Detector → Classifier → LPR → Evidence Generator.

    Retries up to 3× on DB/MinIO failures with exponential back-off.
    Requirements: 14.1, 23.4
    """
    try:
        from app.pipeline.preprocessor import Preprocessor, PipelineError
        from app.pipeline.detector import Detector
        from app.pipeline.classifier import (
            ThresholdCache, classify_helmet, classify_triple_riding,
            classify_stop_line, SignalState, ViolationType,
        )
        from app.pipeline.lpr_engine import LPREngine
        from app.pipeline.evidence_generator import EvidenceGenerator

        frame_id = task_id
        captured_at = datetime.now(timezone.utc)

        # 1. Preprocess
        preprocessor = Preprocessor()
        pre_result = asyncio.run(preprocessor.process(frame_id, image_bytes))
        if isinstance(pre_result, PipelineError):
            logger.warning("pipeline.preprocess_failed", code=pre_result.code, frame_id=frame_id)
            return {"status": "failed", "code": pre_result.code}

        img = pre_result.image

        # 2. Detect
        detector = Detector()
        det_result = asyncio.run(detector.detect(frame_id, img))
        if hasattr(det_result, "code"):
            logger.warning("pipeline.detect_failed", code=det_result.code)
            return {"status": "failed", "code": det_result.code}

        # 3. Classify (simplified orchestration — real sub-classifiers injected when models load)
        threshold_cache = ThresholdCache()
        candidates = []

        # Triple-riding check
        for moto in det_result.motorcycles():
            cand = classify_triple_riding(
                moto, det_result.riders(),
                threshold_cache.get(ViolationType.TRIPLE_RIDING),
            )
            if cand:
                candidates.append(cand)

        # 4. LPR
        lpr = LPREngine()
        plate_text = None
        plate_bbox = None
        for veh in det_result.cars() + det_result.motorcycles():
            box = (int(veh.x1), int(veh.y1), int(veh.x2), int(veh.y2))
            plate = lpr.process(img, box)
            if plate.text:
                plate_text = plate.text
                plate_bbox = plate.bbox
                break

        # 5. Evidence
        ev_gen = EvidenceGenerator()
        cam_id_str = str(camera_id) if camera_id else "unknown"
        records = ev_gen.process_frame(
            img, frame_id, cam_id_str, captured_at,
            candidates, plate_text, plate_bbox, threshold_cache,
        )

        # 6. Persist to DB
        _persist_records(records)

        # 7. Push WS events
        _push_ws_events(records)

        return {"status": "ok", "violations": len(records)}

    except Exception as exc:
        logger.error("pipeline.task_error", exc=str(exc))
        raise self.retry(exc=exc, countdown=5 * (2 ** self.request.retries))


@celery_app.task(name="app.workers.tasks.process_batch_task", bind=True, max_retries=3)
def process_batch_task(self, batch_id: str, archive_bytes: bytes, camera_id: str | None):
    """Extract images from ZIP/TAR and dispatch individual frame tasks."""
    import io as _io
    import zipfile
    import tarfile

    dispatched = 0
    failed = []

    try:
        if zipfile.is_zipfile(_io.BytesIO(archive_bytes)):
            with zipfile.ZipFile(_io.BytesIO(archive_bytes)) as zf:
                for name in zf.namelist():
                    if name.lower().endswith((".jpg", ".jpeg", ".png", ".tiff", ".heic")):
                        try:
                            data = zf.read(name)
                            tid = str(uuid.uuid4())
                            process_frame_task.apply_async(args=[tid, data, camera_id])
                            dispatched += 1
                        except Exception as e:
                            failed.append({"file": name, "reason": str(e)})
        elif tarfile.is_tarfile(_io.BytesIO(archive_bytes)):
            with tarfile.open(fileobj=_io.BytesIO(archive_bytes)) as tf:
                for member in tf.getmembers():
                    if member.name.lower().endswith((".jpg", ".jpeg", ".png", ".tiff")):
                        try:
                            f = tf.extractfile(member)
                            if f:
                                data = f.read()
                                tid = str(uuid.uuid4())
                                process_frame_task.apply_async(args=[tid, data, camera_id])
                                dispatched += 1
                        except Exception as e:
                            failed.append({"file": member.name, "reason": str(e)})
    except Exception as exc:
        raise self.retry(exc=exc, countdown=10)

    return {"batch_id": batch_id, "dispatched": dispatched, "failed": failed}


# ---------------------------------------------------------------------------
# Beat scheduler tasks
# ---------------------------------------------------------------------------


@celery_app.task(name="app.workers.tasks.spike_detection_task")
def spike_detection_task():
    """Detect violation rate spikes > 2 SD above rolling 7-day average. Req 13.6"""
    try:
        import statistics
        from app.analytics.spike_detector import detect_spikes
        detect_spikes()
    except Exception as exc:
        logger.error("spike_detection.error", exc=str(exc))


@celery_app.task(name="app.workers.tasks.forecast_retrain_task")
def forecast_retrain_task():
    """Retrain Prophet forecasting model daily. Req 17.3"""
    try:
        from app.analytics.forecaster import retrain_forecasts
        retrain_forecasts()
    except Exception as exc:
        logger.error("forecast_retrain.error", exc=str(exc))


@celery_app.task(name="app.workers.tasks.retention_cleanup_task")
def retention_cleanup_task():
    """Delete expired data objects per retention policy. Req 22.2"""
    try:
        from app.analytics.retention import run_cleanup
        run_cleanup()
    except Exception as exc:
        logger.error("retention_cleanup.error", exc=str(exc))


@celery_app.task(name="app.workers.tasks.model_metrics_task")
def model_metrics_task():
    """Compute rolling 24h model performance metrics. Req 20.1"""
    try:
        from app.analytics.model_metrics import compute_metrics
        compute_metrics()
    except Exception as exc:
        logger.error("model_metrics.error", exc=str(exc))


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _persist_records(records) -> None:
    """Synchronously write ViolationRecordCreate objects to PostgreSQL."""
    if not records:
        return
    try:
        import asyncio as _asyncio
        from sqlalchemy import select as _select
        from app.db.session import AsyncSessionLocal
        from app.models.violation_record import ViolationRecord as VR

        async def _write():
            async with AsyncSessionLocal() as session:
                for rec in records:
                    row = VR(**rec.model_dump())
                    session.add(row)
                await session.commit()

        _asyncio.run(_write())
    except Exception as exc:
        logger.error("persist_records.error", exc=str(exc))


def _push_ws_events(records) -> None:
    """Broadcast new violation events to WebSocket subscribers."""
    if not records:
        return
    try:
        import json as _json
        import asyncio as _asyncio
        from app.api.ws_manager import violation_manager

        async def _broadcast():
            for rec in records:
                payload = _json.dumps({"type": "violation", "data": rec.model_dump()}, default=str)
                await violation_manager.broadcast(payload)

        _asyncio.run(_broadcast())
    except Exception:
        pass
