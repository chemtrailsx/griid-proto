"""
Unit and property tests for backend/app/pipeline/detector.py

Tasks 4.2, 4.3, 4.4
Requirements: 2.3, 2.4
"""

from __future__ import annotations

import pytest
pytest.importorskip("cv2", reason="cv2 not installed; runs inside Docker")
from hypothesis import given, settings, HealthCheck
from hypothesis import strategies as st

from backend.app.pipeline.detector import (
    BoundingBox,
    apply_nms,
    compute_iou,
    filter_by_confidence,
)


def _box(x1=0.0, y1=0.0, x2=100.0, y2=100.0, conf=0.9, cls_id=0):
    return BoundingBox(x1=x1, y1=y1, x2=x2, y2=y2, confidence=conf,
                       class_id=cls_id, class_name="car")


# ---------------------------------------------------------------------------
# Property 2: NMS produces non-redundant detections (Task 4.2)
# ---------------------------------------------------------------------------

@settings(max_examples=200, suppress_health_check=[HealthCheck.too_slow])
@given(
    raw_boxes=st.lists(
        st.tuples(
            st.floats(0, 1280), st.floats(0, 720),
            st.floats(0, 1280), st.floats(0, 720),
            st.floats(0.5, 1.0),
        ),
        min_size=0, max_size=30,
    )
)
def test_property_2_nms_non_redundant(raw_boxes):
    """All surviving box pairs must have IoU ≤ 0.45. Validates Req 2.3"""
    boxes = [
        BoundingBox(
            x1=min(x1, x2), y1=min(y1, y2),
            x2=max(x1, x2) + 1, y2=max(y1, y2) + 1,
            confidence=conf, class_id=0, class_name="car",
        )
        for x1, y1, x2, y2, conf in raw_boxes
    ]
    kept = apply_nms(boxes, iou_threshold=0.45)

    for i in range(len(kept)):
        for j in range(i + 1, len(kept)):
            iou = compute_iou(
                (kept[i].x1, kept[i].y1, kept[i].x2, kept[i].y2),
                (kept[j].x1, kept[j].y1, kept[j].x2, kept[j].y2),
            )
            assert iou <= 0.45 + 1e-6, f"IoU {iou:.4f} exceeds threshold after NMS"


# ---------------------------------------------------------------------------
# Property 3: Confidence gating (Task 4.3)
# ---------------------------------------------------------------------------

@settings(max_examples=300, suppress_health_check=[HealthCheck.too_slow])
@given(scores=st.lists(st.floats(0.0, 1.0, allow_nan=False, allow_infinity=False), min_size=0, max_size=50))
def test_property_3_confidence_gating(scores):
    """Every returned detection has conf ≥ 0.50; all conf < 0.50 are absent. Req 2.4"""
    boxes = [_box(conf=s) for s in scores]
    kept = filter_by_confidence(boxes, threshold=0.50)

    for b in kept:
        assert b.confidence >= 0.50, f"confidence {b.confidence} below threshold"

    below = [s for s in scores if s < 0.50]
    assert len(kept) == len(scores) - len(below)


# ---------------------------------------------------------------------------
# Task 4.4: Boundary unit tests
# ---------------------------------------------------------------------------

def test_confidence_exactly_050_included():
    boxes = [_box(conf=0.50)]
    assert len(filter_by_confidence(boxes)) == 1

def test_confidence_4999_excluded():
    boxes = [_box(conf=0.4999)]
    assert len(filter_by_confidence(boxes)) == 0

def test_nms_iou_exactly_045_suppressed():
    """Two identical boxes: IoU = 1.0 > 0.45 → one suppressed."""
    b1 = _box(conf=0.9)
    b2 = _box(conf=0.8)
    kept = apply_nms([b1, b2], iou_threshold=0.45)
    assert len(kept) == 1
    assert kept[0].confidence == 0.9

def test_nms_non_overlapping_both_kept():
    b1 = _box(x1=0, y1=0, x2=50, y2=50, conf=0.9)
    b2 = _box(x1=200, y1=200, x2=300, y2=300, conf=0.8)
    kept = apply_nms([b1, b2])
    assert len(kept) == 2

def test_empty_frame_no_detections():
    assert apply_nms([]) == []
    assert filter_by_confidence([]) == []

def test_single_detection_kept():
    b = _box(conf=0.75)
    assert apply_nms([b]) == [b]
    assert filter_by_confidence([b]) == [b]

def test_iou_identical_boxes_is_one():
    assert compute_iou((0, 0, 100, 100), (0, 0, 100, 100)) == pytest.approx(1.0)

def test_iou_non_overlapping_is_zero():
    assert compute_iou((0, 0, 50, 50), (100, 100, 200, 200)) == pytest.approx(0.0)
