"""
Property test for ViolationRecord JSON round-trip.

Task 2.3 — Property 15: API ViolationRecord JSON Round-Trip
Validates: Requirements 23.6

Asserts that serialising a ViolationRecordRead to JSON, deserialising it,
and serialising it again produces an identical JSON document (round-trip
property).
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from backend.app.schemas.violation import ViolationRecordRead


# ---------------------------------------------------------------------------
# Hypothesis strategies for building arbitrary ViolationRecordRead instances
# ---------------------------------------------------------------------------

_VIOLATION_TYPES = [
    "HELMET_NON_COMPLIANCE",
    "SEATBELT_NON_COMPLIANCE",
    "TRIPLE_RIDING",
    "RED_LIGHT_VIOLATION",
    "STOP_LINE_VIOLATION",
    "WRONG_SIDE_DRIVING",
    "ILLEGAL_PARKING",
]

_PLATE_STATUSES = ["VERIFIED", "UNVERIFIED", "PLATE_UNREADABLE"]
_OPERATOR_STATUSES = ["PENDING", "CONFIRMED", "DISMISSED"]


def _st_uuid() -> st.SearchStrategy[uuid.UUID]:
    return st.uuids()


def _st_aware_datetime() -> st.SearchStrategy[datetime]:
    """Generate timezone-aware datetimes (always UTC)."""
    return st.datetimes(
        min_value=datetime(2020, 1, 1),
        max_value=datetime(2030, 12, 31),
        timezones=st.just(timezone.utc),
    )


def _st_confidence() -> st.SearchStrategy[float]:
    return st.floats(min_value=0.0, max_value=1.0, allow_nan=False, allow_infinity=False)


def _st_violation_record() -> st.SearchStrategy[ViolationRecordRead]:
    """Build arbitrary but valid ViolationRecordRead instances."""
    return st.builds(
        ViolationRecordRead,
        id=_st_uuid(),
        frame_id=_st_uuid(),
        camera_id=st.one_of(st.none(), _st_uuid()),
        captured_at=_st_aware_datetime(),
        violation_type=st.sampled_from(_VIOLATION_TYPES),
        confidence_score=_st_confidence(),
        confidence_lower=st.one_of(st.none(), _st_confidence()),
        confidence_upper=st.one_of(st.none(), _st_confidence()),
        severity_score=st.one_of(st.none(), st.integers(min_value=1, max_value=5)),
        license_plate_text=st.one_of(st.none(), st.text(min_size=0, max_size=20)),
        plate_status=st.one_of(st.none(), st.sampled_from(_PLATE_STATUSES)),
        annotated_image_path=st.one_of(st.none(), st.text(min_size=0, max_size=200)),
        annotated_image_hash=st.one_of(
            st.none(),
            st.text(alphabet="0123456789abcdef", min_size=64, max_size=64),
        ),
        xai_justification=st.one_of(st.none(), st.text(min_size=0, max_size=500)),
        xai_overlay_url=st.one_of(st.none(), st.text(min_size=0, max_size=200)),
        raw_metadata=st.one_of(st.none(), st.just({}), st.just({"key": "value"})),
        operator_status=st.one_of(st.none(), st.sampled_from(_OPERATOR_STATUSES)),
        threshold_at_detection=st.one_of(
            st.none(),
            st.floats(min_value=0.5, max_value=0.99, allow_nan=False, allow_infinity=False),
        ),
        reviewed_by=st.one_of(st.none(), _st_uuid()),
        reviewed_at=st.one_of(st.none(), _st_aware_datetime()),
        is_gdpr_blurred=st.one_of(st.none(), st.booleans()),
        created_at=st.one_of(st.none(), _st_aware_datetime()),
    )


# ---------------------------------------------------------------------------
# Task 2.3 — Property 15: ViolationRecord JSON Round-Trip
# ---------------------------------------------------------------------------


@settings(max_examples=200, suppress_health_check=[HealthCheck.too_slow])
@given(record=_st_violation_record())
def test_property_15_violation_record_json_round_trip(
    record: ViolationRecordRead,
) -> None:
    """
    **Property 15: API ViolationRecord JSON Round-Trip**
    **Validates: Requirements 23.6**

    For any ViolationRecordRead instance:
        json_1 = record.model_dump_json()
        deserialized = ViolationRecordRead.model_validate_json(json_1)
        json_2 = deserialized.model_dump_json()
        assert json_1 == json_2

    This guarantees that the JSON representation is stable across a full
    serialise → deserialise → re-serialise cycle.
    """
    json_1 = record.model_dump_json()
    deserialized = ViolationRecordRead.model_validate_json(json_1)
    json_2 = deserialized.model_dump_json()

    assert json_1 == json_2, (
        f"Round-trip JSON mismatch.\n"
        f"  First serialisation:  {json_1}\n"
        f"  Second serialisation: {json_2}"
    )


def test_violation_record_round_trip_concrete() -> None:
    """Concrete round-trip test with a fully-populated record."""
    record = ViolationRecordRead(
        id=uuid.UUID("12345678-1234-5678-1234-567812345678"),
        frame_id=uuid.UUID("aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"),
        camera_id=uuid.UUID("ffffffff-0000-1111-2222-333333333333"),
        captured_at=datetime(2025, 6, 15, 10, 30, 0, 123000, tzinfo=timezone.utc),
        violation_type="HELMET_NON_COMPLIANCE",
        confidence_score=0.93,
        confidence_lower=0.88,
        confidence_upper=0.97,
        severity_score=4,
        license_plate_text="MH12AB1234",
        plate_status="VERIFIED",
        annotated_image_path="cam1_2025-06-15T10:30:00.123Z_HELMET_NON_COMPLIANCE.png",
        annotated_image_hash="a" * 64,
        xai_justification="Rider detected without helmet — confidence 0.93",
        xai_overlay_url="http://minio/xai/overlay.png",
        raw_metadata={"bbox": [100, 200, 300, 400]},
        operator_status="PENDING",
        threshold_at_detection=0.70,
        reviewed_by=None,
        reviewed_at=None,
        is_gdpr_blurred=False,
        created_at=datetime(2025, 6, 15, 10, 30, 1, 0, tzinfo=timezone.utc),
    )

    json_1 = record.model_dump_json()
    deserialized = ViolationRecordRead.model_validate_json(json_1)
    json_2 = deserialized.model_dump_json()

    assert json_1 == json_2

    # Verify key fields are present in the JSON
    parsed = json.loads(json_1)
    assert parsed["violation_type"] == "HELMET_NON_COMPLIANCE"
    assert parsed["plate_status"] == "VERIFIED"
    assert parsed["annotated_image_hash"] == "a" * 64


def test_violation_record_round_trip_minimal() -> None:
    """Round-trip with only required fields set."""
    record = ViolationRecordRead(
        id=uuid.uuid4(),
        frame_id=uuid.uuid4(),
        captured_at=datetime(2025, 1, 1, tzinfo=timezone.utc),
        violation_type="STOP_LINE_VIOLATION",
        confidence_score=0.75,
    )

    json_1 = record.model_dump_json()
    deserialized = ViolationRecordRead.model_validate_json(json_1)
    json_2 = deserialized.model_dump_json()

    assert json_1 == json_2
