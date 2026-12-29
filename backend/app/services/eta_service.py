from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import math
import time
from typing import Any

from app.core.config import settings
from app.providers.distance_provider import (
    DistanceService,
    build_distance_service,
    calculate_haversine_distance_km,
    validate_coordinates,
)


ETA_CACHE_TTL_SECONDS = 60.0
ETA_CACHE_MAX_ENTRIES = 512

_eta_cache: dict[tuple[float, float, float, float], tuple[float, dict[str, Any]]] = {}


@dataclass(frozen=True, slots=True)
class EtaEstimate:
    distance_km: float
    estimated_minutes: int
    estimated_arrival_at: datetime
    method: str
    is_approximate: bool
    label: str


def clear_eta_cache() -> None:
    _eta_cache.clear()


def _prune_eta_cache(now_mono: float) -> None:
    expired_keys = [
        key
        for key, (expires_at, _) in _eta_cache.items()
        if expires_at <= now_mono
    ]
    for key in expired_keys:
        _eta_cache.pop(key, None)

    if len(_eta_cache) > ETA_CACHE_MAX_ENTRIES:
        sorted_items = sorted(_eta_cache.items(), key=lambda item: item[1][0])
        overflow = len(_eta_cache) - ETA_CACHE_MAX_ENTRIES
        for key, _ in sorted_items[:overflow]:
            _eta_cache.pop(key, None)


def _minutes_from_distance_km(
    distance_km: Decimal,
    *,
    average_speed_kmh: float | None = None,
) -> int:
    speed = average_speed_kmh or settings.ETA_AVERAGE_SPEED_KMH
    if speed <= 0:
        speed = 30.0
    dist_float = float(distance_km)
    if dist_float <= 0.15:
        return 0
    return max(1, int(math.ceil((dist_float / speed) * 60.0)))


def _build_eta_label(minutes: int, *, is_approximate: bool) -> str:
    if minutes <= 0:
        return "Arriving now"
    prefix = "Approx. " if is_approximate else "Est. "
    if minutes < 60:
        return f"{prefix}{minutes} min"
    hours, rem = divmod(minutes, 60)
    if rem == 0:
        return f"{prefix}{hours} hr"
    return f"{prefix}{hours} hr {rem} min"


def calculate_approximate_eta(
    origin_lat: Decimal | float | None,
    origin_lng: Decimal | float | None,
    dest_lat: Decimal | float | None,
    dest_lng: Decimal | float | None,
    *,
    now_utc: datetime | None = None,
) -> EtaEstimate | None:
    """Fast local ETA estimate using existing Haversine x 1.3 road factor."""
    if (
        origin_lat is None
        or origin_lng is None
        or dest_lat is None
        or dest_lng is None
    ):
        return None

    try:
        o_lat, o_lng = validate_coordinates(origin_lat, origin_lng, label="driver")
        d_lat, d_lng = validate_coordinates(dest_lat, dest_lng, label="drop")
    except ValueError:
        return None

    distance_km = calculate_haversine_distance_km(o_lat, o_lng, d_lat, d_lng)
    minutes = _minutes_from_distance_km(distance_km)
    base_time = now_utc or datetime.now(timezone.utc)
    arrival_at = base_time + timedelta(minutes=minutes)

    return EtaEstimate(
        distance_km=float(distance_km),
        estimated_minutes=minutes,
        estimated_arrival_at=arrival_at,
        method="haversine_estimate",
        is_approximate=True,
        label=_build_eta_label(minutes, is_approximate=True),
    )


async def estimate_eta(
    origin_lat: Decimal | float | None,
    origin_lng: Decimal | float | None,
    dest_lat: Decimal | float | None,
    dest_lng: Decimal | float | None,
    *,
    distance_service: DistanceService | None = None,
    use_external_provider: bool = True,
    now_utc: datetime | None = None,
) -> EtaEstimate | None:
    """Estimate arrival time, reusing Geoapify routing when configured."""
    if (
        origin_lat is None
        or origin_lng is None
        or dest_lat is None
        or dest_lng is None
    ):
        return None

    try:
        o_lat, o_lng = validate_coordinates(origin_lat, origin_lng, label="driver")
        d_lat, d_lng = validate_coordinates(dest_lat, dest_lng, label="drop")
    except ValueError:
        return None

    base_time = now_utc or datetime.now(timezone.utc)
    if not use_external_provider:
        return calculate_approximate_eta(
            o_lat,
            o_lng,
            d_lat,
            d_lng,
            now_utc=base_time,
        )

    cache_key = (
        round(float(o_lat), 3),
        round(float(o_lng), 3),
        round(float(d_lat), 3),
        round(float(d_lng), 3),
    )
    now_mono = time.monotonic()
    cached = _eta_cache.get(cache_key)
    if cached is not None and cached[0] > now_mono:
        info = cached[1]
        minutes = info["estimated_minutes"]
        return EtaEstimate(
            distance_km=info["distance_km"],
            estimated_minutes=minutes,
            estimated_arrival_at=base_time + timedelta(minutes=minutes),
            method=info["method"],
            is_approximate=info["is_approximate"],
            label=info["label"],
        )

    svc = distance_service or build_distance_service()
    if svc.primary_provider is None:
        return calculate_approximate_eta(
            o_lat,
            o_lng,
            d_lat,
            d_lng,
            now_utc=base_time,
        )

    result = await svc.calculate_distance(o_lat, o_lng, d_lat, d_lng)
    if result.duration_seconds is not None and not result.fallback_used:
        minutes = max(0, int(math.ceil(result.duration_seconds / 60.0)))
        method = result.source
        is_approx = False
    else:
        minutes = _minutes_from_distance_km(result.distance_km)
        method = "haversine_estimate"
        is_approx = True

    label = _build_eta_label(minutes, is_approximate=is_approx)
    _prune_eta_cache(now_mono)
    _eta_cache[cache_key] = (
        now_mono + ETA_CACHE_TTL_SECONDS,
        {
            "distance_km": float(result.distance_km),
            "estimated_minutes": minutes,
            "method": method,
            "is_approximate": is_approx,
            "label": label,
        },
    )

    return EtaEstimate(
        distance_km=float(result.distance_km),
        estimated_minutes=minutes,
        estimated_arrival_at=base_time + timedelta(minutes=minutes),
        method=method,
        is_approximate=is_approx,
        label=label,
    )
