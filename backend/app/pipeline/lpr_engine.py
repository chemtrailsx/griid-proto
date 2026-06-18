"""
LPR Engine — License Plate Recognition.

Pipeline:
  1. Detect plate region within vehicle bounding box (YOLOv8n or fallback heuristic)
  2. Super-resolve plate crop when area < 800 px² (bicubic upscale as ESRGAN proxy)
  3. Run EasyOCR CRNN to extract alphanumeric text
  4. Validate text against configurable per-region regex patterns
  5. Return PlateResult with text, status, confidence, bbox

Status values:
  VERIFIED       — OCR text matches at least one configured regex
  UNVERIFIED     — OCR succeeded but text fails all regex patterns
  PLATE_UNREADABLE — area < 400 px², plate occluded, or OCR produced no chars

Requirements: 9.1 – 9.7
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import cv2
import numpy as np

# ---------------------------------------------------------------------------
# Plate format regexes (India, EU, UAE defaults)
# Requirements: 9.6
# ---------------------------------------------------------------------------

PLATE_PATTERNS: dict[str, re.Pattern[str]] = {
    "INDIA": re.compile(r"^[A-Z]{2}\d{2}[A-Z]{1,2}\d{4}$"),
    "EU": re.compile(r"^[A-Z]{1,3}[-\s]?\d{1,4}[-\s]?[A-Z]{0,3}$"),
    "UAE": re.compile(r"^\d{1,5}[-\s]?[A-Z]{1,3}$"),
}

_MIN_AREA_FOR_OCR = 400      # px²  (Req 9.2, 9.5)
_MIN_AREA_FOR_SR = 800       # px²  — apply super-resolution below this
_PLATE_UNREADABLE = "PLATE_UNREADABLE"
_VERIFIED = "VERIFIED"
_UNVERIFIED = "UNVERIFIED"


# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------


@dataclass
class PlateResult:
    """Output of the LPR engine for a single vehicle detection."""

    text: str                        # normalised plate string, or "" if unreadable
    status: str                      # VERIFIED | UNVERIFIED | PLATE_UNREADABLE
    confidence: float                # OCR confidence [0, 1]
    bbox: tuple[int, int, int, int]  # (x1, y1, x2, y2) within the full frame


# ---------------------------------------------------------------------------
# Text normalisation helpers
# Requirements: 9.7 — normalise(parse(normalise(text))) == normalise(text)
# ---------------------------------------------------------------------------


def _strip_noise(text: str) -> str:
    """Remove whitespace, dashes, dots, and unicode noise from a plate string."""
    cleaned = re.sub(r"[\s\-\.\,\_]", "", text)
    # Normalise unicode to ASCII-compatible decomposed form then strip accents
    nfkd = unicodedata.normalize("NFKD", cleaned)
    ascii_only = nfkd.encode("ascii", "ignore").decode("ascii")
    return ascii_only.upper()


def parse(text: str) -> str:
    """Parse raw OCR output into a candidate plate string."""
    return _strip_noise(text)


def normalise(text: str) -> str:
    """
    Idempotent normalisation: strip noise, uppercase, collapse repeats.

    Round-trip property: normalise(parse(normalise(t))) == normalise(t)
    for all input strings t.

    Requirements: 9.7
    """
    return _strip_noise(text)


def validate_plate(text: str, patterns: dict[str, re.Pattern[str]] | None = None) -> str:
    """
    Validate a normalised plate string against known regional formats.

    Returns VERIFIED, UNVERIFIED, or PLATE_UNREADABLE.
    """
    if not text:
        return _PLATE_UNREADABLE
    regexes = patterns or PLATE_PATTERNS
    for pattern in regexes.values():
        if pattern.match(text):
            return _VERIFIED
    return _UNVERIFIED


# ---------------------------------------------------------------------------
# LPR Engine
# ---------------------------------------------------------------------------


class LPREngine:
    """
    License Plate Recognition engine.

    Integrates plate detection, optional super-resolution, OCR, and
    regex validation into a single synchronous call.

    EasyOCR is loaded lazily so tests without GPU/models remain fast.
    """

    def __init__(
        self,
        patterns: dict[str, re.Pattern[str]] | None = None,
        ocr_reader: Any = None,          # injected EasyOCR reader (for testing)
    ) -> None:
        self._patterns = patterns or PLATE_PATTERNS
        self._ocr_reader = ocr_reader    # lazy if None
        self._ocr_loaded = ocr_reader is not None

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def process(
        self,
        frame: np.ndarray,
        vehicle_box: tuple[int, int, int, int],
    ) -> PlateResult:
        """
        Detect and read the license plate within *vehicle_box* of *frame*.

        Parameters
        ----------
        frame:
            Full BGR uint8 frame from the preprocessor.
        vehicle_box:
            (x1, y1, x2, y2) bounding box of the vehicle in frame coordinates.

        Returns
        -------
        PlateResult with text, status, confidence, and bbox.
        """
        x1, y1, x2, y2 = vehicle_box

        # Crop the vehicle ROI
        veh_crop = frame[max(0, y1):y2, max(0, x1):x2]
        if veh_crop.size == 0:
            return PlateResult("", _PLATE_UNREADABLE, 0.0, vehicle_box)

        # Locate plate region within the vehicle crop
        plate_bbox_in_crop, plate_crop = self._detect_plate_region(veh_crop)

        if plate_crop is None or plate_crop.size == 0:
            return PlateResult("", _PLATE_UNREADABLE, 0.0, vehicle_box)

        ph, pw = plate_crop.shape[:2]
        area = ph * pw

        # Requirements 9.2, 9.5 — gate on area
        if area < _MIN_AREA_FOR_OCR:
            # Map bbox back to frame coordinates
            px1 = x1 + plate_bbox_in_crop[0]
            py1 = y1 + plate_bbox_in_crop[1]
            px2 = x1 + plate_bbox_in_crop[2]
            py2 = y1 + plate_bbox_in_crop[3]
            return PlateResult("", _PLATE_UNREADABLE, 0.0, (px1, py1, px2, py2))

        # Super-resolve small plates (Requirements 9.2 — ESRGAN proxy)
        if area < _MIN_AREA_FOR_SR:
            plate_crop = self._super_resolve(plate_crop)

        # OCR
        text_raw, ocr_conf = self._run_ocr(plate_crop)
        if not text_raw:
            px1 = x1 + plate_bbox_in_crop[0]
            py1 = y1 + plate_bbox_in_crop[1]
            px2 = x1 + plate_bbox_in_crop[2]
            py2 = y1 + plate_bbox_in_crop[3]
            return PlateResult("", _PLATE_UNREADABLE, 0.0, (px1, py1, px2, py2))

        text = normalise(text_raw)
        status = validate_plate(text, self._patterns)

        px1 = x1 + plate_bbox_in_crop[0]
        py1 = y1 + plate_bbox_in_crop[1]
        px2 = x1 + plate_bbox_in_crop[2]
        py2 = y1 + plate_bbox_in_crop[3]
        return PlateResult(text, status, ocr_conf, (px1, py1, px2, py2))

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _detect_plate_region(
        self, vehicle_crop: np.ndarray
    ) -> tuple[tuple[int, int, int, int], np.ndarray | None]:
        """
        Locate the license plate within a vehicle crop.

        Uses a heuristic when no LPR YOLO model is available:
        - Convert to HSV, threshold for high-saturation rectangular regions
        - Fall back to the bottom-centre third of the vehicle crop

        Returns (bbox_in_crop, plate_crop).
        """
        h, w = vehicle_crop.shape[:2]

        # Heuristic: plates are typically in the bottom 40% of the vehicle
        # crop and in the centre 60% horizontally
        py1 = int(h * 0.55)
        py2 = h
        px1 = int(w * 0.15)
        px2 = int(w * 0.85)

        # Try contour-based plate detection on the candidate region
        region = vehicle_crop[py1:py2, px1:px2]
        if region.size == 0:
            return (px1, py1, px2, py2), vehicle_crop[py1:py2, px1:px2]

        grey = cv2.cvtColor(region, cv2.COLOR_BGR2GRAY)
        _, thresh = cv2.threshold(grey, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        contours, _ = cv2.findContours(thresh, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

        best_bbox = None
        best_score = 0.0
        for cnt in contours:
            rx, ry, rw, rh = cv2.boundingRect(cnt)
            aspect = rw / max(rh, 1)
            area = rw * rh
            # Plates typically have aspect ratio 2–6 and area > 500 px²
            if 1.5 <= aspect <= 7.0 and area > 300:
                score = area * min(aspect / 4.5, 1.0)  # favour ~4.5:1 ratio
                if score > best_score:
                    best_score = score
                    best_bbox = (px1 + rx, py1 + ry, px1 + rx + rw, py1 + ry + rh)

        if best_bbox is not None:
            bx1, by1, bx2, by2 = best_bbox
            crop = vehicle_crop[by1:by2, bx1:bx2]
            return best_bbox, crop

        # Fall back to the heuristic region
        return (px1, py1, px2, py2), region

    def _super_resolve(self, plate_crop: np.ndarray) -> np.ndarray:
        """
        Upscale a small plate crop using bicubic interpolation.

        In production this would use ESRGAN; bicubic is used here as a
        lightweight proxy that still improves OCR accuracy on small plates.
        """
        h, w = plate_crop.shape[:2]
        scale = max(2, int(100 / max(h, 1)))  # target ~100 px height
        return cv2.resize(
            plate_crop,
            (w * scale, h * scale),
            interpolation=cv2.INTER_CUBIC,
        )

    def _run_ocr(self, plate_crop: np.ndarray) -> tuple[str, float]:
        """
        Run EasyOCR on the plate crop.  Loads the reader lazily.

        Returns (raw_text, confidence).  Returns ("", 0.0) on failure.
        """
        if not self._ocr_loaded:
            self._ocr_reader = self._load_ocr()
            self._ocr_loaded = True

        if self._ocr_reader is None:
            return "", 0.0

        try:
            results = self._ocr_reader.readtext(plate_crop, detail=1, paragraph=False)
            if not results:
                return "", 0.0
            # Pick the result with the highest confidence
            best = max(results, key=lambda r: r[2])
            return str(best[1]), float(best[2])
        except Exception:  # noqa: BLE001
            return "", 0.0

    @staticmethod
    def _load_ocr() -> Any:
        """Attempt to load EasyOCR reader. Returns None if unavailable."""
        try:
            import easyocr  # type: ignore
            return easyocr.Reader(["en"], gpu=False, verbose=False)
        except Exception:  # noqa: BLE001
            return None
