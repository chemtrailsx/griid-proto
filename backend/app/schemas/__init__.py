"""Pydantic v2 schema package — exports all request/response models.

All schemas are imported here so that application code can use a single
consistent import path::

    from app.schemas import ViolationRecordRead, CameraCreate, TokenResponse, ...
"""

# Common / shared
from app.schemas.common import ErrorResponse, PaginatedResponse

# Violation
from app.schemas.violation import (
    ViolationGroupRead,
    ViolationRecordCreate,
    ViolationRecordList,
    ViolationRecordRead,
    ViolationRecordUpdate,
)

# Camera
from app.schemas.camera import CameraCreate, CameraRead, CameraUpdate

# User / auth
from app.schemas.user import TokenResponse, UserCreate, UserLogin, UserRead, UserUpdate

# Threshold
from app.schemas.threshold import ThresholdConfigRead, ThresholdConfigUpdate

# Analytics
from app.schemas.analytics import (
    AggregationResult,
    CoOccurrenceRow,
    ForecastPoint,
    HeatmapPoint,
    ModelMetricRead,
)

__all__ = [
    # Common
    "ErrorResponse",
    "PaginatedResponse",
    # Violation
    "ViolationGroupRead",
    "ViolationRecordCreate",
    "ViolationRecordList",
    "ViolationRecordRead",
    "ViolationRecordUpdate",
    # Camera
    "CameraCreate",
    "CameraRead",
    "CameraUpdate",
    # User / auth
    "TokenResponse",
    "UserCreate",
    "UserLogin",
    "UserRead",
    "UserUpdate",
    # Threshold
    "ThresholdConfigRead",
    "ThresholdConfigUpdate",
    # Analytics
    "AggregationResult",
    "CoOccurrenceRow",
    "ForecastPoint",
    "HeatmapPoint",
    "ModelMetricRead",
]
