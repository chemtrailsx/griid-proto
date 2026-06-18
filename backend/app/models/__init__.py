"""ORM model package — exports all mapped classes and the declarative base.

Import order matters: ``Base`` must be imported before any model so that
the mapper registry is populated correctly.  All models are imported here
so that Alembic's ``autogenerate`` and ``env.py`` can discover them by
simply importing this package.

Usage::

    from app.models import Base, User, Camera, ViolationRecord, ...
"""

from app.models.base import Base
from app.models.user import User
from app.models.api_key import APIKey
from app.models.camera import Camera
from app.models.violation_record import ViolationRecord
from app.models.violation_group import ViolationGroup
from app.models.violation_forecast import ViolationForecast
from app.models.threshold_config import ThresholdConfig
from app.models.model_metric import ModelMetric
from app.models.audit_log import AuditLog

__all__ = [
    "Base",
    "User",
    "APIKey",
    "Camera",
    "ViolationRecord",
    "ViolationGroup",
    "ViolationForecast",
    "ThresholdConfig",
    "ModelMetric",
    "AuditLog",
]
