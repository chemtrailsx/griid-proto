"""
Evidence Generator — annotation, storage, and multi-violation grouping.

For each finalized ViolationCandidate this module:
  1. Draws annotated bounding boxes, labels, timestamps, camera ID onto the frame.
  2. Applies GDPR facial blur when gdpr_mode is active.
  3. Encodes the annotated frame as PNG.
  4. Computes SHA-256 hash for tamper evidence.
  5. Uploads PNG to MinIO.
  6. Builds and returns a ViolationRecordCreate schema for DB persistence.
  7. Groups multiple violations from the same frame when they share a plate.

Requirements: 10.1 – 10.6, 12.1, 12.2, 21.4, 22.4
"""

from __future__ import annotations

import hashlib
import io
import uuid
from datetime import datetime, timezone
from typing import Any

import cv2
import numpy as np

from app.pipeline.classifier import ViolationCandidate
from app.pipeline.xai_module import XAIModule, XAIResult
from app.schemas.violation import ViolationRecordCreate

# ---------------------------------------------------------------------------
# Annotation colours and font
# ---------------------------------------------------------------------------

_SEVERITY_COLOURS = {
    1: (0, 200, 0),      # green
    2: (0, 200, 0),
    3: (0, 165, 255),    # amber
    4: (0, 0, 220),      # red
    5: (0, 0, 180),      # deep red
}
_FONT = cv2.FONT_HERSHEY_SIMPLEX
_FONT_SCALE = 0.55
_THICKNESS = 2


# ---------------------------------------------------------------------------
# Annotator
# ---------------------------------------------------------------------------


def annotate_frame(
    frame: np.ndarray,
    candidates: list[ViolationCandidate],
    timestamp: datetime,
    camera_id: str,
    plate_text: str | None = None,
    plate_bbox: tuple[int, int, int, int] | None = None,
) -> np.ndarray:
    """
    Draw violation overlays onto a copy of *frame*.

    Requirements: 10.1
    """
    out = frame.copy()
    h, w = out.shape[:2]

    # Header bar — timestamp + camera ID
    header = f"{camera_id}  |  {timestamp.strftime('%Y-%m-%dT%H:%M:%SZ')}"
    cv2.rectangle(out, (0, 0), (w, 28), (20, 20, 20), -1)
    cv2.putText(out, header, (6, 20), _FONT, 0.50, (230, 230, 230), 1)

    for cand in candidates:
        box = cand.detection_box
        x1, y1, x2, y2 = int(box.x1), int(box.y1), int(box.x2), int(box.y2)
        colour = _SEVERITY_COLOURS.get(cand.severity_score, (0, 165, 255))

        cv2.rectangle(out, (x1, y1), (x2, y2), colour, _THICKNESS)

        label = f"{cand.violation_type}  {cand.confidence_score:.2f}"
        (tw, th), _ = cv2.getTextSize(label, _FONT, _FONT_SCALE, _THICKNESS)
        lx, ly = x1, max(y1 - 6, th + 6)
        cv2.rectangle(out, (lx, ly - th - 4), (lx + tw + 4, ly + 2), colour, -1)
        cv2.putText(out, label, (lx + 2, ly), _FONT, _FONT_SCALE, (255, 255, 255), _THICKNESS)

    # Highlight plate region
    if plate_bbox is not None:
        px1, py1, px2, py2 = plate_bbox
        cv2.rectangle(out, (px1, py1), (px2, py2), (255, 255, 0), 2)
        if plate_text:
            cv2.putText(out, plate_text, (px1, py1 - 4), _FONT, 0.5, (255, 255, 0), 1)

    return out


def apply_gdpr_blur(frame: np.ndarray) -> np.ndarray:
    """
    Blur all detected faces in *frame* while preserving plate regions.

    Uses OpenCV Haar cascade as a lightweight proxy for MediaPipe when
    the MediaPipe dependency is unavailable.

    Requirements: 22.4
    """
    out = frame.copy()
    try:
        import mediapipe as mp  # type: ignore
        mp_face = mp.solutions.face_detection
        with mp_face.FaceDetection(model_selection=0, min_detection_confidence=0.5) as fd:
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            results = fd.process(rgb)
            if results.detections:
                h, w = frame.shape[:2]
                for det in results.detections:
                    bb = det.location_data.relative_bounding_box
                    fx1 = max(0, int(bb.xmin * w))
                    fy1 = max(0, int(bb.ymin * h))
                    fx2 = min(w, fx1 + int(bb.width * w))
                    fy2 = min(h, fy1 + int(bb.height * h))
                    roi = out[fy1:fy2, fx1:fx2]
                    if roi.size > 0:
                        out[fy1:fy2, fx1:fx2] = cv2.GaussianBlur(roi, (51, 51), 20)
    except Exception:  # noqa: BLE001
        # Fallback: OpenCV Haar cascade
        try:
            cascade = cv2.CascadeClassifier(
                cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
            )
            grey = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            faces = cascade.detectMultiScale(grey, 1.1, 4)
            for (fx, fy, fw, fh) in faces:
                roi = out[fy:fy + fh, fx:fx + fw]
                if roi.size > 0:
                    out[fy:fy + fh, fx:fx + fw] = cv2.GaussianBlur(roi, (51, 51), 20)
        except Exception:  # noqa: BLE001
            pass
    return out


