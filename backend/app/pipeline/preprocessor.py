"""
Preprocessor — image quality enhancement pipeline.

Executes the following steps in order for every submitted frame:
  1. Format validation + decode  (JPEG, PNG, TIFF, HEIC)
  2. Resolution normalisation    (letterbox to ≥ 1280×720)
  3. Denoising                   (Non-Local Means)
  4. Contrast normalisation      (CLAHE on LAB L-channel)
  5. Adaptive gamma correction   (mean-luminance-based LUT)
  6. Low-light enhancement       (MSRCR, only when mean lum < 50)
  7. Motion-blur / sharpening    (unsharp mask when Lap.var < 100)
  8. Rain-streak removal         (frequency-domain oriented filter)
  9. 150 ms hard timeout         (asyncio.wait_for)

Returns either a :class:`PreprocessResult` or a :class:`PipelineError`.
"""

from __future__ import annotations

import asyncio
import io
import math
from dataclasses import dataclass, field
from typing import Union

import cv2
import numpy as np
import structlog

logger = structlog.get_logger(__name__)

# ──────────────────────────────────────────────────────────────────────────────
# Public data classes
# ──────────────────────────────────────────────────────────────────────────────

@dataclass
class PipelineError:
    """Returned when preprocessing cannot complete successfully."""

    frame_id: str
    code: str       # "DECODE_FAILED" | "TIMEOUT"
    reason: str


@dataclass
class PreprocessResult:
    """Returned on success."""

    frame_id: str
    image: np.ndarray                   # HWC BGR uint8
    original_shape: tuple[int, int]     # (H, W) before normalisation
    preprocessing_report: dict          # which steps were applied and why


# ──────────────────────────────────────────────────────────────────────────────
# Constants
# ──────────────────────────────────────────────────────────────────────────────

_TARGET_W = 1280
_TARGET_H = 720
_TIMEOUT_S = 0.150                   # 150 ms
_LOW_LIGHT_THRESHOLD = 50            # mean L-channel pixel value
_LAP_VAR_THRESHOLD = 100.0           # proxy for PSF width > 1.5 px
_UNSHARP_KERNEL = 5
_UNSHARP_STRENGTH = 1.5
_RAIN_BLEND_ALPHA = 0.30             # 30 % filtered, 70 % original
_RETINEX_SIGMAS = (15, 80, 250)


# ──────────────────────────────────────────────────────────────────────────────
# Preprocessor
# ──────────────────────────────────────────────────────────────────────────────

