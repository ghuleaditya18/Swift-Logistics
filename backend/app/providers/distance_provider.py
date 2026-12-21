from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
import math
from typing import Any, Protocol

import httpx

from app.core.config import settings


EARTH_RADIUS_KM = 6371.0
HAVERSINE_ROAD_MULTIPLIER = Decimal("1.3")
GEOAPIFY_ROUTING_URL = "https://api.geoapify.com/v1/routing"
VALID_GEOAPIFY_MODES = {
    "drive",
    "truck",
    "bicycle",
    "walk",
    "transit",
    "scooter",
    "motorcycle",
}


class DistanceProviderError(Exception):
    """Raised when an external road-distance provider fails or returns invalid data."""


@dataclass(frozen=True, slots=True)
class DistanceResult:
    distance_km: Decimal
    source: str
    provider_name: str
    fallback_used: bool
    duration_seconds: int | None = None
    route_geometry: list[list[float]] | None = None


class DistanceProvider(Protocol):
    provider_name: str

    async def get_distance_km(
        self,
        pickup_lat: Decimal,
        pickup_lng: Decimal,
        drop_lat: Decimal,
        drop_lng: Decimal,
    ) -> DistanceResult: ...


def _quantize_distance(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def validate_coordinates(
    lat: Decimal | float | str | None,
    lng: Decimal | float | str | None,
    label: str = "location",
) -> tuple[Decimal, Decimal]:
    """Validate geographic coordinates and reject missing, out-of-range, or (0, 0)."""
    if lat is None or lng is None:
        raise ValueError(f"Both latitude and longitude are required for {label}.")

    try:
        dec_lat = Decimal(str(lat))
        dec_lng = Decimal(str(lng))
    except Exception as exc:
        raise ValueError(f"Invalid coordinate values for {label}.") from exc

    if not dec_lat.is_finite() or not dec_lng.is_finite():
        raise ValueError(f"Coordinates for {label} must be finite numbers.")

    if dec_lat < Decimal("-90") or dec_lat > Decimal("90"):
        raise ValueError(
            f"{label.capitalize()} latitude must be between -90 and 90."
        )

    if dec_lng < Decimal("-180") or dec_lng > Decimal("180"):
        raise ValueError(
            f"{label.capitalize()} longitude must be between -180 and 180."
        )

    if dec_lat == Decimal("0") and dec_lng == Decimal("0"):
        raise ValueError(
            f"{label.capitalize()} coordinates cannot be (0, 0)."
        )

    return dec_lat, dec_lng


def calculate_haversine_distance_km(
    pickup_lat: Decimal,
    pickup_lng: Decimal,
    drop_lat: Decimal,
    drop_lng: Decimal,
    *,
    multiplier: Decimal = HAVERSINE_ROAD_MULTIPLIER,
) -> Decimal:
    """Calculate straight-line Haversine distance multiplied by road factor."""
    p_lat, p_lng = validate_coordinates(pickup_lat, pickup_lng, label="pickup")
    d_lat, d_lng = validate_coordinates(drop_lat, drop_lng, label="drop")

    lat1 = math.radians(float(p_lat))
    lon1 = math.radians(float(p_lng))
    lat2 = math.radians(float(d_lat))
    lon2 = math.radians(float(d_lng))

    dlat = lat2 - lat1
    dlon = lon2 - lon1

    a = (
        math.sin(dlat / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * (math.sin(dlon / 2) ** 2)
    )
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))
    straight_km = Decimal(str(EARTH_RADIUS_KM * c))

    return _quantize_distance(straight_km * multiplier)


class HaversineDistanceProvider:
    provider_name = "haversine"

    async def get_distance_km(
        self,
        pickup_lat: Decimal,
        pickup_lng: Decimal,
        drop_lat: Decimal,
        drop_lng: Decimal,
    ) -> DistanceResult:
        distance_km = calculate_haversine_distance_km(
            pickup_lat,
            pickup_lng,
            drop_lat,
            drop_lng,
        )
        return DistanceResult(
            distance_km=distance_km,
            source="haversine_fallback",
            provider_name=self.provider_name,
            fallback_used=True,
        )


