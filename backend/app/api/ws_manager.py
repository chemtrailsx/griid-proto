"""
WebSocket connection manager for real-time event push.

Requirements: 13.3, 14.2, 15.1
"""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import WebSocket
import structlog

logger = structlog.get_logger(__name__)


class ConnectionManager:
    """Manages active WebSocket connections with broadcast support."""

    def __init__(self) -> None:
        self._connections: list[WebSocket] = []

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        self._connections.append(ws)
        logger.info("ws.connected", total=len(self._connections))

    def disconnect(self, ws: WebSocket) -> None:
        self._connections = [c for c in self._connections if c is not ws]
        logger.info("ws.disconnected", total=len(self._connections))

    async def broadcast(self, data: str) -> None:
        """Send *data* to all connected clients. Drops stale connections."""
        dead: list[WebSocket] = []
        for ws in list(self._connections):
            try:
                await ws.send_text(data)
            except Exception:  # noqa: BLE001
                dead.append(ws)
        for ws in dead:
            self.disconnect(ws)

    async def send_to(self, ws: WebSocket, data: str) -> None:
        try:
            await ws.send_text(data)
        except Exception:  # noqa: BLE001
            self.disconnect(ws)


# Module-level singletons
violation_manager = ConnectionManager()
stream_managers: dict[str, ConnectionManager] = {}


def get_stream_manager(camera_id: str) -> ConnectionManager:
    if camera_id not in stream_managers:
        stream_managers[camera_id] = ConnectionManager()
    return stream_managers[camera_id]
