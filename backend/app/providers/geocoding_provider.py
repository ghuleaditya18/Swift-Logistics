from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
from decimal import Decimal
import time
from typing import Any, Protocol

import httpx

from app.core.config import settings
from app.providers.distance_provider import validate_coordinates


GEOAPIFY_SEARCH_URL = "https://api.geoapify.com/v1/geocode/search"
GEOAPIFY_AUTOCOMPLETE_URL = "https://api.geoapify.com/v1/geocode/autocomplete"
GEOAPIFY_REVERSE_URL = "https://api.geoapify.com/v1/geocode/reverse"


class GeocodingProviderError(Exception):
    """Raised when an external geocoding call fails without exposing secrets."""


@dataclass(frozen=True, slots=True)
class AddressSuggestion:
    address: str
    lat: Decimal
    lng: Decimal
    place_id: str | None = None
    primary_text: str | None = None
    secondary_text: str | None = None


@dataclass(frozen=True, slots=True)
class AddressSearchResult:
    configured: bool
    provider: str | None
    suggestions: list[AddressSuggestion]
    message: str | None = None


@dataclass(frozen=True, slots=True)
class ReverseGeocodeResult:
    found: bool
    address: str | None
    lat: Decimal
    lng: Decimal
    place_id: str | None = None
    provider: str | None = None
    message: str | None = None


class _TTLCache:
    """Bounded in-memory LRU cache with per-entry TTL for geocoding responses."""

    def __init__(self, max_size: int = 256, ttl_seconds: float = 300.0):
        self.max_size = max_size
        self.ttl_seconds = ttl_seconds
        self._store: OrderedDict[str, tuple[float, Any]] = OrderedDict()

    def get(self, key: str) -> Any | None:
        item = self._store.get(key)
        if item is None:
            return None
        expires_at, value = item
        if time.monotonic() > expires_at:
            self._store.pop(key, None)
            return None
        self._store.move_to_end(key)
        return value

    def set(self, key: str, value: Any) -> None:
        self._store[key] = (time.monotonic() + self.ttl_seconds, value)
        self._store.move_to_end(key)
        while len(self._store) > self.max_size:
            self._store.popitem(last=False)


class GeocodingProvider(Protocol):
    provider_name: str

    async def search(
        self,
        query: str,
        limit: int = 5,
    ) -> list[AddressSuggestion]: ...


def _parse_geoapify_items(payload: Any) -> list[AddressSuggestion]:
    """Parse Geoapify format=json (`results`) or GeoJSON (`features`) items."""
    if not isinstance(payload, dict):
        return []

    raw_items: list[dict[str, Any]] = []
    if isinstance(payload.get("results"), list):
        raw_items = [x for x in payload["results"] if isinstance(x, dict)]
    elif isinstance(payload.get("features"), list):
        for feat in payload["features"]:
            if not isinstance(feat, dict):
                continue
            props = feat.get("properties")
            if isinstance(props, dict):
                merged = dict(props)
                coords = (feat.get("geometry") or {}).get("coordinates")
                if (
                    ("lat" not in merged or "lon" not in merged)
                    and isinstance(coords, (list, tuple))
                    and len(coords) >= 2
                ):
                    merged.setdefault("lon", coords[0])
                    merged.setdefault("lat", coords[1])
                raw_items.append(merged)

    suggestions: list[AddressSuggestion] = []
    for item in raw_items:
        addr = str(item.get("formatted") or item.get("address") or "").strip()
        if not addr:
            parts = [
                str(item.get("address_line1") or "").strip(),
                str(item.get("address_line2") or "").strip(),
            ]
            addr = ", ".join(p for p in parts if p)
        if not addr:
            continue

        raw_lat = item.get("lat")
        raw_lng = item.get("lon") if item.get("lon") is not None else item.get("lng")

        try:
            lat, lng = validate_coordinates(raw_lat, raw_lng, label="suggestion")
        except ValueError:
            continue

        primary = str(item.get("address_line1") or "").strip() or addr
        secondary = str(item.get("address_line2") or "").strip() or None
        place_id = (
            str(item.get("place_id")).strip() if item.get("place_id") else None
        )

        suggestions.append(
            AddressSuggestion(
                address=addr,
                lat=lat,
                lng=lng,
                place_id=place_id,
                primary_text=primary,
                secondary_text=secondary,
            )
        )

    return suggestions