def encode_png(frame: np.ndarray) -> bytes:
    """Encode a BGR ndarray as lossless PNG bytes. Requirements: 10.2"""
    ok, buf = cv2.imencode(".png", frame)
    if not ok:
        raise RuntimeError("cv2.imencode PNG failed")
    return buf.tobytes()


def sha256_hex(data: bytes) -> str:
    """Compute lowercase hex SHA-256. Requirements: 10.6"""
    return hashlib.sha256(data).hexdigest()


def build_image_key(
    camera_id: str,
    timestamp: datetime,
    violation_type: str,
) -> str:
    """
    Build the MinIO object key / filename.

    Format: {camera_id}_{timestamp_iso8601}_{violation_type}.png
    Requirements: 10.2
    """
    ts = timestamp.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"
    safe_cam = camera_id.replace("/", "_").replace(":", "_")
    return f"{safe_cam}_{ts}_{violation_type}.png"


# ---------------------------------------------------------------------------
# Evidence Generator
# ---------------------------------------------------------------------------


class EvidenceGenerator:
    """
    Orchestrates annotation, storage, and ViolationRecord creation.

    In production, `storage_client` is a MinIOClient; in tests a mock can
    be injected so no external service is needed.
    """

    def __init__(
        self,
        storage_client: Any = None,
        xai_module: XAIModule | None = None,
        bucket: str = "annotated-images",
        xai_bucket: str = "xai-overlays",
        gdpr_mode: bool = False,
        webhook_urls: list[str] | None = None,
    ) -> None:
        self._storage = storage_client
        self._xai = xai_module or XAIModule()
        self._bucket = bucket
        self._xai_bucket = xai_bucket
        self._gdpr_mode = gdpr_mode
        self._webhook_urls = webhook_urls or []

    def process_frame(
        self,
        frame: np.ndarray,
        frame_id: str,
        camera_id: str,
        captured_at: datetime,
        candidates: list[ViolationCandidate],
        plate_text: str | None = None,
        plate_bbox: tuple[int, int, int, int] | None = None,
        threshold_cache: Any = None,
    ) -> list[ViolationRecordCreate]:
        """
        Produce one ViolationRecordCreate per candidate.

        All records from the same frame share the same frame_id.
        Requirements: 10.1–10.6, 12.1, 12.2, 21.4
        """
        if not candidates:
            return []

        fid = uuid.UUID(frame_id) if isinstance(frame_id, str) else frame_id
        cam_uuid: uuid.UUID | None = None
        try:
            cam_uuid = uuid.UUID(camera_id)
        except (ValueError, AttributeError):
            pass

        # Annotate frame once with all violations
        annotated = annotate_frame(
            frame, candidates, captured_at, camera_id, plate_text, plate_bbox
        )

        if self._gdpr_mode:
            annotated = apply_gdpr_blur(annotated)

        png_bytes = encode_png(annotated)
        img_hash = sha256_hex(png_bytes)

        records: list[ViolationRecordCreate] = []

        for cand in candidates:
            # XAI per-candidate
            xai: XAIResult = self._xai.process(frame, cand)

            # Store annotated image
            img_key = build_image_key(camera_id, captured_at, cand.violation_type)
            if self._storage is not None:
                try:
                    self._storage.upload_image(self._bucket, img_key, png_bytes)
                except Exception:  # noqa: BLE001
                    pass

            # Store XAI overlay
            xai_url: str | None = None
            if xai.overlay_png and self._storage is not None:
                xai_key = build_image_key(camera_id, captured_at, f"XAI_{cand.violation_type}")
                try:
                    self._storage.upload_image(self._xai_bucket, xai_key, xai.overlay_png)
                    xai_url = f"{self._xai_bucket}/{xai_key}"
                except Exception:  # noqa: BLE001
                    pass

            # Resolve current threshold for immutability (Req 21.4)
            threshold_at_detection: float | None = cand.threshold_used
            if threshold_cache is not None:
                try:
                    threshold_at_detection = threshold_cache.get(cand.violation_type)
                except Exception:  # noqa: BLE001
                    pass

            record = ViolationRecordCreate(
                frame_id=fid,
                camera_id=cam_uuid,
                captured_at=captured_at,
                violation_type=cand.violation_type,
                confidence_score=cand.confidence_score,
                severity_score=cand.severity_score,
                license_plate_text=plate_text or None,
                plate_status=None,
                annotated_image_path=f"{self._bucket}/{img_key}",
                annotated_image_hash=img_hash,
                raw_metadata=cand.metadata,
                xai_justification=xai.justification,
                xai_overlay_url=xai_url,
                confidence_lower=xai.confidence_lower,
                confidence_upper=xai.confidence_upper,
                threshold_at_detection=threshold_at_detection,
                is_gdpr_blurred=self._gdpr_mode,
            )
            records.append(record)

            # Severity-5 webhook (Req 16.3)
            if cand.severity_score == 5 and self._webhook_urls:
                self._dispatch_webhook(record)

        return records

    def _dispatch_webhook(self, record: ViolationRecordCreate) -> None:
        """POST record JSON to configured severity-5 webhook endpoints."""
        try:
            import httpx  # type: ignore
            payload = record.model_dump_json()
            for url in self._webhook_urls:
                for attempt in range(3):
                    try:
                        resp = httpx.post(
                            url,
                            content=payload,
                            headers={"Content-Type": "application/json"},
                            timeout=5.0,
                        )
                        if resp.status_code < 500:
                            break
                    except Exception:  # noqa: BLE001
                        if attempt == 2:
                            pass
        except Exception:  # noqa: BLE001
            pass
