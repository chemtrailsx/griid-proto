"""
Detector — vehicle and road-user detection via YOLOv9/YOLOv8.

Wraps the ``ultralytics`` YOLO inference API to:
  1. Load YOLOv9-c (default) or YOLOv8n (QUANTIZE_MODE=int8) weights.
  2. Detect all 8 road-user classes with NMS at IoU 0.45.
  3. Discard detections with confidence < 0.50.
  4. Enforce a 200 ms hard timeout per frame.
  5. Support multi-camera cross-FOV correlation via homography.

Returns either a :class:`DetectionResult` or a :class:`DetectorError`.

Requirements: 2.1 – 2.7
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Union
from uuid import UUID

import cv2
import numpy as np
import structlog

logger = structlog.get_logger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

ROAD_USER_CLASSES: dict[int, str] = {
    0: "car",
    1: "motorcycle",
    2: "truck",
    3: "bus",
    4: "auto_rickshaw",
    5: "bicycle",
    6: "pedestrian",
    7: "rider",
}

_CONFIDENCE_THRESHOLD = 0.50
_NMS_IOU_THRESHOLD = 0.45
_TIMEOUT_S = 0.200  # 200 ms


# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------


@dataclass
class BoundingBox:
    """A single detected object with its bounding box and metadata."""

    x1: float
    y1: float
    x2: float
    y2: float
    confidence: float
    class_id: int
    class_name: str
    track_id: int | None = None  # populated by multi-frame tracker

    @property
    def width(self) -> float:
        return self.x2 - self.x1

    @property
    def height(self) -> float:
        return self.y2 - self.y1

    @property
    def area(self) -> float:
        return self.width * self.height

    @property
    def centroid(self) -> tuple[float, float]:
        return ((self.x1 + self.x2) / 2, (self.y1 + self.y2) / 2)

    def iou(self, other: "BoundingBox") -> float:
        """Compute Intersection-over-Union with another box."""
        return compute_iou(
            (self.x1, self.y1, self.x2, self.y2),
            (other.x1, other.y1, other.x2, other.y2),
        )


@dataclass
class DetectionResult:
    """Successful detection output for a single frame."""

    frame_id: str
    detections: list[BoundingBox]
    inference_ms: float
    image_shape: tuple[int, int]  # (H, W)

    def by_class(self, class_name: str) -> list[BoundingBox]:
        return [d for d in self.detections if d.class_name == class_name]

    def motorcycles(self) -> list[BoundingBox]:
        return self.by_class("motorcycle")

    def riders(self) -> list[BoundingBox]:
        return self.by_class("rider")

    def cars(self) -> list[BoundingBox]:
        return self.by_class("car")


@dataclass
class DetectorError:
    """Returned when detection fails or times out."""

    frame_id: str
    code: str  # "TIMEOUT" | "MODEL_NOT_LOADED" | "INFERENCE_FAILED"
    reason: str


# ---------------------------------------------------------------------------
# Geometry helpers
# ---------------------------------------------------------------------------


def compute_iou(
    box_a: tuple[float, float, float, float],
    box_b: tuple[float, float, float, float],
) -> float:
    """Compute Intersection-over-Union for two (x1, y1, x2, y2) boxes."""
    ax1, ay1, ax2, ay2 = box_a
    bx1, by1, bx2, by2 = box_b

    inter_x1 = max(ax1, bx1)
    inter_y1 = max(ay1, by1)
    inter_x2 = min(ax2, bx2)
    inter_y2 = min(ay2, by2)

    inter_w = max(0.0, inter_x2 - inter_x1)
    inter_h = max(0.0, inter_y2 - inter_y1)
    inter_area = inter_w * inter_h

    area_a = max(0.0, ax2 - ax1) * max(0.0, ay2 - ay1)
    area_b = max(0.0, bx2 - bx1) * max(0.0, by2 - by1)

    union_area = area_a + area_b - inter_area
    if union_area <= 0.0:
        return 0.0
    return inter_area / union_area


def apply_nms(
    boxes: list[BoundingBox],
    iou_threshold: float = _NMS_IOU_THRESHOLD,
) -> list[BoundingBox]:
    """
    Apply Non-Maximum Suppression over a list of BoundingBox objects.

    Boxes are sorted by descending confidence. A box is suppressed if its
    IoU with any already-kept higher-confidence box exceeds *iou_threshold*.

    This is a pure-Python implementation used for testing; the YOLO model
    applies NMS internally during inference.

    Requirements: 2.3
    """
    if not boxes:
        return []

    sorted_boxes = sorted(boxes, key=lambda b: b.confidence, reverse=True)
    kept: list[BoundingBox] = []

    for candidate in sorted_boxes:
        suppressed = False
        for kept_box in kept:
            if compute_iou(
                (candidate.x1, candidate.y1, candidate.x2, candidate.y2),
                (kept_box.x1, kept_box.y1, kept_box.x2, kept_box.y2),
            ) > iou_threshold:
                suppressed = True
                break
        if not suppressed:
            kept.append(candidate)

    return kept


def filter_by_confidence(
    boxes: list[BoundingBox],
    threshold: float = _CONFIDENCE_THRESHOLD,
) -> list[BoundingBox]:
    """
    Discard detections with confidence strictly below *threshold*.

    Requirements: 2.4
    """
    return [b for b in boxes if b.confidence >= threshold]


# ---------------------------------------------------------------------------
# Multi-camera homography correlation
# ---------------------------------------------------------------------------


def correlate_across_cameras(
    detections_a: list[BoundingBox],
    detections_b: list[BoundingBox],
    homography: np.ndarray,
    iou_threshold: float = 0.30,
) -> list[tuple[BoundingBox, BoundingBox]]:
    """
    Match detections from camera A to camera B using a pre-computed homography
    matrix that maps pixel coordinates from A into B's frame.

    Returns a list of (box_from_A, box_from_B) pairs that likely correspond
    to the same physical object.

    Requirements: 2.7
    """
    if homography is None or homography.size == 0:
        return []

    pairs: list[tuple[BoundingBox, BoundingBox]] = []

    for box_a in detections_a:
        # Project centroid of box_a into camera B's coordinate system
        cx, cy = box_a.centroid
        pt = np.array([[[cx, cy]]], dtype=np.float32)
        projected = cv2.perspectiveTransform(pt, homography)[0][0]
        proj_x, proj_y = float(projected[0]), float(projected[1])

        # Build a synthetic box around the projected centroid with same size
        half_w = box_a.width / 2
        half_h = box_a.height / 2
        proj_box = BoundingBox(
            x1=proj_x - half_w,
            y1=proj_y - half_h,
            x2=proj_x + half_w,
            y2=proj_y + half_h,
            confidence=box_a.confidence,
            class_id=box_a.class_id,
            class_name=box_a.class_name,
        )

        best_match: BoundingBox | None = None
        best_iou = 0.0
        for box_b in detections_b:
            if box_b.class_id != box_a.class_id:
                continue
            iou = proj_box.iou(box_b)
            if iou > best_iou and iou >= iou_threshold:
                best_iou = iou
                best_match = box_b

        if best_match is not None:
            pairs.append((box_a, best_match))

    return pairs


# ---------------------------------------------------------------------------
# Detector
# ---------------------------------------------------------------------------


class Detector:
    """
    Road-user detector wrapping Ultralytics YOLO inference.

    The model is loaded lazily on first call to ``detect()`` so that
    instantiation in test environments (without GPU/weights) is cheap.

    Usage::

        detector = Detector()
        result = await detector.detect(frame_id, image_bgr)
        if isinstance(result, DetectorError):
            ...
        for box in result.detections:
            print(box.class_name, box.confidence)
    """

    def __init__(
        self,
        model_path: str | Path | None = None,
        confidence_threshold: float = _CONFIDENCE_THRESHOLD,
        nms_iou_threshold: float = _NMS_IOU_THRESHOLD,
        timeout_s: float = _TIMEOUT_S,
    ) -> None:
        self._model_path = model_path
        self._confidence_threshold = confidence_threshold
        self._nms_iou_threshold = nms_iou_threshold
        self._timeout_s = timeout_s
        self._model = None  # lazy-loaded

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def detect(
        self,
        frame_id: str,
        image: np.ndarray,
    ) -> DetectionResult | DetectorError:
        """
        Run YOLO inference on *image* with a hard timeout.

        Parameters
        ----------
        frame_id:
            Caller-supplied identifier used in result/error objects.
        image:
            BGR uint8 ndarray produced by the Preprocessor.

        Returns
        -------
        DetectionResult on success, DetectorError on timeout or failure.
        """
        log = logger.bind(frame_id=frame_id)

        if self._model is None:
            load_err = self._load_model()
            if load_err is not None:
                log.error("detector.model_not_loaded", reason=load_err)
                return DetectorError(
                    frame_id=frame_id,
                    code="MODEL_NOT_LOADED",
                    reason=load_err,
                )

        try:
            result = await asyncio.wait_for(
                self._run_inference(frame_id, image, log),
                timeout=self._timeout_s,
            )
        except asyncio.TimeoutError:
            log.warning(
                "detector.timeout",
                timeout_ms=int(self._timeout_s * 1000),
            )
            return DetectorError(
                frame_id=frame_id,
                code="TIMEOUT",
                reason=f"detection exceeded {int(self._timeout_s * 1000)}ms",
            )

        return result

    # ------------------------------------------------------------------
    # Model loading
    # ------------------------------------------------------------------

    def _load_model(self) -> str | None:
        """
        Attempt to load the YOLO model.  Returns an error string on
        failure, or None on success (sets self._model).
        """
        try:
            from ultralytics import YOLO  # type: ignore

            path = self._model_path
            if path is None:
                # Attempt to locate weights in the standard models/ directory
                from app.core.config import settings

                model_file = (
                    settings.yolo_edge_model
                    if getattr(settings, "quantize_mode", "fp32") == "int8"
                    else settings.yolo_detector_model
                )
                path = Path(settings.models_dir) / model_file

            if not Path(str(path)).exists():
                return f"model weights not found: {path}"

            self._model = YOLO(str(path))
            logger.info("detector.model_loaded", path=str(path))
            return None

        except ImportError:
            return "ultralytics package not installed"
        except Exception as exc:  # noqa: BLE001
            return f"model load failed: {exc}"

    # ------------------------------------------------------------------
    # Inference
    # ------------------------------------------------------------------

    async def _run_inference(
        self,
        frame_id: str,
        image: np.ndarray,
        log: structlog.BoundLogger,
    ) -> DetectionResult | DetectorError:
        """Execute YOLO inference and post-process results."""
        t0 = time.perf_counter()

        try:
            # Run synchronous YOLO inference in the default executor to
            # avoid blocking the event loop.
            loop = asyncio.get_event_loop()
            results = await loop.run_in_executor(
                None,
                lambda: self._model.predict(
                    source=image,
                    conf=self._confidence_threshold,
                    iou=self._nms_iou_threshold,
                    verbose=False,
                    agnostic_nms=False,
                ),
            )
        except Exception as exc:  # noqa: BLE001
            log.error("detector.inference_failed", exc=str(exc))
            return DetectorError(
                frame_id=frame_id,
                code="INFERENCE_FAILED",
                reason=str(exc),
            )

        inference_ms = (time.perf_counter() - t0) * 1000
        detections = self._parse_results(results)

        h, w = image.shape[:2]
        log.info(
            "detector.complete",
            n_detections=len(detections),
            inference_ms=round(inference_ms, 1),
        )
        return DetectionResult(
            frame_id=frame_id,
            detections=detections,
            inference_ms=inference_ms,
            image_shape=(h, w),
        )

    def _parse_results(self, yolo_results: list) -> list[BoundingBox]:
        """Convert raw Ultralytics Results into BoundingBox objects."""
        boxes: list[BoundingBox] = []

        for result in yolo_results:
            if result.boxes is None:
                continue
            for box in result.boxes:
                conf = float(box.conf[0])
                if conf < self._confidence_threshold:
                    continue  # belt-and-suspenders after model-level filtering

                xyxy = box.xyxy[0].tolist()
                cls_id = int(box.cls[0])
                cls_name = ROAD_USER_CLASSES.get(cls_id, f"class_{cls_id}")

                boxes.append(
                    BoundingBox(
                        x1=xyxy[0],
                        y1=xyxy[1],
                        x2=xyxy[2],
                        y2=xyxy[3],
                        confidence=conf,
                        class_id=cls_id,
                        class_name=cls_name,
                    )
                )

        return boxes
