"""
RTSP / HTTP camera ingest loop.

One background thread per camera.  Each thread:
  - Opens the stream with OpenCV VideoCapture
  - Reads frames at the configured FPS rate
  - Dispatches process_frame_task to the Celery GPU queue
  - Detects disconnects and auto-reconnects within 5 seconds
  - Logs disconnection events with timestamp

Requirements: 14.1, 14.4
"""

from __future__ import annotations

import threading
import time
import uuid
from datetime import datetime, timezone

import cv2
import structlog

logger = structlog.get_logger(__name__)

# Maximum number of consecutive read failures before reconnect
_MAX_READ_FAILURES = 5
_RECONNECT_DELAY_S = 5.0
_FRAME_SKIP = 3  # process every Nth frame to stay near 10 fps on busy streams


class RTSPReader:
    """
    Manages a single camera stream in a background daemon thread.

    Usage::

        reader = RTSPReader(camera_id="cam-01", stream_url="rtsp://...")
        reader.start()
        # later:
        reader.stop()
    """

    def __init__(
        self,
        camera_id: str,
        stream_url: str,
        target_fps: float = 10.0,
    ) -> None:
        self.camera_id = camera_id
        self.stream_url = stream_url
        self.target_fps = target_fps
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._frame_count = 0

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def start(self) -> None:
        """Spawn the reader thread."""
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._run, name=f"rtsp-{self.camera_id}", daemon=True
        )
        self._thread.start()
        logger.info("rtsp.started", camera_id=self.camera_id, url=self.stream_url)

    def stop(self) -> None:
        """Signal the reader thread to stop."""
        self._stop_event.set()
        if self._thread:
            self._thread.join(timeout=10)
        logger.info("rtsp.stopped", camera_id=self.camera_id)

    @property
    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    # ------------------------------------------------------------------
    # Internal loop
    # ------------------------------------------------------------------

    def _run(self) -> None:
        """Main reader loop — runs in a background thread."""
        interval = 1.0 / self.target_fps

        while not self._stop_event.is_set():
            cap = self._open_stream()
            if cap is None:
                logger.warning(
                    "rtsp.connect_failed",
                    camera_id=self.camera_id,
                    retry_in=_RECONNECT_DELAY_S,
                )
                self._stop_event.wait(_RECONNECT_DELAY_S)
                continue

            logger.info("rtsp.connected", camera_id=self.camera_id)
            consecutive_failures = 0

            while not self._stop_event.is_set():
                t0 = time.monotonic()
                ret, frame = cap.read()

                if not ret:
                    consecutive_failures += 1
                    if consecutive_failures >= _MAX_READ_FAILURES:
                        disconnected_at = datetime.now(timezone.utc).isoformat()
                        logger.warning(
                            "rtsp.disconnected",
                            camera_id=self.camera_id,
                            timestamp=disconnected_at,
                        )
                        break
                    time.sleep(0.1)
                    continue

                consecutive_failures = 0
                self._frame_count += 1

                # Frame-skip to stay near target_fps without overloading GPU
                if self._frame_count % _FRAME_SKIP == 0:
                    self._dispatch_frame(frame)

                # Throttle to target FPS
                elapsed = time.monotonic() - t0
                sleep_for = interval - elapsed
                if sleep_for > 0:
                    time.sleep(sleep_for)

            cap.release()

            if not self._stop_event.is_set():
                logger.info(
                    "rtsp.reconnecting",
                    camera_id=self.camera_id,
                    delay_s=_RECONNECT_DELAY_S,
                )
                self._stop_event.wait(_RECONNECT_DELAY_S)

    def _open_stream(self) -> cv2.VideoCapture | None:
        """Open the RTSP/HTTP stream. Returns None on failure."""
        try:
            cap = cv2.VideoCapture(self.stream_url)
            if not cap.isOpened():
                return None
            # Reduce internal buffer to minimise latency
            cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
            return cap
        except Exception as exc:  # noqa: BLE001
            logger.warning("rtsp.open_failed", camera_id=self.camera_id, exc=str(exc))
            return None

    def _dispatch_frame(self, frame: "cv2.typing.MatLike") -> None:
        """Encode frame as JPEG and dispatch a Celery pipeline task."""
        try:
            ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 85])
            if not ok:
                return
            image_bytes = buf.tobytes()
            task_id = str(uuid.uuid4())

            from app.workers.tasks import process_frame_task
            process_frame_task.apply_async(
                args=[task_id, image_bytes, self.camera_id],
                task_id=task_id,
                queue="gpu",
            )
        except Exception as exc:  # noqa: BLE001
            logger.error("rtsp.dispatch_failed", camera_id=self.camera_id, exc=str(exc))


# ---------------------------------------------------------------------------
# Multi-camera manager
# ---------------------------------------------------------------------------


class CameraManager:
    """Manages a pool of RTSPReader threads — one per active camera."""

    def __init__(self) -> None:
        self._readers: dict[str, RTSPReader] = {}
        self._lock = threading.Lock()

    def start_camera(self, camera_id: str, stream_url: str, fps: float = 10.0) -> None:
        with self._lock:
            if camera_id in self._readers and self._readers[camera_id].is_running:
                logger.debug("rtsp.already_running", camera_id=camera_id)
                return
            reader = RTSPReader(camera_id, stream_url, fps)
            reader.start()
            self._readers[camera_id] = reader

    def stop_camera(self, camera_id: str) -> None:
        with self._lock:
            reader = self._readers.pop(camera_id, None)
        if reader:
            reader.stop()

    def stop_all(self) -> None:
        with self._lock:
            readers = list(self._readers.values())
            self._readers.clear()
        for reader in readers:
            reader.stop()

    def status(self) -> dict[str, bool]:
        return {cid: r.is_running for cid, r in self._readers.items()}


# Module-level singleton
camera_manager = CameraManager()
