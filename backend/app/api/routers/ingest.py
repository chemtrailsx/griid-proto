"""
Camera ingest management endpoints — start/stop RTSP readers.

Requirements: 14.1, 14.4
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.api.deps import require_admin
from app.models.user import User

router = APIRouter(prefix="/ingest", tags=["ingest"])


class StartCameraRequest(BaseModel):
    camera_id: str
    stream_url: str
    fps: float = 10.0


@router.post("/cameras/start")
async def start_camera(
    body: StartCameraRequest,
    _: User = Depends(require_admin),
):
    """Start an RTSP reader thread for a camera. Requirements: 14.1"""
    try:
        from app.ingest.rtsp_reader import camera_manager
        camera_manager.start_camera(body.camera_id, body.stream_url, body.fps)
        return {"status": "started", "camera_id": body.camera_id}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@router.post("/cameras/{camera_id}/stop")
async def stop_camera(
    camera_id: str,
    _: User = Depends(require_admin),
):
    """Stop an RTSP reader thread. Requirements: 14.4"""
    from app.ingest.rtsp_reader import camera_manager
    camera_manager.stop_camera(camera_id)
    return {"status": "stopped", "camera_id": camera_id}


@router.get("/cameras/status")
async def camera_status(_: User = Depends(require_admin)):
    """Return running status of all managed RTSP readers."""
    from app.ingest.rtsp_reader import camera_manager
    return camera_manager.status()
