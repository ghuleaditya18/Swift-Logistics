from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime, timezone
import logging
from typing import Any
from uuid import UUID

from fastapi import WebSocket
from fastapi.encoders import jsonable_encoder

from app.models.enums import UserRole


logger = logging.getLogger("swift_logistics.realtime")


STAFF_ROLES = frozenset({UserRole.ADMIN, UserRole.DISPATCHER})


@dataclass(frozen=True, slots=True)
class StaffConnection:
    user_id: UUID
    role: UserRole
    connected_at: datetime


class RealtimeConnectionManager:
    """Lightweight single-process WebSocket manager for staff and public tracking."""

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._staff_connections: dict[WebSocket, StaffConnection] = {}
        self._public_connections: dict[str, set[WebSocket]] = {}

    async def register_staff(
        self,
        websocket: WebSocket,
        *,
        user_id: UUID,
        role: UserRole,
    ) -> None:
        if role not in STAFF_ROLES:
            raise ValueError("Only Admin and Dispatcher roles may join staff channel.")
        async with self._lock:
            self._staff_connections[websocket] = StaffConnection(
                user_id=user_id,
                role=role,
                connected_at=datetime.now(timezone.utc),
            )

    async def unregister_staff(self, websocket: WebSocket) -> None:
        async with self._lock:
            self._staff_connections.pop(websocket, None)

    async def register_public(
        self,
        tracking_code: str,
        websocket: WebSocket,
    ) -> None:
        async with self._lock:
            sockets = self._public_connections.setdefault(tracking_code, set())
            sockets.add(websocket)

    async def unregister_public(
        self,
        tracking_code: str,
        websocket: WebSocket,
    ) -> None:
        async with self._lock:
            sockets = self._public_connections.get(tracking_code)
            if not sockets:
                return
            sockets.discard(websocket)
            if not sockets:
                self._public_connections.pop(tracking_code, None)

    @property
    def staff_count(self) -> int:
        return len(self._staff_connections)

    def public_count(self, tracking_code: str | None = None) -> int:
        if tracking_code is not None:
            return len(self._public_connections.get(tracking_code, ()))
        return sum(len(sockets) for sockets in self._public_connections.values())

    async def broadcast_staff(
        self,
        event_type: str,
        data: dict[str, Any],
    ) -> int:
        """Broadcast an event envelope strictly to authorized staff clients."""
        async with self._lock:
            targets = [
                ws
                for ws, conn in self._staff_connections.items()
                if conn.role in STAFF_ROLES
            ]

        if not targets:
            return 0

        payload = jsonable_encoder({"type": event_type, "data": data})
        dead_sockets: list[WebSocket] = []
        sent_count = 0

        for ws in targets:
            try:
                await ws.send_json(payload)
                sent_count += 1
            except Exception:
                dead_sockets.append(ws)

        if dead_sockets:
            async with self._lock:
                for ws in dead_sockets:
                    self._staff_connections.pop(ws, None)

        return sent_count

    async def broadcast_public(
        self,
        tracking_code: str,
        event_type: str,
        data: dict[str, Any],
        *,
        close_after: bool = False,
        close_code: int = 1000,
        close_reason: str = "",
    ) -> int:
        """Send an event strictly to clients subscribed to one tracking code."""
        async with self._lock:
            targets = list(self._public_connections.get(tracking_code, ()))

        if not targets:
            return 0

        payload = jsonable_encoder({"type": event_type, "data": data})
        dead_sockets: list[WebSocket] = []
        sent_count = 0

        for ws in targets:
            try:
                await ws.send_json(payload)
                sent_count += 1
                if close_after:
                    try:
                        await ws.close(code=close_code, reason=close_reason)
                    except Exception:
                        pass
                    dead_sockets.append(ws)
            except Exception:
                dead_sockets.append(ws)

        if dead_sockets:
            async with self._lock:
                sockets = self._public_connections.get(tracking_code)
                if sockets:
                    for ws in dead_sockets:
                        sockets.discard(ws)
                    if not sockets:
                        self._public_connections.pop(tracking_code, None)

        return sent_count

    async def reset(self) -> None:
        """Clear all registered connections (for automated tests)."""
        async with self._lock:
            self._staff_connections.clear()
            self._public_connections.clear()


realtime_manager = RealtimeConnectionManager()
