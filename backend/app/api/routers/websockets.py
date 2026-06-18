"""
WebSocket endpoints — violation event stream and live camera feed.

Requirements: 13.3, 14.2, 15.1
"""

from __future__ import annotations

import asyncio
import time

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.api.ws_manager import get_stream_manager, violation_manager

router = APIRouter(tags=["websockets"])


@router.websocket("/ws/violations")
async def ws_violations(ws: WebSocket):
    """
    Push new ViolationRecord JSON events to connected subscribers.
    Clients receive events within 2 s of persistence (Req 13.3).
    """
    await violation_manager.connect(ws)
    try:
        while True:
            # Keep connection alive; actual events pushed via violation_manager.broadcast()
            await asyncio.sleep(30)
            try:
                await ws.send_text('{"type":"ping"}')
            except Exception:
                break
    except WebSocketDisconnect:
        pass
    finally:
        violation_manager.disconnect(ws)


@router.websocket("/ws/stream/{camera_id}")
async def ws_camera_stream(ws: WebSocket, camera_id: str):
    """
    Stream annotated JPEG frames for a specific camera.
    Emits latency warning when end-to-end latency > 3 s (Req 14.2).
    """
    mgr = get_stream_manager(camera_id)
    await mgr.connect(ws)
    try:
        while True:
            await asyncio.sleep(30)
            try:
                await ws.send_text(f'{{"type":"ping","camera_id":"{camera_id}"}}')
            except Exception:
                break
    except WebSocketDisconnect:
        pass
    finally:
        mgr.disconnect(ws)
