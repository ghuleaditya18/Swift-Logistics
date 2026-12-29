from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import json
import logging
from uuid import UUID

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from fastapi.encoders import jsonable_encoder
import jwt
from sqlalchemy import select

from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.core.security import decode_access_token
from app.models.enums import UserRole
from app.models.user import User
from app.services import tracking_service
from app.services.realtime_manager import realtime_manager


logger = logging.getLogger("swift_logistics.ws")

router = APIRouter(tags=["WebSockets"])

STAFF_WS_ROLES = frozenset({UserRole.ADMIN, UserRole.DISPATCHER})

MAX_WS_AUTH_TIMEOUT_SECONDS = 5.0
MAX_AUTH_MESSAGE_BYTES = 4096

# Custom WebSocket close codes (4000-4999 are application-defined).
WS_CLOSE_UNAUTHORIZED = 4401
WS_CLOSE_FORBIDDEN = 4403
WS_CLOSE_NOT_FOUND = 4404
WS_CLOSE_EXPIRED = 4410


def _has_query_token(websocket: WebSocket) -> bool:
    """Detect forbidden JWT query-string parameters without reading values."""
    return any(key.lower() == "token" for key in websocket.query_params.keys())


async def _authenticate_staff_token(token: str | None) -> tuple[User | None, int, str]:
    """Validate staff JWT using existing verification logic without logging secrets."""
    if not token:
        return None, WS_CLOSE_UNAUTHORIZED, "Authentication required."

    try:
        payload = decode_access_token(token)
        if payload.get("type") != "access":
            raise ValueError("Invalid token type.")
        user_id = UUID(payload["sub"])
    except jwt.ExpiredSignatureError:
        return None, WS_CLOSE_UNAUTHORIZED, "Access token has expired."
    except (jwt.PyJWTError, ValueError, KeyError):
        return None, WS_CLOSE_UNAUTHORIZED, "Invalid access token."

    async with AsyncSessionLocal() as db:
        user = await db.scalar(select(User).where(User.id == user_id).limit(1))

    if user is None or not user.is_active:
        return None, WS_CLOSE_UNAUTHORIZED, "User authentication is no longer valid."

    if user.role not in STAFF_WS_ROLES:
        return None, WS_CLOSE_FORBIDDEN, "Only Admin and Dispatcher users may connect."

    return user, 0, ""


async def _receive_first_frame_auth_token(
    websocket: WebSocket,
    *,
    timeout_seconds: float,
) -> tuple[str | None, str | None]:
    """Wait up to timeout_seconds for {"type": "auth", "token": "<jwt>"}.

    Returns (token, error_message). Never includes token data in error messages.
    """
    effective_timeout = min(
        MAX_WS_AUTH_TIMEOUT_SECONDS, max(0.1, float(timeout_seconds))
    )
    try:
        raw_message = await asyncio.wait_for(
            websocket.receive_text(),
            timeout=effective_timeout,
        )
    except asyncio.TimeoutError:
        return None, "Authentication timed out."
    except WebSocketDisconnect:
        return None, None
    except Exception:
        return None, "Malformed authentication message."

    if (
        not isinstance(raw_message, str)
        or len(raw_message.encode("utf-8")) > MAX_AUTH_MESSAGE_BYTES
    ):
        return None, "Malformed authentication message."

    try:
        parsed = json.loads(raw_message)
    except ValueError:
        return None, "Malformed authentication message."

    if not isinstance(parsed, dict) or parsed.get("type") != "auth":
        return None, "Authentication message must have type 'auth'."

    token = parsed.get("token")
    if not isinstance(token, str) or not token.strip():
        return None, "Authentication token is required."

    return token.strip(), None