def _normalize_geoapify_geometry(raw_geometry: Any) -> list[list[float]] | None:
    """Normalize Geoapify JSON or GeoJSON route geometry into [[lat, lng], ...]."""
    points: list[list[float]] = []

    if isinstance(raw_geometry, dict):
        coords = raw_geometry.get("coordinates")
        gtype = raw_geometry.get("type")
        if gtype == "LineString" and isinstance(coords, list):
            for pt in coords:
                if isinstance(pt, (list, tuple)) and len(pt) >= 2:
                    points.append([float(pt[1]), float(pt[0])])
        elif gtype == "MultiLineString" and isinstance(coords, list):
            for segment in coords:
                if isinstance(segment, list):
                    for pt in segment:
                        if isinstance(pt, (list, tuple)) and len(pt) >= 2:
                            points.append([float(pt[1]), float(pt[0])])
    elif isinstance(raw_geometry, list):
        for entry in raw_geometry:
            if isinstance(entry, list):
                for pt in entry:
                    if isinstance(pt, dict) and "lat" in pt and "lon" in pt:
                        points.append([float(pt["lat"]), float(pt["lon"])])
                    elif isinstance(pt, (list, tuple)) and len(pt) >= 2:
                        points.append([float(pt[1]), float(pt[0])])
            elif isinstance(entry, dict) and "lat" in entry and "lon" in entry:
                points.append([float(entry["lat"]), float(entry["lon"])])

    return points if len(points) >= 2 else None


class GeoapifyDistanceProvider:
    """Road-distance routing adapter backed by Geoapify Routing API."""

    def __init__(
        self,
        *,
        api_key: str,
        routing_mode: str = "drive",
        timeout_seconds: float = 6.0,
        base_url: str = GEOAPIFY_ROUTING_URL,
        provider_name: str = "geoapify",
    ):
        clean_mode = (routing_mode or "drive").strip().lower()
        self.api_key = api_key
        self.routing_mode = (
            clean_mode if clean_mode in VALID_GEOAPIFY_MODES else "drive"
        )
        self.timeout_seconds = timeout_seconds
        self.base_url = base_url.rstrip("/")
        self.provider_name = provider_name

    @staticmethod
    def _parse_route_payload(
        payload: Any,
    ) -> tuple[Decimal, int | None, list[list[float]] | None]:
        if not isinstance(payload, dict):
            raise DistanceProviderError("Geoapify returned non-object payload.")

        distance_meters: Any = None
        time_seconds: Any = None
        geometry_raw: Any = None

        results = payload.get("results")
        features = payload.get("features")

        if isinstance(results, list) and results and isinstance(results[0], dict):
            route = results[0]
            distance_meters = route.get("distance")
            time_seconds = route.get("time")
            geometry_raw = route.get("geometry")
        elif (
            isinstance(features, list)
            and features
            and isinstance(features[0], dict)
        ):
            feature = features[0]
            props = feature.get("properties") or {}
            distance_meters = props.get("distance")
            time_seconds = props.get("time")
            geometry_raw = feature.get("geometry")
        else:
            raise DistanceProviderError("Geoapify response contained no route.")

        if distance_meters is None:
            raise DistanceProviderError("Geoapify route missing distance value.")

        km = Decimal(str(distance_meters)) / Decimal("1000")
        if not km.is_finite() or km < Decimal("0"):
            raise DistanceProviderError("Geoapify returned invalid distance value.")

        duration: int | None = None
        if time_seconds is not None:
            try:
                parsed_time = int(round(float(time_seconds)))
                if parsed_time >= 0:
                    duration = parsed_time
            except (TypeError, ValueError):
                duration = None

        try:
            geometry = _normalize_geoapify_geometry(geometry_raw)
        except (TypeError, ValueError):
            geometry = None

        return _quantize_distance(km), duration, geometry

    async def get_distance_km(
        self,
        pickup_lat: Decimal,
        pickup_lng: Decimal,
        drop_lat: Decimal,
        drop_lng: Decimal,
    ) -> DistanceResult:
        p_lat, p_lng = validate_coordinates(pickup_lat, pickup_lng, label="pickup")
        d_lat, d_lng = validate_coordinates(drop_lat, drop_lng, label="drop")

        params = {
            "waypoints": f"{p_lat},{p_lng}|{d_lat},{d_lng}",
            "mode": self.routing_mode,
            "format": "json",
            "apiKey": self.api_key,
        }

        try:
            async with httpx.AsyncClient(
                timeout=self.timeout_seconds
            ) as client:
                response = await client.get(self.base_url, params=params)
                response.raise_for_status()
                payload = response.json()
        except httpx.TimeoutException as exc:
            raise DistanceProviderError(
                "Geoapify routing request timed out."
            ) from exc
        except httpx.HTTPStatusError as exc:
            raise DistanceProviderError(
                f"Geoapify routing failed with HTTP {exc.response.status_code}."
            ) from exc
        except httpx.HTTPError as exc:
            raise DistanceProviderError(
                "Geoapify routing network failure."
            ) from exc
        except ValueError as exc:
            raise DistanceProviderError(
                "Geoapify routing returned malformed JSON."
            ) from exc

        distance_km, duration_seconds, route_geometry = self._parse_route_payload(
            payload
        )
        return DistanceResult(
            distance_km=distance_km,
            source="geoapify_routing",
            provider_name=self.provider_name,
            fallback_used=False,
            duration_seconds=duration_seconds,
            route_geometry=route_geometry,
        )


