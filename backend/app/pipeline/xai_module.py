"""
XAI Module — Explainable AI justifications and saliency overlays.

For each ViolationCandidate this module:
  1. Generates a natural-language justification string.
  2. Computes a Grad-CAM++ saliency overlay (when an EfficientNet model is
     loaded); falls back to a bounding-box highlight overlay otherwise.
  3. Computes 90% bootstrap confidence intervals around the raw score.

Requirements: 11.1 – 11.3
"""

from __future__ import annotations

import io
import math
import random
from dataclasses import dataclass
from typing import Any

import cv2
import numpy as np

from app.pipeline.classifier import ViolationCandidate, ViolationType

# ---------------------------------------------------------------------------
# Justification templates (Requirements 11.1)
# ---------------------------------------------------------------------------

_JUSTIFICATION_TEMPLATES: dict[str, str] = {
    ViolationType.HELMET_NON_COMPLIANCE: (
        "Rider detected without helmet — head region shows no helmet structure "
        "with confidence {confidence:.2f}."
    ),
    ViolationType.SEATBELT_NON_COMPLIANCE: (
        "Vehicle occupant detected without seatbelt — torso region shows no "
        "belt diagonal with confidence {confidence:.2f}."
    ),
    ViolationType.TRIPLE_RIDING: (
        "Motorcycle detected with {rider_count} riders — exceeds the legal "
        "limit of 2 with confidence {confidence:.2f}."
    ),
    ViolationType.RED_LIGHT_VIOLATION: (
        "Vehicle front edge at y={front_edge_y:.0f}px crossed stop-line at "
        "y={stop_line_y:.0f}px during RED signal with confidence {confidence:.2f}."
    ),
    ViolationType.STOP_LINE_VIOLATION: (
        "Vehicle front edge at y={front_edge_y:.0f}px crossed stop-line at "
        "y={stop_line_y:.0f}px (signal unknown) with confidence {confidence:.2f}."
    ),
    ViolationType.WRONG_SIDE_DRIVING: (
        "Vehicle motion vector deviates {deviation_angle_deg:.1f}° from legal "
        "traffic direction, confirmed over {confirming_frames} consecutive frames "
        "with confidence {confidence:.2f}."
    ),
    ViolationType.ILLEGAL_PARKING: (
        "Vehicle stationary for {stationary_frame_count} frames (displacement "
        "<5px) inside a no-parking zone with confidence {confidence:.2f}."
    ),
}


@dataclass
class XAIResult:
    """Outputs from the XAI module attached to a ViolationCandidate."""

    justification: str
    confidence_lower: float
    confidence_upper: float
    overlay_png: bytes | None  # PNG bytes; None if overlay generation failed


# ---------------------------------------------------------------------------
# Bootstrap confidence interval (Requirements 11.3)
# ---------------------------------------------------------------------------


def bootstrap_confidence_interval(
    score: float,
    n_bootstrap: int = 200,
    alpha: float = 0.10,
    seed: int = 42,
) -> tuple[float, float]:
    """
    Estimate a (1-alpha) = 90% confidence interval around *score* using
    parametric bootstrap sampling from a Beta distribution centred on *score*.

    The Beta parameters are chosen so the distribution has mean = score and
    a modest variance reflecting model uncertainty.

    Returns (lower, upper) clamped to [0, 1].
    """
    rng = random.Random(seed)

    # Beta parameters: mean = score, concentration κ = 20
    kappa = 20.0
    a = max(score * kappa, 0.01)
    b = max((1.0 - score) * kappa, 0.01)

    samples = [rng.betavariate(a, b) for _ in range(n_bootstrap)]
    samples.sort()

    lo_idx = int(math.floor(alpha / 2 * n_bootstrap))
    hi_idx = int(math.ceil((1 - alpha / 2) * n_bootstrap)) - 1
    lo_idx = max(0, min(lo_idx, n_bootstrap - 1))
    hi_idx = max(0, min(hi_idx, n_bootstrap - 1))

    lower = max(0.0, min(1.0, samples[lo_idx]))
    upper = max(0.0, min(1.0, samples[hi_idx]))

    # Guarantee lower ≤ score ≤ upper
    lower = min(lower, score)
    upper = max(upper, score)

    return lower, upper


# ---------------------------------------------------------------------------
# Justification text generator (Requirements 11.1)
# ---------------------------------------------------------------------------


def build_justification(candidate: ViolationCandidate) -> str:
    """
    Build a human-readable justification sentence for *candidate*.

    Uses the violation-type template filled with metadata from the candidate.
    """
    vtype = candidate.violation_type
    template = _JUSTIFICATION_TEMPLATES.get(
        vtype,
        "Violation {violation_type} detected with confidence {confidence:.2f}.",
    )
    ctx: dict[str, Any] = {
        "confidence": candidate.confidence_score,
        "violation_type": vtype,
        **candidate.metadata,
    }
    try:
        return template.format(**ctx)
    except KeyError:
        # Fall back gracefully if metadata keys are missing
        return (
            f"{vtype} detected with confidence {candidate.confidence_score:.2f}."
        )


