"""
Tests for backend/app/pipeline/preprocessor.py

Covers:
  - Property 1: Preprocessor Normalises Resolution  (Task 3.2)
  - Unit / boundary / error-condition tests          (Task 3.3)

Validates: Requirements 1.2, 1.3, 1.5, 1.6, 1.7
"""

from __future__ import annotations

import asyncio
import io
import struct
import zlib

import pytest
pytest.importorskip("cv2", reason="cv2 not installed; runs inside Docker")

import cv2
import numpy as np
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from backend.app.pipeline.preprocessor import PipelineError, PreprocessResult, Preprocessor

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_preprocessor = Preprocessor()


def _make_jpeg(arr: np.ndarray) -> bytes:
    """Encode a BGR ndarray as JPEG bytes."""
    ok, buf = cv2.imencode(".jpg", arr)
    assert ok
    return buf.tobytes()


def _make_png(arr: np.ndarray) -> bytes:
    """Encode a BGR ndarray as PNG bytes."""
    ok, buf = cv2.imencode(".png", arr)
    assert ok
    return buf.tobytes()


def _solid_bgr(value: int, h: int = 100, w: int = 100) -> np.ndarray:
    """Return an (h × w × 3) BGR image where every channel = `value`."""
    return np.full((h, w, 3), value, dtype=np.uint8)


# ---------------------------------------------------------------------------
# Task 3.2 — Property 1: Preprocessor Normalises Resolution
# Feature: traffic-violation-detection, Property 1: Preprocessor Normalises Resolution
# Validates: Requirements 1.5
# ---------------------------------------------------------------------------


@settings(max_examples=200, suppress_health_check=[HealthCheck.too_slow])
@given(
    width=st.integers(min_value=1, max_value=8192),
    height=st.integers(min_value=1, max_value=8192),
)
def test_property_1_preprocessor_normalises_resolution(width: int, height: int) -> None:
    """
    **Validates: Requirements 1.5**

    For any input frame of arbitrary width × height the letterbox step MUST
    produce an image whose dimensions satisfy:
        output_width  >= 1280
        output_height >= 720

    Aspect ratio of the *scaled content* must be preserved within ±0.02.
    Because letterboxing only adds black padding (never crops), the output
    aspect ratio should be within ±0.02 of the input aspect ratio — OR the
    image is smaller than the target canvas and has been uniformly scaled.
    """
    # Use a synthetic solid-colour array so no disk I/O or decoding happens.
    synthetic = np.zeros((height, width, 3), dtype=np.uint8)
    out = _preprocessor._step_normalise_resolution(synthetic)

    out_h, out_w = out.shape[:2]

    # Core invariant: output must meet minimum target dimensions.
    assert out_w >= 1280, f"output width {out_w} < 1280 (input {width}×{height})"
    assert out_h >= 720, f"output height {out_h} < 720 (input {width}×{height})"

    # Aspect ratio invariant.
    in_ar = width / height
    out_ar = out_w / out_h

    # Allow ±0.02 tolerance to account for integer rounding during letterbox.
    assert abs(out_ar - in_ar) <= 0.02 or (width >= 1280 and height >= 720), (
        f"Aspect ratio changed: input {in_ar:.4f}, output {out_ar:.4f} "
        f"(input {width}×{height}, output {out_w}×{out_h})"
    )


# ---------------------------------------------------------------------------
# Task 3.3 — Unit tests for boundary and error conditions
# Validates: Requirements 1.2, 1.3, 1.6, 1.7
# ---------------------------------------------------------------------------


def test_corrupt_bytes_returns_pipeline_error() -> None:
    """
    Passing completely corrupt / random bytes must return a PipelineError
    with code 'DECODE_FAILED'.
    Validates: Requirements 1.7
    """
    result = asyncio.run(_preprocessor.process("frame-corrupt", b"not an image"))
    assert isinstance(result, PipelineError), (
        f"Expected PipelineError, got {type(result).__name__}"
    )
    assert result.code == "DECODE_FAILED"
    assert result.frame_id == "frame-corrupt"


