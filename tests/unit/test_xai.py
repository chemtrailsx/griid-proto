"""
Unit tests for backend/app/pipeline/xai_module.py

Task 8.2
Requirements: 11.1, 11.2, 11.3
"""

from __future__ import annotations

import numpy as np
import pytest
pytest.importorskip("cv2", reason="cv2 not installed; runs inside Docker")

from backend.app.pipeline.classifier import ViolationCandidate, ViolationType, compute_severity
from backend.app.pipeline.detector import BoundingBox
from backend.app.pipeline.xai_module import (
    XAIModule,
    bootstrap_confidence_interval,
    build_justification,
    build_overlay,
)


def _cand(vtype=ViolationType.HELMET_NON_COMPLIANCE, conf=0.85, metadata=None):
    box = BoundingBox(x1=10, y1=10, x2=60, y2=80,
                      confidence=conf, class_id=7, class_name="rider")
    return ViolationCandidate(
        violation_type=vtype, confidence_score=conf,
        severity_score=compute_severity(vtype, conf),
        detection_box=box,
        metadata=metadata or {},
        threshold_used=0.70,
    )


def _frame(h=100, w=100):
    return np.zeros((h, w, 3), dtype=np.uint8)


# ---------------------------------------------------------------------------
# Confidence intervals (Req 11.3)
# ---------------------------------------------------------------------------

def test_ci_lower_le_score_le_upper():
    for score in [0.0, 0.3, 0.5, 0.7, 0.9, 1.0]:
        lo, hi = bootstrap_confidence_interval(score)
        assert lo <= score <= hi, f"CI [{lo:.3f}, {hi:.3f}] doesn't contain {score}"

def test_ci_bounds_in_range():
    lo, hi = bootstrap_confidence_interval(0.8)
    assert 0.0 <= lo <= 1.0
    assert 0.0 <= hi <= 1.0
    assert lo <= hi

def test_ci_deterministic_with_seed():
    lo1, hi1 = bootstrap_confidence_interval(0.75, seed=42)
    lo2, hi2 = bootstrap_confidence_interval(0.75, seed=42)
    assert lo1 == lo2
    assert hi1 == hi2

def test_ci_high_confidence_narrow():
    lo, hi = bootstrap_confidence_interval(0.99, n_bootstrap=500)
    assert hi - lo < 0.15  # tight interval near certainty

def test_ci_low_confidence_wider_than_zero():
    lo, hi = bootstrap_confidence_interval(0.51)
    assert hi > lo


# ---------------------------------------------------------------------------
# Justification templates (Req 11.1)
# ---------------------------------------------------------------------------

def test_justification_contains_confidence():
    cand = _cand(conf=0.93)
    text = build_justification(cand)
    assert "0.93" in text

def test_justification_helmet():
    cand = _cand(ViolationType.HELMET_NON_COMPLIANCE, conf=0.88)
    text = build_justification(cand)
    assert "helmet" in text.lower()

def test_justification_seatbelt():
    cand = _cand(ViolationType.SEATBELT_NON_COMPLIANCE, conf=0.77)
    text = build_justification(cand)
    assert "seatbelt" in text.lower() or "belt" in text.lower()

def test_justification_triple_riding_includes_count():
    cand = _cand(ViolationType.TRIPLE_RIDING, metadata={"rider_count": 3})
    text = build_justification(cand)
    assert "3" in text

def test_justification_red_light():
    cand = _cand(ViolationType.RED_LIGHT_VIOLATION,
                 metadata={"front_edge_y": 450.0, "stop_line_y": 400.0, "signal_state": "RED"})
    text = build_justification(cand)
    assert "red" in text.lower() or "RED" in text

def test_justification_stop_line():
    cand = _cand(ViolationType.STOP_LINE_VIOLATION,
                 metadata={"front_edge_y": 450.0, "stop_line_y": 400.0, "signal_state": "UNKNOWN"})
    text = build_justification(cand)
    assert "stop" in text.lower() or "line" in text.lower()

def test_justification_wrong_side():
    cand = _cand(ViolationType.WRONG_SIDE_DRIVING,
                 metadata={"deviation_angle_deg": 150.5, "confirming_frames": 4})
    text = build_justification(cand)
    assert "150.5" in text or "150" in text

def test_justification_illegal_parking():
    cand = _cand(ViolationType.ILLEGAL_PARKING,
                 metadata={"max_displacement_px": 2.1, "stationary_frame_count": 35})
    text = build_justification(cand)
    assert "35" in text or "park" in text.lower()

def test_justification_fallback_for_unknown_type():
    cand = _cand()
    cand.violation_type = "UNKNOWN_TYPE"  # not in template map
    text = build_justification(cand)
    assert len(text) > 0  # still produces something


# ---------------------------------------------------------------------------
# Saliency overlay (Req 11.2)
# ---------------------------------------------------------------------------

def test_overlay_returns_png_bytes():
    cand = _cand()
    result = build_overlay(_frame(), cand)
    assert result is not None
    assert result[:4] == b"\x89PNG"

def test_overlay_none_on_zero_size_box():
    box = BoundingBox(x1=0, y1=0, x2=0, y2=0,
                      confidence=0.9, class_id=7, class_name="rider")
    cand = ViolationCandidate(
        violation_type=ViolationType.HELMET_NON_COMPLIANCE,
        confidence_score=0.85, severity_score=4,
        detection_box=box, threshold_used=0.7,
    )
    # Should not crash; may return None or a PNG
    result = build_overlay(_frame(), cand)
    assert result is None or result[:4] == b"\x89PNG"


# ---------------------------------------------------------------------------
# XAIModule integration (Req 11.1–11.3)
# ---------------------------------------------------------------------------

def test_xai_module_full_pipeline():
    module = XAIModule()
    cand = _cand(ViolationType.HELMET_NON_COMPLIANCE, conf=0.9)
    result = module.process(_frame(), cand)

    assert isinstance(result.justification, str)
    assert len(result.justification) > 10
    assert result.confidence_lower <= cand.confidence_score <= result.confidence_upper
    assert result.overlay_png is None or result.overlay_png[:4] == b"\x89PNG"