class GeoapifyGeocodingProvider:
    """Geoapify forward search, autocomplete, and reverse geocoding adapter."""

    def __init__(
        self,
        *,
        api_key: str,
        timeout_seconds: float = 6.0,
        search_url: str = GEOAPIFY_SEARCH_URL,
        autocomplete_url: str = GEOAPIFY_AUTOCOMPLETE_URL,
        reverse_url: str = GEOAPIFY_REVERSE_URL,
        provider_name: str = "geoapify",
        cache_ttl_seconds: float = 300.0,
    ):
        self.api_key = api_key
        self.timeout_seconds = timeout_seconds
        self.search_url = search_url.rstrip("/")
        self.autocomplete_url = autocomplete_url.rstrip("/")
        self.reverse_url = reverse_url.rstrip("/")
        self.provider_name = provider_name
        self._cache = _TTLCache(max_size=256, ttl_seconds=cache_ttl_seconds)

    @staticmethod
    def _build_country_filter(country_codes: list[str] | None) -> str | None:
        if not country_codes:
            return None
        cleaned = [
            str(code).strip().lower()
            for code in country_codes
            if str(code).strip()
        ]
        if not cleaned:
            return None
        return f"countrycode:{','.join(cleaned)}"

    async def _fetch_geoapify(
        self,
        url: str,
        params: dict[str, Any],
    ) -> dict[str, Any]:
        full_params = {**params, "format": "json", "apiKey": self.api_key}
        try:
            async with httpx.AsyncClient(
                timeout=self.timeout_seconds
            ) as client:
                response = await client.get(url, params=full_params)
                response.raise_for_status()
                payload = response.json()
        except httpx.TimeoutException as exc:
            raise GeocodingProviderError(
                "Geoapify geocoding request timed out."
            ) from exc
        except httpx.HTTPStatusError as exc:
            raise GeocodingProviderError(
                f"Geoapify geocoding failed with HTTP {exc.response.status_code}."
            ) from exc
        except httpx.HTTPError as exc:
            raise GeocodingProviderError(
                "Geoapify geocoding network failure."
            ) from exc
        except ValueError as exc:
            raise GeocodingProviderError(
                "Geoapify geocoding returned malformed JSON."
            ) from exc

        if not isinstance(payload, dict):
            raise GeocodingProviderError(
                "Geoapify geocoding returned unexpected payload."
            )
        return payload

    async def autocomplete(
        self,
        query: str,
        limit: int = 5,
        country_codes: list[str] | None = None,
    ) -> list[AddressSuggestion]:
        clean_query = query.strip()
        country_filter = self._build_country_filter(country_codes)
        cache_key = f"ac:{clean_query.lower()}:{limit}:{country_filter or ''}"
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cached

        params: dict[str, Any] = {"text": clean_query, "limit": limit}
        if country_filter:
            params["filter"] = country_filter

        payload = await self._fetch_geoapify(self.autocomplete_url, params)
        suggestions = _parse_geoapify_items(payload)
        self._cache.set(cache_key, suggestions)
        return suggestions

    async def search(
        self,
        query: str,
        limit: int = 5,
        country_codes: list[str] | None = None,
    ) -> list[AddressSuggestion]:
        clean_query = query.strip()
        country_filter = self._build_country_filter(country_codes)
        cache_key = f"sr:{clean_query.lower()}:{limit}:{country_filter or ''}"
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cached

        params: dict[str, Any] = {"text": clean_query, "limit": limit}
        if country_filter:
            params["filter"] = country_filter

        payload = await self._fetch_geoapify(self.search_url, params)
        suggestions = _parse_geoapify_items(payload)
        self._cache.set(cache_key, suggestions)
        return suggestions

    async def reverse(
        self,
        lat: Decimal,
        lng: Decimal,
    ) -> AddressSuggestion | None:
        v_lat, v_lng = validate_coordinates(lat, lng, label="reverse")
        cache_key = f"rev:{float(v_lat):.6f},{float(v_lng):.6f}"
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cached if cached != "__EMPTY__" else None

        payload = await self._fetch_geoapify(
            self.reverse_url,
            {"lat": str(v_lat), "lon": str(v_lng)},
        )
        items = _parse_geoapify_items(payload)
        top = items[0] if items else None
        self._cache.set(cache_key, top if top is not None else "__EMPTY__")
        return top


