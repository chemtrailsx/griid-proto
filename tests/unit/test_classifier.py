"""
Unit and property tests for backend/app/pipeline/classifier.py

Tasks 5.2, 5.5, 5.7, 5.9, 5.11, 5.12
Requirements: 3.2, 4.2, 5.1, 5.2, 6.2, 6.3, 7.2, 7.3, 8.1, 8.2, 16.1
"""

from __future__ import annotations

import math

import pytest
pytest.importorskip("cv2", reason="cv2 not installed; runs inside Docker")
from hypothesis import assume, given, settings, HealthCheck
from hypothesis import strategies as st

from backend.app.pipeline.classifier import (
    ViolationType,
    classify_helmet,
    classify_seatbelt,
    classify_triple_riding,
    classify_stop_line,
    classify_wrong_side,
    classify_illegal_parking,
    compute_severity,
)
from backend.app.pipeline.detector import BoundingBox


def _box(x1=0.0, y1=0.0, x2=100.0, y2=200.0, conf=0.9, cls_id=1):
    return BoundingBox(x1=x1, y1=y1, x2=x2, y2=y2,
                       confidence=conf, class_id=cls_id, class_name="rider")


def _rider_box(x1, y1, x2, y2):
    return BoundingBox(x1=x1, y1=y1, x2=x2, y2=y2, confidence=0.9,
                       class_id=7, class_name="rider")


# ---------------------------------------------------------------------------
# Property 4: Classifier threshold gating (Task 5.2)
# ---------------------------------------------------------------------------

@settings(max_examples=300, suppress_health_check=[HealthCheck.too_slow])
@given(
    threshold=st.floats(0.5, 0.99, allow_nan=False),
    score=st.floats(0.0, 1.0, allow_nan=False),
)
def test_property_4_helmet_threshold_gating(threshold, score):
    """Violation created iff score ≥ threshold. Req 3.2"""
    result = classify_helmet(_box(), score, head_occlusion_ratio=0.0, threshold=threshold)
    if score >= threshold:
        assert result is not None
    else:
        assert result is None


@settings(max_examples=300, suppress_health_check=[HealthCheck.too_slow])
@given(
    threshold=st.floats(0.5, 0.99, allow_nan=False),
    score=st.floats(0.0, 1.0, allow_nan=False),
)
def test_property_4_seatbelt_threshold_gating(threshold, score):
    """Violation created iff score ≥ threshold. Req 4.2"""
    result = classify_seatbelt(_box(), score, tinted_or_dark=False, threshold=threshold)
    if score >= threshold:
        assert result is not None
    else:
        assert result is None


# ---------------------------------------------------------------------------
# Property 5: Triple-riding detection threshold (Task 5.5)
# ---------------------------------------------------------------------------

@settings(max_examples=300, suppress_health_check=[HealthCheck.too_slow])
@given(
    rider_count=st.integers(0, 10),
    iou_val=st.floats(0.0, 1.0, allow_nan=False),
)
def test_property_5_triple_riding_threshold(rider_count, iou_val):
    """
    TRIPLE_RIDING created iff ≥ 3 riders have IoU ≥ 0.30 with the motorcycle.
    Req 5.1, 5.2
    """
    moto = _box(x1=0, y1=0, x2=100, y2=200)

    if iou_val >= 0.30:
        # Make riders that fully overlap the motorcycle (IoU ~1)
        riders = [_rider_box(5, 5, 95, 195) for _ in range(rider_count)]
    else:
        # Make riders far away (IoU = 0)
        riders = [_rider_box(500, 500, 600, 600) for _ in range(rider_count)]

    result = classify_triple_riding(moto, riders, threshold=0.60)

    qualifying = rider_count if iou_val >= 0.30 else 0
    if qualifying >= 3:
        assert result is not None
        assert result.metadata["rider_count"] == qualifying
    else:
        assert result is None


# ---------------------------------------------------------------------------
# Property 6: Stop-line classification correctness (Task 5.7)
# ---------------------------------------------------------------------------

@settings(max_examples=400, suppress_health_check=[HealthCheck.too_slow])
@given(
    front_edge=st.floats(-1000, 1000, allow_nan=False, allow_infinity=False),
    stop_line=st.floats(-1000, 1000, allow_nan=False, allow_infinity=False),
    signal=st.sampled_from(["RED", "GREEN", "UNKNOWN"]),
)
def test_property_6_stop_line_correctness(front_edge, stop_line, signal):
    """Exact record type for every (position, signal) combo. Req 6.2, 6.3"""
    box = BoundingBox(x1=0, y1=0, x2=100, y2=front_edge,
                      confidence=0.9, class_id=0, class_name="car")
    result = classify_stop_line(box, stop_line_y=stop_line,
                                signal_state=signal, threshold=0.5, confidence_score=0.9)
    crossed = front_edge >= stop_line
    if not crossed:
        assert result is None
    elif signal == "RED":
        assert result is not None
        assert result.violation_type == ViolationType.RED_LIGHT_VIOLATION
    else:
        assert result is not None
        assert result.violation_type == ViolationType.STOP_LINE_VIOLATION


