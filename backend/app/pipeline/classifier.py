"""
Classifier — rule-engine dispatcher for all violation sub-classifiers.

Reads per-violation confidence thresholds from Redis (populated from the
``threshold_config`` table) and routes each detection to the appropriate
sub-classifier.  Assigns severity scores 1–5 per violation type.

Requirements: 3.x, 4.x, 5.x, 6.x, 7.x, 8.x, 16.1, 21.2, 21.4
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from app.pipeline.detector import BoundingBox, DetectionResult, compute_iou

# ---------------------------------------------------------------------------
# Violation types and severity map
# ---------------------------------------------------------------------------


class ViolationType(str, Enum):
    HELMET_NON_COMPLIANCE = "HELMET_NON_COMPLIANCE"
    SEATBELT_NON_COMPLIANCE = "SEATBELT_NON_COMPLIANCE"
    TRIPLE_RIDING = "TRIPLE_RIDING"
    RED_LIGHT_VIOLATION = "RED_LIGHT_VIOLATION"
    STOP_LINE_VIOLATION = "STOP_LINE_VIOLATION"
    WRONG_SIDE_DRIVING = "WRONG_SIDE_DRIVING"
    ILLEGAL_PARKING = "ILLEGAL_PARKING"


# Base severity scores per violation type (Requirements 16.1)
_BASE_SEVERITY: dict[ViolationType, int] = {
    ViolationType.RED_LIGHT_VIOLATION: 5,
    ViolationType.WRONG_SIDE_DRIVING: 5,
    ViolationType.TRIPLE_RIDING: 4,
    ViolationType.HELMET_NON_COMPLIANCE: 4,
    ViolationType.SEATBELT_NON_COMPLIANCE: 3,
    ViolationType.STOP_LINE_VIOLATION: 3,
    ViolationType.ILLEGAL_PARKING: 2,
}

# Default thresholds when Redis cache is unavailable
_DEFAULT_THRESHOLDS: dict[str, float] = {
    ViolationType.HELMET_NON_COMPLIANCE: 0.70,
    ViolationType.SEATBELT_NON_COMPLIANCE: 0.70,
    ViolationType.TRIPLE_RIDING: 0.60,
    ViolationType.RED_LIGHT_VIOLATION: 0.75,
    ViolationType.STOP_LINE_VIOLATION: 0.65,
    ViolationType.WRONG_SIDE_DRIVING: 0.70,
    ViolationType.ILLEGAL_PARKING: 0.65,
}

# IoU thresholds
_RIDER_MOTORCYCLE_IOU = 0.30
_TRIPLE_RIDING_MIN_RIDERS = 3
_WRONG_SIDE_DEVIATION_DEG = 120.0
_WRONG_SIDE_MIN_FRAMES = 3
_ILLEGAL_PARKING_DISPLACEMENT_PX = 5.0
_ILLEGAL_PARKING_MIN_FRAMES = 30
_HEAD_OCCLUSION_THRESHOLD = 0.60


# ---------------------------------------------------------------------------
# ViolationCandidate — lightweight record produced by sub-classifiers
# ---------------------------------------------------------------------------


@dataclass
class ViolationCandidate:
    """
    Produced by a sub-classifier when a violation is detected.
    Consumed by EvidenceGenerator to create a full ViolationRecord.
    """

    violation_type: str
    confidence_score: float
    severity_score: int
    detection_box: BoundingBox
    metadata: dict[str, Any] = field(default_factory=dict)
    threshold_used: float = 0.0


# ---------------------------------------------------------------------------
# Severity scoring helper
# ---------------------------------------------------------------------------


def compute_severity(
    violation_type: ViolationType | str,
    confidence_score: float,
) -> int:
    """
    Compute a severity score in [1, 5] from violation type + confidence.

    Base severity comes from _BASE_SEVERITY; confidence nudges the score
    up by 1 for very high confidence (≥ 0.95) and down by 1 for low
    confidence (< 0.60), subject to clamping.

    Requirements: 16.1
    """
    vtype = ViolationType(violation_type) if isinstance(violation_type, str) else violation_type
    base = _BASE_SEVERITY.get(vtype, 3)

    if confidence_score >= 0.95:
        score = base + 1
    elif confidence_score < 0.60:
        score = base - 1
    else:
        score = base

    return int(max(1, min(5, score)))


# ---------------------------------------------------------------------------
# Threshold resolver (reads from Redis or falls back to defaults)
# ---------------------------------------------------------------------------


class ThresholdCache:
    """
    Thin abstraction over a threshold store.

    In production this wraps a Redis client.  In tests a plain dict is
    injected so no external services are needed.

    Requirements: 21.2, 21.4
    """

    def __init__(self, store: dict[str, float] | None = None) -> None:
        self._store: dict[str, float] = store or dict(_DEFAULT_THRESHOLDS)

    def get(self, violation_type: str) -> float:
        return self._store.get(violation_type, _DEFAULT_THRESHOLDS.get(violation_type, 0.70))

    def set(self, violation_type: str, value: float) -> None:
        self._store[violation_type] = value

    @classmethod
    def from_redis(cls, redis_client: Any, key_prefix: str = "threshold:") -> "ThresholdCache":
        """Load thresholds from Redis hash."""
        store: dict[str, float] = dict(_DEFAULT_THRESHOLDS)
        try:
            for vtype in ViolationType:
                val = redis_client.get(f"{key_prefix}{vtype.value}")
                if val is not None:
                    store[vtype.value] = float(val)
        except Exception:  # noqa: BLE001
            pass  # fall back to defaults on Redis failure
        return cls(store)


# ---------------------------------------------------------------------------
# Sub-classifier: Helmet non-compliance (Requirements 3.x)
# ---------------------------------------------------------------------------


def classify_helmet(
    rider_box: BoundingBox,
    confidence_score: float,
    head_occlusion_ratio: float,
    threshold: float,
) -> ViolationCandidate | None:
    """
    Determine helmet compliance for a single rider.

    Returns a ViolationCandidate if a violation is detected, None otherwise.

    Requirements: 3.1, 3.2, 3.3
    """
    # Inconclusive when head is too occluded (Req 3.3)
    if head_occlusion_ratio > _HEAD_OCCLUSION_THRESHOLD:
        return None

    # Only flag when confidence meets the threshold (Req 3.2)
    if confidence_score < threshold:
        return None

    severity = compute_severity(ViolationType.HELMET_NON_COMPLIANCE, confidence_score)
    return ViolationCandidate(
        violation_type=ViolationType.HELMET_NON_COMPLIANCE,
        confidence_score=confidence_score,
        severity_score=severity,
        detection_box=rider_box,
        metadata={"head_occlusion_ratio": head_occlusion_ratio},
        threshold_used=threshold,
    )


# ---------------------------------------------------------------------------
# Sub-classifier: Seatbelt non-compliance (Requirements 4.x)
# ---------------------------------------------------------------------------


def classify_seatbelt(
    car_box: BoundingBox,
    confidence_score: float,
    tinted_or_dark: bool,
    threshold: float,
) -> ViolationCandidate | None:
    """
    Requirements: 4.1, 4.2, 4.3
    """
    if tinted_or_dark:
        return None  # inconclusive

    if confidence_score < threshold:
        return None

    severity = compute_severity(ViolationType.SEATBELT_NON_COMPLIANCE, confidence_score)
    return ViolationCandidate(
        violation_type=ViolationType.SEATBELT_NON_COMPLIANCE,
        confidence_score=confidence_score,
        severity_score=severity,
        detection_box=car_box,
        threshold_used=threshold,
    )


# ---------------------------------------------------------------------------
# Sub-classifier: Triple riding (Requirements 5.x)
# ---------------------------------------------------------------------------


def classify_triple_riding(
    motorcycle_box: BoundingBox,
    rider_boxes: list[BoundingBox],
    threshold: float,
    iou_threshold: float = _RIDER_MOTORCYCLE_IOU,
) -> ViolationCandidate | None:
    """
    Count riders whose bounding boxes overlap the motorcycle box by
    IoU ≥ iou_threshold.  Emit a violation when ≥ 3 riders qualify.

    Requirements: 5.1, 5.2, 5.3
    """
    qualifying: list[BoundingBox] = []
    for rider in rider_boxes:
        iou = compute_iou(
            (motorcycle_box.x1, motorcycle_box.y1, motorcycle_box.x2, motorcycle_box.y2),
            (rider.x1, rider.y1, rider.x2, rider.y2),
        )
        if iou >= iou_threshold:
            qualifying.append(rider)

    if len(qualifying) < _TRIPLE_RIDING_MIN_RIDERS:
        return None

    confidence_score = float(min(b.confidence for b in qualifying))
    if confidence_score < threshold:
        return None

    severity = compute_severity(ViolationType.TRIPLE_RIDING, confidence_score)
    return ViolationCandidate(
        violation_type=ViolationType.TRIPLE_RIDING,
        confidence_score=confidence_score,
        severity_score=severity,
        detection_box=motorcycle_box,
        metadata={"rider_count": len(qualifying)},
        threshold_used=threshold,
    )


# ---------------------------------------------------------------------------
# Sub-classifier: Stop-line / red-light (Requirements 6.x)
# ---------------------------------------------------------------------------


class SignalState(str, Enum):
    RED = "RED"
    GREEN = "GREEN"
    UNKNOWN = "UNKNOWN"


def classify_stop_line(
    vehicle_box: BoundingBox,
    stop_line_y: float,
    signal_state: str,
    threshold: float,
    confidence_score: float,
) -> ViolationCandidate | None:
    """
    Determine whether a vehicle has crossed the stop line.

    The "front edge" is the bottom of the bounding box (y2) since the
    camera is typically mounted above looking down.

    Requirements: 6.1, 6.2, 6.3
    """
    front_edge = vehicle_box.y2
    crossed = front_edge >= stop_line_y

    if not crossed:
        return None

    if confidence_score < threshold:
        return None

    signal = SignalState(signal_state) if signal_state in SignalState._value2member_map_ else SignalState.UNKNOWN

    if signal == SignalState.RED:
        vtype = ViolationType.RED_LIGHT_VIOLATION
    else:
        vtype = ViolationType.STOP_LINE_VIOLATION

    severity = compute_severity(vtype, confidence_score)
    return ViolationCandidate(
        violation_type=vtype,
        confidence_score=confidence_score,
        severity_score=severity,
        detection_box=vehicle_box,
        metadata={
            "front_edge_y": front_edge,
            "stop_line_y": stop_line_y,
            "signal_state": signal_state,
        },
        threshold_used=threshold,
    )


# ---------------------------------------------------------------------------
# Sub-classifier: Wrong-side driving (Requirements 7.x)
# ---------------------------------------------------------------------------


def classify_wrong_side(
    vehicle_box: BoundingBox,
    deviation_angle_deg: float,
    confirming_frame_count: int,
    threshold: float,
    confidence_score: float,
) -> ViolationCandidate | None:
    """
    Emit a WRONG_SIDE_DRIVING violation when:
      - deviation from legal direction > 120 degrees
      - at least 3 consecutive confirming frames

    Requirements: 7.2, 7.3
    """
    if deviation_angle_deg <= _WRONG_SIDE_DEVIATION_DEG:
        return None
    if confirming_frame_count < _WRONG_SIDE_MIN_FRAMES:
        return None
    if confidence_score < threshold:
        return None

    severity = compute_severity(ViolationType.WRONG_SIDE_DRIVING, confidence_score)
    return ViolationCandidate(
        violation_type=ViolationType.WRONG_SIDE_DRIVING,
        confidence_score=confidence_score,
        severity_score=severity,
        detection_box=vehicle_box,
        metadata={
            "deviation_angle_deg": deviation_angle_deg,
            "confirming_frames": confirming_frame_count,
        },
        threshold_used=threshold,
    )


# ---------------------------------------------------------------------------
# Sub-classifier: Illegal parking (Requirements 8.x)
# ---------------------------------------------------------------------------


def classify_illegal_parking(
    vehicle_box: BoundingBox,
    max_displacement_px: float,
    frame_count: int,
    in_no_parking_zone: bool,
    threshold: float,
    confidence_score: float,
) -> ViolationCandidate | None:
    """
    Emit an ILLEGAL_PARKING violation when:
      - max displacement < 5 px across all tracked frames
      - at least 30 consecutive stationary frames
      - vehicle centroid is inside a no-parking zone polygon

    Requirements: 8.1, 8.2
    """
    if max_displacement_px >= _ILLEGAL_PARKING_DISPLACEMENT_PX:
        return None
    if frame_count < _ILLEGAL_PARKING_MIN_FRAMES:
        return None
    if not in_no_parking_zone:
        return None
    if confidence_score < threshold:
        return None

    severity = compute_severity(ViolationType.ILLEGAL_PARKING, confidence_score)
    return ViolationCandidate(
        violation_type=ViolationType.ILLEGAL_PARKING,
        confidence_score=confidence_score,
        severity_score=severity,
        detection_box=vehicle_box,
        metadata={
            "max_displacement_px": max_displacement_px,
            "stationary_frame_count": frame_count,
        },
        threshold_used=threshold,
    )
