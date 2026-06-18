"""
Pipeline error and result types.

All pipeline stages return either a PipelineResult (success) or a PipelineError
(failure).  Neither type raises — callers pattern-match on the type.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

import numpy as np


@dataclass(frozen=True, slots=True)
class PipelineError:
    """Structured error returned by any pipeline stage instead of raising.

    Attributes
    ----------
    frame_id:
        UUID of the frame being processed when the error occurred.
    code:
        Short machine-readable error code, e.g. ``"DECODE_FAILED"``,
        ``"TIMEOUT"``, ``"UNSUPPORTED_FORMAT"``.
    reason:
        Human-readable explanation; safe to surface in logs / API responses.
    """

    frame_id: UUID
    code: str
    reason: str

    def __str__(self) -> str:  # pragma: no cover
        return f"PipelineError(frame_id={self.frame_id}, code={self.code!r}, reason={self.reason!r})"


@dataclass
class PreprocessingMetadata:
    """Metadata produced by the Preprocessor alongside the processed array.

    All boolean fields default to ``False`` so callers can check which
    enhancement steps were actually applied.
    """

    original_width: int = 0
    original_height: int = 0
    output_width: int = 0
    output_height: int = 0

    # Which enhancement steps fired
    letterboxed: bool = False
    denoised: bool = False
    clahe_applied: bool = False
    gamma_corrected: bool = False
    lle_applied: bool = False          # low-light enhancement
    sharpening_applied: bool = False   # motion-blur sharpening
    rain_removal_applied: bool = False

    # Numeric diagnostics
    mean_luminance_before: float = 0.0
    mean_luminance_after: float = 0.0
    laplacian_variance: float = 0.0
    gamma_value: float = 1.0

    # Extra key/value pairs for future stages
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass
class PipelineResult:
    """Successful output of a pipeline stage.

    Attributes
    ----------
    frame_id:
        UUID of the frame that was processed.
    image:
        Processed image as a ``numpy.ndarray`` in BGR uint8 format (OpenCV
        convention).  Shape is ``(H, W, 3)``.
    metadata:
        :class:`PreprocessingMetadata` describing what the Preprocessor did.
    """

    frame_id: UUID
    image: np.ndarray
    metadata: PreprocessingMetadata