# ---------------------------------------------------------------------------
# Saliency overlay (Requirements 11.2)
# ---------------------------------------------------------------------------


def build_overlay(
    frame: np.ndarray,
    candidate: ViolationCandidate,
    model: Any = None,
    target_layer: Any = None,
) -> bytes | None:
    """
    Generate a saliency overlay for *candidate* on *frame*.

    When a PyTorch model + target layer are provided, uses pytorch-grad-cam
    to compute a Grad-CAM++ heatmap over the detection ROI.

    Falls back to a colour-coded bounding-box highlight overlay when no
    model is available (suitable for demos without GPU).

    Returns PNG bytes, or None on failure.
    """
    if model is not None and target_layer is not None:
        return _gradcam_overlay(frame, candidate, model, target_layer)
    return _bbox_highlight_overlay(frame, candidate)


def _gradcam_overlay(
    frame: np.ndarray,
    candidate: ViolationCandidate,
    model: Any,
    target_layer: Any,
) -> bytes | None:
    """Grad-CAM++ overlay using pytorch-grad-cam."""
    try:
        import torch
        from pytorch_grad_cam import GradCAMPlusPlus  # type: ignore
        from pytorch_grad_cam.utils.image import show_cam_on_image  # type: ignore

        box = candidate.detection_box
        x1, y1, x2, y2 = int(box.x1), int(box.y1), int(box.x2), int(box.y2)
        roi = frame[y1:y2, x1:x2]
        if roi.size == 0:
            return _bbox_highlight_overlay(frame, candidate)

        # Resize ROI to model input size (224×224)
        roi_resized = cv2.resize(roi, (224, 224))
        roi_rgb = cv2.cvtColor(roi_resized, cv2.COLOR_BGR2RGB)
        roi_norm = roi_rgb.astype(np.float32) / 255.0

        tensor = torch.from_numpy(roi_norm.transpose(2, 0, 1)).unsqueeze(0)

        cam = GradCAMPlusPlus(model=model, target_layers=[target_layer])
        grayscale_cam = cam(input_tensor=tensor)[0]

        visualization = show_cam_on_image(roi_norm, grayscale_cam, use_rgb=True)
        vis_bgr = cv2.cvtColor(visualization, cv2.COLOR_RGB2BGR)

        # Paste the overlay back into the frame copy
        overlay_frame = frame.copy()
        vis_resized = cv2.resize(vis_bgr, (x2 - x1, y2 - y1))
        overlay_frame[y1:y2, x1:x2] = vis_resized

        return _encode_png(overlay_frame)
    except Exception:  # noqa: BLE001
        return _bbox_highlight_overlay(frame, candidate)


def _bbox_highlight_overlay(
    frame: np.ndarray,
    candidate: ViolationCandidate,
) -> bytes | None:
    """Fallback: draw a coloured bounding box + violation label."""
    try:
        overlay = frame.copy()
        box = candidate.detection_box
        x1, y1, x2, y2 = int(box.x1), int(box.y1), int(box.x2), int(box.y2)

        # Colour by severity: 1-2 green, 3 amber, 4-5 red
        sev = candidate.severity_score
        colour = (0, 200, 0) if sev <= 2 else (0, 165, 255) if sev == 3 else (0, 0, 220)

        cv2.rectangle(overlay, (x1, y1), (x2, y2), colour, 3)

        label = f"{candidate.violation_type}  {candidate.confidence_score:.2f}"
        (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.6, 2)
        cv2.rectangle(overlay, (x1, y1 - th - 8), (x1 + tw + 4, y1), colour, -1)
        cv2.putText(
            overlay, label,
            (x1 + 2, y1 - 4),
            cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2,
        )

        return _encode_png(overlay)
    except Exception:  # noqa: BLE001
        return None


def _encode_png(img: np.ndarray) -> bytes | None:
    ok, buf = cv2.imencode(".png", img)
    return buf.tobytes() if ok else None


# ---------------------------------------------------------------------------
# Main XAIModule class
# ---------------------------------------------------------------------------


class XAIModule:
    """
    Orchestrates justification text, confidence intervals, and saliency
    overlay generation for violation candidates.
    """

    def __init__(
        self,
        model: Any = None,
        target_layer: Any = None,
        n_bootstrap: int = 200,
        ci_alpha: float = 0.10,
    ) -> None:
        self._model = model
        self._target_layer = target_layer
        self._n_bootstrap = n_bootstrap
        self._ci_alpha = ci_alpha

    def process(
        self,
        frame: np.ndarray,
        candidate: ViolationCandidate,
    ) -> XAIResult:
        """
        Generate full XAI output for *candidate*.

        Requirements: 11.1, 11.2, 11.3
        """
        justification = build_justification(candidate)
        lower, upper = bootstrap_confidence_interval(
            candidate.confidence_score,
            n_bootstrap=self._n_bootstrap,
            alpha=self._ci_alpha,
        )
        overlay_png = build_overlay(
            frame, candidate, self._model, self._target_layer
        )
        return XAIResult(
            justification=justification,
            confidence_lower=lower,
            confidence_upper=upper,
            overlay_png=overlay_png,
        )