# ---------------------------------------------------------------------------
# Property 7: Wrong-side driving requires 3 confirming frames (Task 5.9)
# ---------------------------------------------------------------------------

@settings(max_examples=400, suppress_health_check=[HealthCheck.too_slow])
@given(
    deviation=st.floats(-180.0, 180.0, allow_nan=False),
    frame_count=st.integers(0, 10),
)
def test_property_7_wrong_side_frame_requirement(deviation, frame_count):
    """Record created iff deviation > 120° AND count ≥ 3. Req 7.2, 7.3"""
    result = classify_wrong_side(
        _box(), deviation_angle_deg=deviation,
        confirming_frame_count=frame_count,
        threshold=0.5, confidence_score=0.8,
    )
    if deviation > 120.0 and frame_count >= 3:
        assert result is not None
    else:
        assert result is None


# ---------------------------------------------------------------------------
# Property 8: Illegal parking stationarity threshold (Task 5.11)
# ---------------------------------------------------------------------------

@settings(max_examples=300, suppress_health_check=[HealthCheck.too_slow])
@given(
    displacement=st.floats(0.0, 20.0, allow_nan=False),
    frame_count=st.integers(1, 50),
    in_zone=st.booleans(),
)
def test_property_8_illegal_parking_threshold(displacement, frame_count, in_zone):
    """Record created iff disp < 5, count ≥ 30, in_zone=True. Req 8.1, 8.2"""
    result = classify_illegal_parking(
        _box(), max_displacement_px=displacement,
        frame_count=frame_count, in_no_parking_zone=in_zone,
        threshold=0.5, confidence_score=0.8,
    )
    if displacement < 5.0 and frame_count >= 30 and in_zone:
        assert result is not None
    else:
        assert result is None


# ---------------------------------------------------------------------------
# Property 13: Severity score range invariant (Task 5.12)
# ---------------------------------------------------------------------------

@settings(max_examples=300, suppress_health_check=[HealthCheck.too_slow])
@given(
    vtype=st.sampled_from(list(ViolationType)),
    confidence=st.floats(0.0, 1.0, allow_nan=False),
)
def test_property_13_severity_range(vtype, confidence):
    """Severity always in [1, 5]. Req 16.1"""
    score = compute_severity(vtype, confidence)
    assert isinstance(score, int)
    assert 1 <= score <= 5


# ---------------------------------------------------------------------------
# Boundary unit tests
# ---------------------------------------------------------------------------

def test_helmet_inconclusive_above_60pct_occlusion():
    assert classify_helmet(_box(), 0.95, head_occlusion_ratio=0.61, threshold=0.7) is None

def test_helmet_conclusive_at_60pct_occlusion():
    assert classify_helmet(_box(), 0.95, head_occlusion_ratio=0.60, threshold=0.7) is not None

def test_seatbelt_inconclusive_when_tinted():
    assert classify_seatbelt(_box(), 0.95, tinted_or_dark=True, threshold=0.7) is None

def test_triple_riding_exactly_3_riders():
    moto = _box(x1=0, y1=0, x2=100, y2=200)
    riders = [_rider_box(5, 5, 95, 195) for _ in range(3)]
    result = classify_triple_riding(moto, riders, threshold=0.5)
    assert result is not None
    assert result.metadata["rider_count"] == 3

def test_triple_riding_2_riders_no_record():
    moto = _box(x1=0, y1=0, x2=100, y2=200)
    riders = [_rider_box(5, 5, 95, 195) for _ in range(2)]
    assert classify_triple_riding(moto, riders, threshold=0.5) is None

def test_wrong_side_exactly_120_no_record():
    assert classify_wrong_side(_box(), 120.0, 5, 0.5, 0.8) is None

def test_wrong_side_120_1_three_frames():
    assert classify_wrong_side(_box(), 120.1, 3, 0.5, 0.8) is not None

def test_illegal_parking_displacement_exactly_5_no_record():
    assert classify_illegal_parking(_box(), 5.0, 30, True, 0.5, 0.8) is None

def test_illegal_parking_displacement_4_99_record():
    assert classify_illegal_parking(_box(), 4.99, 30, True, 0.5, 0.8) is not None