class HttpGeocodingProvider:
    """Configurable HTTP geocoding adapter returning validated coordinates."""

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str | None = None,
        timeout_seconds: float = 5.0,
        provider_name: str = "http_geocoder",
    ):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.timeout_seconds = timeout_seconds
        self.provider_name = provider_name

    @staticmethod
    def _parse_suggestions(payload: Any) -> list[AddressSuggestion]:
        items = payload if isinstance(payload, list) else payload.get("features", [])
        suggestions: list[AddressSuggestion] = []

        for item in items:
            if not isinstance(item, dict):
                continue

            if "address" in item and "lat" in item and "lng" in item:
                addr = str(item["address"]).strip()
                raw_lat, raw_lng = item["lat"], item["lng"]
            elif "display_name" in item and "lat" in item and "lon" in item:
                addr = str(item["display_name"]).strip()
                raw_lat, raw_lng = item["lat"], item["lon"]
            else:
                continue

            if not addr:
                continue

            try:
                lat, lng = validate_coordinates(raw_lat, raw_lng, label="suggestion")
            except ValueError:
                continue

            suggestions.append(AddressSuggestion(address=addr, lat=lat, lng=lng))

        return suggestions

    async def search(
        self,
        query: str,
        limit: int = 5,
    ) -> list[AddressSuggestion]:
        headers = (
            {"Authorization": f"Bearer {self.api_key}"}
            if self.api_key
            else {}
        )
        params = {"q": query, "format": "json", "limit": limit}

        async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
            response = await client.get(
                self.base_url,
                params=params,
                headers=headers,
            )
            response.raise_for_status()
            payload = response.json()

        return self._parse_suggestions(payload)


class FakeGeocodingProvider:
    """Deterministic geocoding adapter for automated tests only."""

    def __init__(
        self,
        suggestions: list[AddressSuggestion] | None = None,
        reverse_result: AddressSuggestion | None = None,
        error: Exception | None = None,
        provider_name: str = "fake_geocoder",
    ):
        self._suggestions = suggestions or []
        self._reverse_result = reverse_result
        self._error = error
        self.provider_name = provider_name

    async def search(
        self,
        query: str,
        limit: int = 5,
    ) -> list[AddressSuggestion]:
        if self._error is not None:
            raise self._error
        term = query.strip().lower()
        return [
            item
            for item in self._suggestions
            if term in item.address.lower()
        ][:limit]

    async def autocomplete(
        self,
        query: str,
        limit: int = 5,
        country_codes: list[str] | None = None,
    ) -> list[AddressSuggestion]:
        return await self.search(query, limit=limit)

    async def reverse(
        self,
        lat: Decimal,
        lng: Decimal,
    ) -> AddressSuggestion | None:
        if self._error is not None:
            raise self._error
        validate_coordinates(lat, lng, label="reverse")
        return self._reverse_result