class HttpMapsDistanceProvider:
    """Configurable external road-distance adapter using HTTP/JSON."""

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        timeout_seconds: float = 5.0,
        provider_name: str = "maps_http",
    ):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.timeout_seconds = timeout_seconds
        self.provider_name = provider_name

    @staticmethod
    def _extract_distance_km(payload: Any) -> Decimal:
        if not isinstance(payload, dict):
            raise DistanceProviderError("Maps provider returned non-object payload.")

        if payload.get("distance_km") is not None:
            raw = Decimal(str(payload["distance_km"]))
        elif (
            isinstance(payload.get("routes"), list)
            and payload["routes"]
            and isinstance(payload["routes"][0], dict)
        ):
            route = payload["routes"][0]
            meters = (
                route.get("summary", {}).get("distance")
                if isinstance(route.get("summary"), dict)
                else route.get("distance")
            )
            if meters is None:
                raise DistanceProviderError(
                    "Maps provider route missing distance value."
                )
            raw = Decimal(str(meters)) / Decimal("1000")
        else:
            raise DistanceProviderError(
                "Maps provider response did not include distance data."
            )

        if not raw.is_finite() or raw < Decimal("0"):
            raise DistanceProviderError(
                "Maps provider returned an invalid negative or non-finite distance."
            )

        return _quantize_distance(raw)

    async def get_distance_km(
        self,
        pickup_lat: Decimal,
        pickup_lng: Decimal,
        drop_lat: Decimal,
        drop_lng: Decimal,
    ) -> DistanceResult:
        p_lat, p_lng = validate_coordinates(pickup_lat, pickup_lng, label="pickup")
        d_lat, d_lng = validate_coordinates(drop_lat, drop_lng, label="drop")

        headers = {"Authorization": f"Bearer {self.api_key}"}
        params = {
            "start": f"{p_lng},{p_lat}",
            "end": f"{d_lng},{d_lat}",
        }

        try:
            async with httpx.AsyncClient(
                timeout=self.timeout_seconds
            ) as client:
                response = await client.get(
                    self.base_url,
                    params=params,
                    headers=headers,
                )
                response.raise_for_status()
                payload = response.json()
        except httpx.TimeoutException as exc:
            raise DistanceProviderError(
                "Maps provider request timed out."
            ) from exc
        except httpx.HTTPStatusError as exc:
            raise DistanceProviderError(
                f"Maps provider failed with HTTP {exc.response.status_code}."
            ) from exc
        except httpx.HTTPError as exc:
            raise DistanceProviderError(
                "Maps provider network failure."
            ) from exc
        except ValueError as exc:
            raise DistanceProviderError(
                "Maps provider returned malformed JSON."
            ) from exc

        distance_km = self._extract_distance_km(payload)
        return DistanceResult(
            distance_km=distance_km,
            source="maps_provider",
            provider_name=self.provider_name,
            fallback_used=False,
        )