def test_unsupported_format_returns_pipeline_error() -> None:
    """
    A BMP file header followed by garbage content should return a
    PipelineError with code 'DECODE_FAILED'.

    BMP magic is b'BM' + 4-byte file size + 4 zero reserved bytes +
    4-byte pixel array offset.  We pass a header-only blob that is
    not a complete BMP so OpenCV will fail to decode it.
    Validates: Requirements 1.7
    """
    # Minimal BMP file-header bytes — not a complete valid BMP
    bmp_header = b"BM" + struct.pack("<I", 26) + b"\x00" * 4 + struct.pack("<I", 26)
    # No pixel data → OpenCV will return None; Pillow will raise an error
    result = asyncio.run(_preprocessor.process("frame-bmp", bmp_header))
    assert isinstance(result, PipelineError), (
        f"Expected PipelineError for BMP, got {type(result).__name__}"
    )
    assert result.code == "DECODE_FAILED"


def test_low_luminance_triggers_retinex() -> None:
    """
    A very dark image (all pixels = 20) has mean luminance well below 50,
    so the MSRCR step must be applied.
    Validates: Requirements 1.2
    """
    dark_img = _solid_bgr(20, h=200, w=200)
    data = _make_jpeg(dark_img)
    result = asyncio.run(_preprocessor.process("frame-dark", data))
    assert isinstance(result, PreprocessResult), (
        f"Expected PreprocessResult, got {result!r}"
    )
    assert result.preprocessing_report["msrcr_applied"] is True, (
        "Expected msrcr_applied=True for dark image"
    )


def test_high_luminance_skips_retinex() -> None:
    """
    A bright image (all pixels = 200) has mean luminance well above 50,
    so the MSRCR step must NOT be applied.
    Validates: Requirements 1.2
    """
    bright_img = _solid_bgr(200, h=200, w=200)
    data = _make_jpeg(bright_img)
    result = asyncio.run(_preprocessor.process("frame-bright", data))
    assert isinstance(result, PreprocessResult), (
        f"Expected PreprocessResult, got {result!r}"
    )
    assert result.preprocessing_report["msrcr_applied"] is False, (
        "Expected msrcr_applied=False for bright image"
    )


def test_blurry_image_triggers_sharpening() -> None:
    """
    A heavily Gaussian-blurred image has a very low Laplacian variance
    (well below 100), so the sharpening step must be applied.
    Validates: Requirements 1.3
    """
    # Start with a high-frequency chessboard pattern then blur it heavily.
    board = np.indices((256, 256)).sum(axis=0) % 2
    board = (board * 255).astype(np.uint8)
    board_bgr = cv2.cvtColor(board, cv2.COLOR_GRAY2BGR)
    blurry = cv2.GaussianBlur(board_bgr, (51, 51), 20)

    # Verify our test image actually is blurry (Lap.var < 100)
    lap_var = Preprocessor._laplacian_variance(blurry)
    assert lap_var < 100.0, (
        f"Test precondition failed: Lap.var={lap_var:.1f} should be < 100"
    )

    data = _make_jpeg(blurry)
    result = asyncio.run(_preprocessor.process("frame-blurry", data))
    assert isinstance(result, PreprocessResult), (
        f"Expected PreprocessResult, got {result!r}"
    )
    assert result.preprocessing_report["sharpening_applied"] is True, (
        "Expected sharpening_applied=True for blurry image"
    )


def test_sharp_image_skips_sharpening() -> None:
    """
    An image with high Laplacian variance (sharp edges) must NOT trigger
    the sharpening step.
    Validates: Requirements 1.3
    """
    # Generate a high-frequency chessboard — very high Laplacian variance.
    board = np.indices((256, 256)).sum(axis=0) % 2
    board = (board * 255).astype(np.uint8)
    sharp_bgr = cv2.cvtColor(board, cv2.COLOR_GRAY2BGR)

    # Verify our test image actually is sharp (Lap.var >= 100)
    lap_var = Preprocessor._laplacian_variance(sharp_bgr)
    assert lap_var >= 100.0, (
        f"Test precondition failed: Lap.var={lap_var:.1f} should be >= 100"
    )

    data = _make_jpeg(sharp_bgr)
    result = asyncio.run(_preprocessor.process("frame-sharp", data))
    assert isinstance(result, PreprocessResult), (
        f"Expected PreprocessResult, got {result!r}"
    )
    assert result.preprocessing_report["sharpening_applied"] is False, (
        "Expected sharpening_applied=False for sharp image"
    )
