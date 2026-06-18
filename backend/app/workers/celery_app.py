"""
Celery application instance and beat schedule configuration.

Requirements: 13.6, 14.1, 14.4, 17.3, 20.1, 22.2
"""

from __future__ import annotations

from celery import Celery
from celery.schedules import crontab

from app.core.config import settings

celery_app = Celery(
    "atvds",
    broker=settings.celery_broker_url,
    backend=settings.celery_result_backend,
    include=["app.workers.tasks"],
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    task_reject_on_worker_lost=True,
    task_default_retry_delay=5,
    task_max_retries=3,
    # Dead-letter: tasks that exceed max retries go to a dedicated queue
    task_routes={
        "app.workers.tasks.process_frame_task": {"queue": "gpu"},
        "app.workers.tasks.process_batch_task": {"queue": "gpu"},
        "app.workers.tasks.spike_detection_task": {"queue": "celery"},
        "app.workers.tasks.forecast_retrain_task": {"queue": "celery"},
        "app.workers.tasks.retention_cleanup_task": {"queue": "celery"},
        "app.workers.tasks.model_metrics_task": {"queue": "celery"},
    },
    beat_schedule={
        "spike-detection-every-30s": {
            "task": "app.workers.tasks.spike_detection_task",
            "schedule": 30.0,
        },
        "forecast-retrain-daily": {
            "task": "app.workers.tasks.forecast_retrain_task",
            "schedule": crontab(hour=2, minute=0),
        },
        "retention-cleanup-daily": {
            "task": "app.workers.tasks.retention_cleanup_task",
            "schedule": crontab(hour=3, minute=0),
        },
        "model-metrics-every-hour": {
            "task": "app.workers.tasks.model_metrics_task",
            "schedule": crontab(minute=0),
        },
    },
)