class Preprocessor:
    """
    Stateless image-enhancement pipeline.

    Usage::

        preprocessor = Preprocessor()
        result = await preprocessor.process(frame_id, raw_bytes)
        if isinstance(result, PipelineError):
            ...
    """

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def process(
        self, frame_id: str, data: bytes
    ) -> Union[PreprocessResult, PipelineError]:
        """
        Run the full enhancement pipeline with a 150 ms hard timeout.

        Parameters
        ----------
        frame_id:
            Caller-supplied identifier used in error / report objects.
        data:
            Raw image bytes (JPEG, PNG, TIFF, or HEIC).

        Returns
        -------
        PreprocessResult on success, PipelineError on decode failure or
        timeout.
        """
        log = logger.bind(frame_id=frame_id)
        log.info("preprocessor.start", data_len=len(data))

        try:
            result = await asyncio.wait_for(
                self._pipeline(frame_id, data, log),
                timeout=_TIMEOUT_S,
            )
        except asyncio.TimeoutError:
            log.warning("preprocessor.timeout", timeout_s=_TIMEOUT_S)
            return PipelineError(
                frame_id=frame_id,
                code="TIMEOUT",
                reason=f"preprocessing exceeded {int(_TIMEOUT_S * 1000)}ms",
            )

        return result

    # ------------------------------------------------------------------
    # Internal pipeline coroutine
    # ------------------------------------------------------------------

    async def _pipeline(
        self, frame_id: str, data: bytes, log: structlog.BoundLogger
    ) -> Union[PreprocessResult, PipelineError]:
        """Execute all pipeline steps sequentially."""

        # Step 1 — decode -------------------------------------------------
        decode_result = self._step_decode(data)
        if decode_result is None:
            log.error("preprocessor.decode_failed")
            return PipelineError(
                frame_id=frame_id,
                code="DECODE_FAILED",
                reason="could not decode image bytes as JPEG/PNG/TIFF/HEIC",
            )
        img, original_shape = decode_result
        log.debug("preprocessor.decoded", original_shape=original_shape)

        report: dict = {"original_shape": original_shape}

        # Step 2 — resolution normalisation ------------------------------
        img = self._step_normalise_resolution(img)
        report["resolution_normalised"] = True
        log.debug("preprocessor.resolution_normalised", shape=img.shape[:2])

        # Step 3 — denoising ---------------------------------------------
        img = self._step_denoise(img)
        report["denoised"] = True
        log.debug("preprocessor.denoised")

        # Step 4 — CLAHE contrast normalisation --------------------------
        img = self._step_clahe(img)
        report["clahe_applied"] = True
        log.debug("preprocessor.clahe_applied")

        # Step 5 — adaptive gamma correction -----------------------------
        img, gamma_val = self._step_gamma(img)
        report["gamma_applied"] = True
        report["gamma_value"] = gamma_val
        log.debug("preprocessor.gamma_applied", gamma=gamma_val)

        # Step 6 — low-light enhancement (MSRCR) -------------------------
        mean_lum = self._mean_luminance(img)
        msrcr_applied = mean_lum < _LOW_LIGHT_THRESHOLD
        if msrcr_applied:
            img = self._step_msrcr(img)
        report["msrcr_applied"] = msrcr_applied
        report["mean_luminance"] = float(mean_lum)
        log.debug("preprocessor.msrcr", applied=msrcr_applied, mean_lum=mean_lum)

        # Step 7 — motion blur / sharpening ------------------------------
        lap_var = self._laplacian_variance(img)
        sharpening_applied = lap_var < _LAP_VAR_THRESHOLD
        if sharpening_applied:
            img = self._step_sharpen(img)
        report["sharpening_applied"] = sharpening_applied
        report["laplacian_variance"] = float(lap_var)
        log.debug(
            "preprocessor.sharpen",
            applied=sharpening_applied,
            laplacian_var=lap_var,
        )

        # Step 8 — rain-streak removal -----------------------------------
        img = self._step_derain(img)
        report["derain_applied"] = True
        log.debug("preprocessor.derain_applied")

        log.info("preprocessor.complete", report=report)
        return PreprocessResult(
            frame_id=frame_id,
            image=img,
            original_shape=original_shape,
            preprocessing_report=report,
        )

    # ------------------------------------------------------------------
    # Step implementations
    # ------------------------------------------------------------------

    def _step_decode(self, data: bytes) -> tuple[np.ndarray, tuple[int, int]] | None:
        """
        Decode raw bytes to a BGR uint8 ndarray.

        Supports JPEG, PNG, TIFF natively via OpenCV/Pillow.
        HEIC is handled via pillow-heif.

        Returns ``(image, (H, W))`` on success, ``None`` on failure.
        """
        # Try pillow-heif first for HEIC/HEIF (magic bytes ftyp at offset 4)
        is_heic = (
            len(data) > 12
            and data[4:8] in (b"ftyp", b"HEIC", b"heic")
        ) or data[:4] == b"\x00\x00\x00\x18"

        if is_heic:
            try:
                import pillow_heif  # type: ignore

                pillow_heif.register_heif_opener()
                from PIL import Image as PILImage  # noqa: PLC0415

                pil_img = PILImage.open(io.BytesIO(data)).convert("RGB")
                arr = np.array(pil_img, dtype=np.uint8)
                bgr = cv2.cvtColor(arr, cv2.COLOR_RGB2BGR)
                return bgr, (bgr.shape[0], bgr.shape[1])
            except Exception as exc:  # noqa: BLE001
                logger.warning("preprocessor.heic_decode_failed", exc=str(exc))
                return None

        # Try OpenCV for JPEG / PNG / TIFF
        try:
            arr = np.frombuffer(data, dtype=np.uint8)
            img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
            if img is not None and img.size > 0:
                return img, (img.shape[0], img.shape[1])
        except Exception as exc:  # noqa: BLE001
            logger.warning("preprocessor.cv2_decode_failed", exc=str(exc))

        # Fallback: Pillow (handles edge cases OpenCV misses)
        try:
            from PIL import Image as PILImage  # noqa: PLC0415, F401
            from PIL import UnidentifiedImageError  # noqa: PLC0415

            pil_img = PILImage.open(io.BytesIO(data))
            # Reject formats we do not support (e.g. BMP, WebP, GIF …)
            if pil_img.format not in ("JPEG", "PNG", "TIFF", "MPO"):
                logger.warning(
                    "preprocessor.unsupported_format", fmt=pil_img.format
                )
                return None
            pil_img = pil_img.convert("RGB")
            arr = np.array(pil_img, dtype=np.uint8)
            bgr = cv2.cvtColor(arr, cv2.COLOR_RGB2BGR)
            return bgr, (bgr.shape[0], bgr.shape[1])
        except Exception as exc:  # noqa: BLE001
            logger.warning("preprocessor.pil_decode_failed", exc=str(exc))
            return None

    def _step_normalise_resolution(self, img: np.ndarray) -> np.ndarray:
        """
        Letterbox the image so that both dimensions meet or exceed the
        minimum target resolution (1280 × 720) while preserving the
        original aspect ratio.  Padding is filled with black (0).

        If the input already satisfies both constraints, it is returned
        unchanged (no upscaling that would reduce quality).
        """
        h, w = img.shape[:2]

        # Already meets minimum requirements — keep native resolution.
        if w >= _TARGET_W and h >= _TARGET_H:
            return img

        # Compute scale so that both target dimensions are reached.
        scale = max(_TARGET_W / w, _TARGET_H / h)
        new_w = math.ceil(w * scale)
        new_h = math.ceil(h * scale)

        resized = cv2.resize(img, (new_w, new_h), interpolation=cv2.INTER_LANCZOS4)

        # Pad to exactly the target canvas if needed (shouldn't be needed
        # after ceiling, but kept for safety).
        canvas_w = max(new_w, _TARGET_W)
        canvas_h = max(new_h, _TARGET_H)
        if resized.shape[1] == canvas_w and resized.shape[0] == canvas_h:
            return resized

        canvas = np.zeros((canvas_h, canvas_w, 3), dtype=np.uint8)
        pad_top = (canvas_h - new_h) // 2
        pad_left = (canvas_w - new_w) // 2
        canvas[pad_top : pad_top + new_h, pad_left : pad_left + new_w] = resized
        return canvas

    def _step_denoise(self, img: np.ndarray) -> np.ndarray:
        """Apply Non-Local Means denoising (coloured variant)."""
        return cv2.fastNlMeansDenoisingColored(
            img,
            None,
            h=10,
            hColor=10,
            templateWindowSize=7,
            searchWindowSize=21,
        )

    def _step_clahe(self, img: np.ndarray) -> np.ndarray:
        """Contrast-Limited Adaptive Histogram Equalisation on the L channel."""
        lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB)
        l_ch, a_ch, b_ch = cv2.split(lab)
        clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
        l_eq = clahe.apply(l_ch)
        lab_eq = cv2.merge([l_eq, a_ch, b_ch])
        return cv2.cvtColor(lab_eq, cv2.COLOR_LAB2BGR)

    def _step_gamma(self, img: np.ndarray) -> tuple[np.ndarray, float]:
        """
        Adaptive gamma correction based on mean L-channel luminance.

        Gamma is derived so that a pixel at mean luminance maps to 128:
            gamma = log(128/255) / log(mean/255)
        A LUT is built for speed.
        """
        lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB)
        l_ch = cv2.split(lab)[0]
        mean_l = float(np.mean(l_ch))

        # Guard against degenerate inputs
        mean_norm = max(mean_l, 1.0) / 255.0
        gamma = math.log(128.0 / 255.0) / math.log(mean_norm)
        gamma = float(np.clip(gamma, 0.1, 10.0))

        inv_gamma = 1.0 / gamma
        lut = np.array(
            [((i / 255.0) ** inv_gamma) * 255 for i in range(256)],
            dtype=np.uint8,
        )
        return cv2.LUT(img, lut), gamma

    def _step_msrcr(self, img: np.ndarray) -> np.ndarray:
        """
        Simplified multi-scale Retinex with colour restoration (MSRCR).

        Three scales (σ = 15, 80, 250) are blended with equal weights.
        Operates in log-space on each BGR channel independently.
        """
        img_f = img.astype(np.float32) + 1.0   # avoid log(0)
        log_img = np.log(img_f)
        retinex = np.zeros_like(log_img)

        for sigma in _RETINEX_SIGMAS:
            # Kernel size must be odd and > 6σ to capture the full Gaussian
            k = int(6 * sigma + 1)
            if k % 2 == 0:
                k += 1
            blurred = cv2.GaussianBlur(img_f, (k, k), sigma)
            log_blurred = np.log(blurred + 1.0)
            retinex += log_img - log_blurred

        retinex /= len(_RETINEX_SIGMAS)

        # Normalise each channel to [0, 255]
        out = np.zeros_like(img)
        for c in range(3):
            ch = retinex[:, :, c]
            ch_min, ch_max = ch.min(), ch.max()
            if ch_max > ch_min:
                ch = (ch - ch_min) / (ch_max - ch_min) * 255.0
            else:
                ch = np.zeros_like(ch)
            out[:, :, c] = np.clip(ch, 0, 255).astype(np.uint8)

        return out

    def _step_sharpen(self, img: np.ndarray) -> np.ndarray:
        """
        Unsharp masking to compensate for motion / camera blur.

        Uses a 5×5 Gaussian blur with strength 1.5.
        """
        k = _UNSHARP_KERNEL
        blurred = cv2.GaussianBlur(img, (k, k), 0)
        sharpened = cv2.addWeighted(
            img, 1.0 + _UNSHARP_STRENGTH,
            blurred, -_UNSHARP_STRENGTH,
            0,
        )
        return sharpened

    def _step_derain(self, img: np.ndarray) -> np.ndarray:
        """
        Frequency-domain oriented filter to suppress horizontal rain streaks.

        Algorithm:
          1. Convert to greyscale and compute magnitude FFT spectrum.
          2. Build a directional mask that suppresses horizontal / near-
             horizontal frequency components (streak direction).
          3. Apply the mask in the frequency domain.
          4. IFFT back to spatial domain.
          5. Blend 30 % filtered grey with the original colour image.
        """
        grey = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)
        h, w = grey.shape

        # FFT
        f = np.fft.fft2(grey)
        f_shift = np.fft.fftshift(f)

        # Build directional mask — suppress near-horizontal streaks.
        # Horizontal streaks appear as vertical lines through the centre
        # of the frequency domain (u ≈ 0).
        cy, cx = h // 2, w // 2
        Y, X = np.ogrid[:h, :w]
        dy = np.abs(Y - cy).astype(np.float32)
        dx = np.abs(X - cx).astype(np.float32) + 1e-6

        # angle of each frequency bin from the vertical axis (0 = vertical)
        angle = np.arctan2(dy, dx)          # 0 … π/2
        # suppress bins where the angle is small (near-horizontal orientation)
        suppress_angle = np.deg2rad(15)     # ±15° from horizontal
        horizontal_mask = angle < suppress_angle

        # Smooth mask to avoid ringing
        mask = np.ones((h, w), dtype=np.float32)
        mask[horizontal_mask] = 0.0
        mask = cv2.GaussianBlur(mask, (5, 5), 1.0)

        # Apply mask and inverse FFT
        f_filtered = f_shift * mask
        f_ishift = np.fft.ifftshift(f_filtered)
        img_back = np.fft.ifft2(f_ishift)
        filtered_grey = np.real(img_back)
        filtered_grey = np.clip(filtered_grey, 0, 255).astype(np.uint8)

        # Blend: 30 % filtered grey blended into original colour image.
        filtered_bgr = cv2.cvtColor(filtered_grey, cv2.COLOR_GRAY2BGR)
        blended = cv2.addWeighted(
            filtered_bgr, _RAIN_BLEND_ALPHA,
            img, 1.0 - _RAIN_BLEND_ALPHA,
            0,
        )
        return blended

    # ------------------------------------------------------------------
    # Utility helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _mean_luminance(img: np.ndarray) -> float:
        """Return mean pixel value of the L channel in LAB space (0–255)."""
        lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB)
        l_ch = cv2.split(lab)[0]
        return float(np.mean(l_ch))

    @staticmethod
    def _laplacian_variance(img: np.ndarray) -> float:
        """Return variance of the Laplacian (blur proxy — lower = blurrier)."""
        grey = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        lap = cv2.Laplacian(grey, cv2.CV_64F)
        return float(lap.var())