@router.websocket("/ws/staff")
async def staff_live_map_ws(websocket: WebSocket) -> None:
    """Authorized WebSocket for Admin and Dispatcher live map updates.

    Security contract:
      - Query-string tokens (?token=...) are strictly rejected.
      - Clients MUST authenticate via first JSON frame within 5 seconds:
        {"type": "auth", "token": "<jwt>"}
      - Unauthenticated connections are never registered in realtime_manager
        and never receive snapshots, locations, or staff broadcasts.
    """
    if _has_query_token(websocket):
        await websocket.close(
            code=WS_CLOSE_UNAUTHORIZED,
            reason="Query-string authentication is not permitted.",
        )
        return

    await websocket.accept()
    registered = False

    try:
        frame_token, frame_error = await _receive_first_frame_auth_token(
            websocket,
            timeout_seconds=settings.WS_AUTH_TIMEOUT_SECONDS,
        )
        if frame_error is not None:
            try:
                await websocket.send_json(
                    {
                        "type": "error",
                        "data": {
                            "code": WS_CLOSE_UNAUTHORIZED,
                            "message": frame_error,
                        },
                    }
                )
                await websocket.close(
                    code=WS_CLOSE_UNAUTHORIZED,
                    reason=frame_error,
                )
            except Exception:
                pass
            return

        if frame_token is None:
            # Client disconnected before sending an auth message.
            return

        user, close_code, close_reason = await _authenticate_staff_token(frame_token)
        if user is None:
            try:
                await websocket.send_json(
                    {
                        "type": "error",
                        "data": {"code": close_code, "message": close_reason},
                    }
                )
                await websocket.close(code=close_code, reason=close_reason)
            except Exception:
                pass
            return

        await realtime_manager.register_staff(
            websocket,
            user_id=user.id,
            role=user.role,
        )
        registered = True

        # Confirm authorization only after staff registration succeeds.
        await websocket.send_json(
            jsonable_encoder(
                {
                    "type": "connection.ready",
                    "data": {
                        "channel": "staff",
                        "role": user.role.value,
                        "server_time": datetime.now(timezone.utc).isoformat(),
                    },
                }
            )
        )

        # Keep connection alive; handle lightweight ping/pong heartbeats.
        while True:
            raw = await websocket.receive_text()
            try:
                msg = json.loads(raw)
            except ValueError:
                continue
            if isinstance(msg, dict) and msg.get("type") == "ping":
                await websocket.send_json(
                    {
                        "type": "pong",
                        "data": {
                            "server_time": datetime.now(timezone.utc).isoformat(),
                        },
                    }
                )
    except WebSocketDisconnect:
        pass
    except Exception:
        logger.debug("staff_ws_connection_closed_with_error")
    finally:
        if registered:
            await realtime_manager.unregister_staff(websocket)


@router.websocket("/ws/track/{code}")
async def public_tracking_ws(websocket: WebSocket, code: str) -> None:
    """Public WebSocket scoped strictly to the single order matching tracking code."""
    clean_code = (code or "").strip()

    async with AsyncSessionLocal() as db:
        order, expires_at, is_expired = (
            await tracking_service.resolve_public_tracking_order(
                db,
                code=clean_code,
            )
        )
        if order is None:
            await websocket.close(
                code=WS_CLOSE_NOT_FOUND,
                reason="Tracking link not found.",
            )
            return

        if is_expired:
            await websocket.close(
                code=WS_CLOSE_EXPIRED,
                reason="Tracking link has expired.",
            )
            return

        snapshot = await tracking_service.get_public_tracking_payload(
            db,
            code=order.tracking_code,
            use_external_eta=False,
        )
        subscribed_code = order.tracking_code

    await websocket.accept()
    await realtime_manager.register_public(subscribed_code, websocket)

    try:
        await websocket.send_json(
            jsonable_encoder(
                {
                    "type": "tracking.snapshot",
                    "data": snapshot.model_dump(),
                }
            )
        )

        while True:
            try:
                raw = await asyncio.wait_for(
                    websocket.receive_text(),
                    timeout=60.0,
                )
            except asyncio.TimeoutError:
                # Periodically check if the link crossed its 7-day expiry.
                if (
                    expires_at is not None
                    and datetime.now(timezone.utc) >= expires_at
                ):
                    await websocket.send_json(
                        {
                            "type": "tracking.expired",
                            "data": {
                                "tracking_code": subscribed_code,
                                "is_expired": True,
                            },
                        }
                    )
                    await websocket.close(
                        code=WS_CLOSE_EXPIRED,
                        reason="Tracking link has expired.",
                    )
                    return
                continue

            try:
                msg = json.loads(raw)
            except ValueError:
                continue

            if isinstance(msg, dict) and msg.get("type") == "ping":
                await websocket.send_json(
                    {
                        "type": "pong",
                        "data": {
                            "server_time": datetime.now(timezone.utc).isoformat(),
                        },
                    }
                )
            # Explicitly ignore any attempt to subscribe to another order/code.
    except WebSocketDisconnect:
        pass
    except Exception:
        logger.debug("public_ws_connection_closed_with_error")
    finally:
        await realtime_manager.unregister_public(subscribed_code, websocket)