class FakeDistanceProvider:
    """Deterministic distance provider for automated testing only."""

    def __init__(
        self,
        *,
        distance_km: Decimal = Decimal("12.40"),
        duration_seconds: int | None = None,
        route_geometry: list[list[float]] | None = None,
        error: Exception | None = None,
        provider_name: str = "fake_maps",
    ):
        self.distance_km = _quantize_distance(Decimal(str(distance_km)))
        self.duration_seconds = duration_seconds
        self.route_geometry = route_geometry
        self.error = error
        self.provider_name = provider_name

    async def get_distance_km(
        self,
        pickup_lat: Decimal,
        pickup_lng: Decimal,
        drop_lat: Decimal,
        drop_lng: Decimal,
    ) -> DistanceResult:
        validate_coordinates(pickup_lat, pickup_lng, label="pickup")
        validate_coordinates(drop_lat, drop_lng, label="drop")

        if self.error is not None:
            raise self.error

        return DistanceResult(
            distance_km=self.distance_km,
            source="maps_provider",
            provider_name=self.provider_name,
            fallback_used=False,
            duration_seconds=self.duration_seconds,
            route_geometry=self.route_geometry,
        )


class DistanceService:
    """Resolves road distance with automatic Haversine x 1.3 fallback."""

    def __init__(
        self,
        primary_provider: DistanceProvider | None = None,
        fallback_provider: DistanceProvider | None = None,
    ):
        self.primary_provider = primary_provider
        self.fallback_provider = (
            fallback_provider or HaversineDistanceProvider()
        )

    async def calculate_distance(
        self,
        pickup_lat: Decimal | float | str,
        pickup_lng: Decimal | float | str,
        drop_lat: Decimal | float | str,
        drop_lng: Decimal | float | str,
    ) -> DistanceResult:
        p_lat, p_lng = validate_coordinates(pickup_lat, pickup_lng, label="pickup")
        d_lat, d_lng = validate_coordinates(drop_lat, drop_lng, label="drop")

        if self.primary_provider is not None:
            try:
                result = await self.primary_provider.get_distance_km(
                    p_lat,
                    p_lng,
                    d_lat,
                    d_lng,
                )
                if (
                    not result.distance_km.is_finite()
                    or result.distance_km < Decimal("0")
                ):
                    raise DistanceProviderError(
                        "Invalid provider distance returned."
                    )
                return result
            except DistanceProviderError:
                pass
            except Exception:
                pass

        return await self.fallback_provider.get_distance_km(
            p_lat,
            p_lng,
            d_lat,
            d_lng,
        )


def build_distance_service() -> DistanceService:
    provider_mode = (settings.DISTANCE_PROVIDER or "haversine").strip().lower()
    geoapify_key = (settings.GEOAPIFY_API_KEY or "").strip()

    if (
        provider_mode in ("maps", "maps_http", "openrouteservice", "http")
        and settings.MAPS_PROVIDER_BASE_URL
        and settings.MAPS_PROVIDER_API_KEY
    ):
        primary: DistanceProvider | None = HttpMapsDistanceProvider(
            base_url=settings.MAPS_PROVIDER_BASE_URL,
            api_key=settings.MAPS_PROVIDER_API_KEY,
            timeout_seconds=settings.MAPS_PROVIDER_TIMEOUT_SECONDS,
            provider_name=provider_mode,
        )
    elif geoapify_key and provider_mode not in ("haversine_only", "disabled"):
        primary = GeoapifyDistanceProvider(
            api_key=geoapify_key,
            routing_mode=settings.GEOAPIFY_ROUTING_MODE,
            timeout_seconds=settings.MAPS_PROVIDER_TIMEOUT_SECONDS,
        )
    else:
        primary = None

    return DistanceService(
        primary_provider=primary,
        fallback_provider=HaversineDistanceProvider(),
    )
