"""
Property and unit tests for evidence_generator.py

Tasks 7.3, 7.4, 7.5
Requirements: 10.2, 10.4, 10.6, 12.1, 12.2, 21.4
"""

from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone

import numpy as np
import pytest
pytest.importorskip("cv2", reason="cv2 not installed; runs inside Docker")
from hypothesis import given, settings, HealthCheck
from hypothesis import strategies as st

from backend.app.pipeline.classifier import (
    ViolationCandidate, ViolationType, compute_severity,
)
from backend.app.pipeline.detector import BoundingBox
from backend.app.pipeline.evidence_generator import (
    EvidenceGenerator, build_image_key, encode_png, sha256_hex,
)

_IMG_KEY_RE = re.compile(
    r"^[A-Za-z0-9_\-]+_\d{4}-\d{2}-\d{2}T[\d:\.\-]+Z?_[A-Z_]+\.png$"
)
_HASH_RE = re.compile(r"^[0-9a-f]{64}$")


def _cand(vtype=ViolationType.HELMET_NON_COMPLIANCE, conf=0.85):
    box = BoundingBox(x1=10, y1=10, x2=60, y2=80, confidence=conf,
                      class_id=7, class_name="rider")
    sev = compute_severity(vtype, conf)
    return ViolationCandidate(
        violation_type=vtype, confidence_score=conf,
        severity_score=sev, detection_box=box, threshold_used=0.70,
    )


def _frame():
    return np.zeros((720, 1280, 3), dtype=np.uint8)


# ---------------------------------------------------------------------------
# Property 11: Evidence artefact conformance (Task 7.3)
# ---------------------------------------------------------------------------

@settings(max_examples=100, suppress_health_check=[HealthCheck.too_slow])
@given(vtype=st.sampled_from(list(ViolationType)), conf=st.floats(0.5, 1.0, allow_nan=False))
def test_property_11_image_key_format(vtype, conf):
    """annotated_image_path filename matches naming convention. Req 10.2"""
    ts = datetime(2025, 6, 15, 10, 30, 0, tzinfo=timezone.utc)
    key = build_image_key("cam-01", ts, vtype.value)
    assert _IMG_KEY_RE.match(key), f"Key {key!r} does not match expected pattern"


@settings(max_examples=50, suppress_health_check=[HealthCheck.too_slow])
@given(size=st.integers(10, 200))
def test_property_11_image_hash_format(size):
    """SHA-256 hash is always a 64-char lowercase hex string. Req 10.6"""
    frame = np.zeros((size, size, 3), dtype=np.uint8)
    png = encode_png(frame)
    h = sha256_hex(png)
    assert _HASH_RE.match(h), f"Hash {h!r} does not match expected format"


# ---------------------------------------------------------------------------
# Property 12: Multi-violation frame grouping completeness (Task 7.4)
# ---------------------------------------------------------------------------

@settings(max_examples=100, suppress_health_check=[HealthCheck.too_slow])
@given(n=st.integers(1, 10))
def test_property_12_all_records_share_frame_id(n):
    """Exactly N ViolationRecords, all sharing the same frame_id. Req 10.4, 12.1"""
    gen = EvidenceGenerator(storage_client=None)
    frame = _frame()
    frame_id = str(uuid.uuid4())
    violations = [ViolationType.HELMET_NON_COMPLIANCE, ViolationType.RED_LIGHT_VIOLATION,
                  ViolationType.TRIPLE_RIDING, ViolationType.SEATBELT_NON_COMPLIANCE,
                  ViolationType.STOP_LINE_VIOLATION, ViolationType.WRONG_SIDE_DRIVING,
                  ViolationType.ILLEGAL_PARKING]
    candidates = [_cand(violations[i % len(violations)]) for i in range(n)]
    records = gen.process_frame(
        frame, frame_id, "cam-01",
        datetime(2025, 1, 1, tzinfo=timezone.utc), candidates,
        plate_text="MH12AB1234",
    )
    assert len(records) == n
    for r in records:
        assert str(r.frame_id) == frame_id


# ---------------------------------------------------------------------------
# Property 14 / Task 7.5: Threshold historical immutability
# ---------------------------------------------------------------------------

@settings(max_examples=100, suppress_health_check=[HealthCheck.too_slow])
@given(
    threshold_at_creation=st.floats(0.5, 0.99, allow_nan=False),
    threshold_after_change=st.floats(0.5, 0.99, allow_nan=False),
)
def test_property_14_threshold_immutability(threshold_at_creation, threshold_after_change):
    """threshold_at_detection is snapshotted at creation, never mutated. Req 21.4"""
    from backend.app.pipeline.classifier import ThresholdCache

    cache = ThresholdCache({ViolationType.HELMET_NON_COMPLIANCE: threshold_at_creation})
    gen = EvidenceGenerator(storage_client=None)
    frame = _frame()
    frame_id = str(uuid.uuid4())
    cand = _cand(conf=threshold_at_creation)

    records = gen.process_frame(
        frame, frame_id, "cam-01",
        datetime(2025, 1, 1, tzinfo=timezone.utc), [cand],
        threshold_cache=cache,
    )
    assert len(records) == 1
    original_threshold = records[0].threshold_at_detection

    # Simulate threshold change AFTER record creation
    cache.set(ViolationType.HELMET_NON_COMPLIANCE, threshold_after_change)

    # The persisted record must not change
    assert records[0].threshold_at_detection == original_threshold


# ---------------------------------------------------------------------------
# Unit tests
# ---------------------------------------------------------------------------

def test_encode_png_returns_bytes():
    frame = _frame()
    result = encode_png(frame)
    assert isinstance(result, bytes)
    assert result[:4] == b"\x89PNG"

def test_sha256_deterministic():
    data = b"test data"
    assert sha256_hex(data) == sha256_hex(data)
    assert len(sha256_hex(data)) == 64

def test_image_key_iso8601_format():
    ts = datetime(2025, 6, 15, 10, 30, 0, 123000, tzinfo=timezone.utc)
    key = build_image_key("cam01", ts, "HELMET_NON_COMPLIANCE")
    assert "2025-06-15" in key
    assert "HELMET_NON_COMPLIANCE" in key
    assert key.endswith(".png")

def test_no_candidates_returns_empty():
    gen = EvidenceGenerator(storage_client=None)
    result = gen.process_frame(_frame(), str(uuid.uuid4()), "cam", datetime.now(timezone.utc), [])
    assert result == []

def test_gdpr_mode_sets_flag():
    gen = EvidenceGenerator(storage_client=None, gdpr_mode=True)
    records = gen.process_frame(
        _frame(), str(uuid.uuid4()), "cam",
        datetime.now(timezone.utc), [_cand()],
    )
    assert records[0].is_gdpr_blurred is True