class GeocodingService:
    def __init__(self, provider: GeocodingProvider | None = None):
        self.provider = provider

    async def search_addresses(
        self,
        query: str,
        limit: int = 5,
        *,
        country_codes: list[str] | None = None,
        mode: str = "autocomplete",
    ) -> AddressSearchResult:
        if self.provider is None:
            return AddressSearchResult(
                configured=False,
                provider=None,
                suggestions=[],
                message=(
                    "Address search provider is not configured. "
                    "Enter the street address and drop a pin on the map."
                ),
            )

        cleaned = query.strip()
        if len(cleaned) < 2:
            return AddressSearchResult(
                configured=True,
                provider=self.provider.provider_name,
                suggestions=[],
            )

        try:
            if mode == "autocomplete" and hasattr(self.provider, "autocomplete"):
                suggestions = await self.provider.autocomplete(
                    cleaned,
                    limit=limit,
                    country_codes=country_codes,
                )
            elif isinstance(self.provider, GeoapifyGeocodingProvider):
                suggestions = await self.provider.search(
                    cleaned,
                    limit=limit,
                    country_codes=country_codes,
                )
            else:
                suggestions = await self.provider.search(cleaned, limit=limit)
        except Exception:
            return AddressSearchResult(
                configured=True,
                provider=self.provider.provider_name,
                suggestions=[],
                message=(
                    "Address lookup service is temporarily unavailable. "
                    "Enter the address manually and select a map pin."
                ),
            )

        return AddressSearchResult(
            configured=True,
            provider=self.provider.provider_name,
            suggestions=suggestions,
        )

    async def reverse_geocode(
        self,
        lat: Decimal,
        lng: Decimal,
    ) -> ReverseGeocodeResult:
        v_lat, v_lng = validate_coordinates(lat, lng, label="reverse")

        if self.provider is None or not hasattr(self.provider, "reverse"):
            return ReverseGeocodeResult(
                found=False,
                address=None,
                lat=v_lat,
                lng=v_lng,
                provider=self.provider.provider_name if self.provider else None,
                message=(
                    "Reverse geocoding service is not configured. "
                    "Enter the street address manually."
                ),
            )

        try:
            match = await self.provider.reverse(v_lat, v_lng)
        except Exception:
            return ReverseGeocodeResult(
                found=False,
                address=None,
                lat=v_lat,
                lng=v_lng,
                provider=self.provider.provider_name,
                message=(
                    "Could not resolve street address for this pin. "
                    "Please enter the address manually."
                ),
            )

        if match is None or not match.address:
            return ReverseGeocodeResult(
                found=False,
                address=None,
                lat=v_lat,
                lng=v_lng,
                provider=self.provider.provider_name,
                message=(
                    "No street address was found at these coordinates. "
                    "Please enter the address manually."
                ),
            )

        return ReverseGeocodeResult(
            found=True,
            address=match.address,
            lat=v_lat,
            lng=v_lng,
            place_id=match.place_id,
            provider=self.provider.provider_name,
        )


def build_geocoding_service() -> GeocodingService:
    provider_name = (settings.GEOCODING_PROVIDER or "").strip().lower()
    geoapify_key = (settings.GEOAPIFY_API_KEY or "").strip()

    if provider_name and provider_name != "geoapify" and settings.GEOCODING_BASE_URL:
        return GeocodingService(
            provider=HttpGeocodingProvider(
                base_url=settings.GEOCODING_BASE_URL,
                api_key=settings.GEOCODING_API_KEY,
                timeout_seconds=settings.MAPS_PROVIDER_TIMEOUT_SECONDS,
                provider_name=provider_name,
            )
        )

    if geoapify_key and provider_name not in ("disabled", "none"):
        return GeocodingService(
            provider=GeoapifyGeocodingProvider(
                api_key=geoapify_key,
                timeout_seconds=settings.MAPS_PROVIDER_TIMEOUT_SECONDS,
            )
        )

    return GeocodingService(provider=None)
