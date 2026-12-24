import { useEffect, useMemo, useRef, useState } from "react";
import {
  MapContainer,
  Marker,
  Polyline,
  Popup,
  TileLayer,
  useMap,
  useMapEvents,
} from "react-leaflet";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import {
  MapPin,
  Navigation,
  ZoomIn,
  ZoomOut,
  RotateCcw,
  LocateFixed,
  AlertTriangle,
} from "lucide-react";

import {
  createDropMarkerIcon,
  createPickupMarkerIcon,
} from "./leafletIcons";

const DEFAULT_CENTER_BY_CALLING_CODE = {
  "+91": { lat: 20.5937, lng: 78.9629, zoom: 5 },
  "+1": { lat: 39.8283, lng: -98.5795, zoom: 4 },
  "+44": { lat: 54.5, lng: -3.0, zoom: 5 },
  "+61": { lat: -25.2744, lng: 133.7751, zoom: 4 },
  "+65": { lat: 1.3521, lng: 103.8198, zoom: 11 },
  "+971": { lat: 24.4539, lng: 54.3773, zoom: 7 },
};

function getGeoapifyTileApiKey() {
  return String(import.meta.env?.VITE_GEOAPIFY_API_KEY || "").trim();
}

function getDefaultView(countryCode) {
  return (
    DEFAULT_CENTER_BY_CALLING_CODE[countryCode] || {
      lat: 20.5937,
      lng: 78.9629,
      zoom: 5,
    }
  );
}

function formatCoord(lat, lng) {
  if (lat == null || lng == null) return "Not pinned";
  const numLat = Number(lat);
  const numLng = Number(lng);
  if (Number.isNaN(numLat) || Number.isNaN(numLng)) return "Not pinned";
  const ns = numLat >= 0 ? "N" : "S";
  const ew = numLng >= 0 ? "E" : "W";
  return `${Math.abs(numLat).toFixed(5)}° ${ns}, ${Math.abs(numLng).toFixed(5)}° ${ew}`;
}

function MapController({
  activeTarget,
  pickupPin,
  dropPin,
  countryCode,
  onSelectPin,
  readOnly = false,
  mapRef,
}) {
  const map = useMap();

  useEffect(() => {
    mapRef.current = map;
    return () => {
      if (mapRef.current === map) {
        mapRef.current = null;
      }
    };
  }, [map, mapRef]);

  useMapEvents({
    click(event) {
      if (readOnly || !onSelectPin) return;
      const lat = Number(event?.latlng?.lat);
      const lng = Number(event?.latlng?.lng);
      if (
        Number.isNaN(lat) ||
        Number.isNaN(lng) ||
        (Math.abs(lat) < 0.0001 && Math.abs(lng) < 0.0001)
      ) {
        return;
      }
      onSelectPin(activeTarget, {
        lat: lat.toFixed(6),
        lng: lng.toFixed(6),
      });
    },
  });

  const pickupLat = pickupPin?.lat;
  const pickupLng = pickupPin?.lng;
  const dropLat = dropPin?.lat;
  const dropLng = dropPin?.lng;

  useEffect(() => {
    const hasPickup = pickupLat != null && pickupLng != null;
    const hasDrop = dropLat != null && dropLng != null;

    if (hasPickup && hasDrop) {
      const bounds = L.latLngBounds(
        [Number(pickupLat), Number(pickupLng)],
        [Number(dropLat), Number(dropLng)],
      );
      map.fitBounds(bounds, { padding: [44, 44], maxZoom: 15 });
    } else if (hasPickup || hasDrop) {
      const lat = hasPickup ? pickupLat : dropLat;
      const lng = hasPickup ? pickupLng : dropLng;
      const targetZoom = Math.max(map.getZoom() || 5, 14);
      map.setView([Number(lat), Number(lng)], targetZoom, {
        animate: true,
      });
    } else {
      const def = getDefaultView(countryCode);
      map.setView([def.lat, def.lng], def.zoom);
    }
  }, [map, pickupLat, pickupLng, dropLat, dropLng, countryCode]);

  return null;
}

function LocationPinMap({
  activeTarget = "pickup",
  onChangeTarget,
  pickupPin,
  dropPin,
  pickupAddress = "",
  dropAddress = "",
  routeGeometry = null,
  onSelectPin,
  onRequestCurrentLocation,
  locatingCurrent = false,
  locatingLabel = "Locating...",
  countryCode = "+91",
  reverseGeocodingTarget = null,
  readOnly = false,
}) {
  const tileApiKey = getGeoapifyTileApiKey();
  const tilesConfigured = Boolean(tileApiKey);

  const mapRef = useRef(null);
  const [tileStatus, setTileStatus] = useState({
    loading: tilesConfigured,
    error: false,
  });

  const defaultView = getDefaultView(countryCode);
  const pickupIcon = useMemo(() => createPickupMarkerIcon(), []);
  const dropIcon = useMemo(() => createDropMarkerIcon(), []);

  const tileUrl = tilesConfigured
    ? `https://maps.geoapify.com/v1/tile/osm-bright/{z}/{x}/{y}.png?apiKey=${encodeURIComponent(tileApiKey)}`
    : "";

  const handleZoomIn = () => {
    mapRef.current?.zoomIn?.();
  };

  const handleZoomOut = () => {
    mapRef.current?.zoomOut?.();
  };

  const handleResetView = () => {
    const map = mapRef.current;
    if (!map) return;

    const hasPickup = pickupPin?.lat != null && pickupPin?.lng != null;
    const hasDrop = dropPin?.lat != null && dropPin?.lng != null;

    if (hasPickup && hasDrop) {
      const bounds = L.latLngBounds(
        [Number(pickupPin.lat), Number(pickupPin.lng)],
        [Number(dropPin.lat), Number(dropPin.lng)],
      );
      map.fitBounds(bounds, { padding: [44, 44], maxZoom: 15 });
      return;
    }

    if (hasPickup || hasDrop) {
      const target = hasPickup ? pickupPin : dropPin;
      map.setView([Number(target.lat), Number(target.lng)], 14);
      return;
    }

    map.setView([defaultView.lat, defaultView.lng], defaultView.zoom);
  };

  const hasValidPolyline =
    Array.isArray(routeGeometry) && routeGeometry.length >= 2;

  return (
    <div className="space-y-3">
      {/* PIN MODE & MAP CONTROLS */}
      {(!readOnly || tilesConfigured) && (
        <div className="flex flex-wrap items-center justify-between gap-2">
          {!readOnly ? (
            <div
              className="inline-flex flex-wrap rounded-lg border border-slate-200 bg-slate-50 p-1"
              role="group"
              aria-label="Active map pin selection mode"
            >
              <button
                type="button"
                onClick={() => onChangeTarget("pickup")}
                className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-semibold transition focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#3144D3] ${
                  activeTarget === "pickup"
                    ? "bg-[#3144D3] text-white shadow-2xs"
                    : "text-slate-600 hover:text-[#111A33]"
                }`}
              >
                <MapPin size={13} aria-hidden="true" />
                Set Pickup Pin
              </button>

              <button
                type="button"
                onClick={() => onChangeTarget("drop")}
                className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-semibold transition focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#3144D3] ${
                  activeTarget === "drop"
                    ? "bg-[#FFB238] text-[#111A33] shadow-2xs"
                    : "text-slate-600 hover:text-[#111A33]"
                }`}
              >
                <Navigation size={13} aria-hidden="true" />
                Set Drop Pin
              </button>
            </div>
          ) : (
            <span className="text-xs font-medium text-slate-500">
              Pickup &amp; Drop Route Map
            </span>
          )}

          <div className="flex flex-wrap items-center gap-1.5">
            {!readOnly && onRequestCurrentLocation && (
              <button
                type="button"
                onClick={onRequestCurrentLocation}
                disabled={locatingCurrent}
                aria-label="Locate me on the map"
                className="inline-flex h-8 items-center gap-1.5 rounded-md border border-slate-200 bg-white px-2.5 text-xs font-semibold text-[#111A33] transition hover:border-[#3144D3] hover:text-[#3144D3] disabled:cursor-not-allowed disabled:opacity-60 focus-visible:outline-2 focus-visible:outline-[#3144D3]"
              >
                <LocateFixed size={14} aria-hidden="true" />
                <span>{locatingCurrent ? locatingLabel : "Locate Me"}</span>
              </button>
            )}

            {tilesConfigured && (
              <>
                <button
                  type="button"
                  onClick={handleZoomIn}
                  aria-label="Zoom in map"
                  className="flex h-8 w-8 items-center justify-center rounded-md border border-slate-200 bg-white text-slate-600 transition hover:bg-slate-50 focus-visible:outline-2 focus-visible:outline-[#3144D3]"
                >
                  <ZoomIn size={15} />
                </button>
                <button
                  type="button"
                  onClick={handleZoomOut}
                  aria-label="Zoom out map"
                  className="flex h-8 w-8 items-center justify-center rounded-md border border-slate-200 bg-white text-slate-600 transition hover:bg-slate-50 focus-visible:outline-2 focus-visible:outline-[#3144D3]"
                >
                  <ZoomOut size={15} />
                </button>
                <button
                  type="button"
                  onClick={handleResetView}
                  aria-label="Reset map view"
                  className="flex h-8 w-8 items-center justify-center rounded-md border border-slate-200 bg-white text-slate-600 transition hover:bg-slate-50 focus-visible:outline-2 focus-visible:outline-[#3144D3]"
                >
                  <RotateCcw size={14} />
                </button>
              </>
            )}
          </div>
        </div>
      )}

      {/* LEAFLET MAP OR MISSING KEY NOTICE */}
      {!tilesConfigured ? (
        <div
          role="region"
          aria-label="Geoapify tile configuration notice"
          className="rounded-xl border border-amber-200 bg-amber-50/70 p-4 text-xs text-[#111A33] sm:p-5"
        >
          <div className="flex items-start gap-3">
            <AlertTriangle
              size={18}
              className="mt-0.5 shrink-0 text-amber-600"
              aria-hidden="true"
            />
            <div className="space-y-1">
              <p className="font-bold text-[#111A33]">
                Geoapify map tile key is not configured
              </p>
              <p className="leading-relaxed text-slate-600">
                Set{" "}
                <code className="rounded bg-amber-100 px-1 py-0.5 font-mono text-[11px]">
                  VITE_GEOAPIFY_API_KEY
                </code>{" "}
                in your frontend environment to render OpenStreetMap-based
                Geoapify map tiles. Address autocomplete, reverse geocoding, and
                routing continue to run securely through the backend API.
              </p>
            </div>
          </div>
        </div>
      ) : (
        <div
          data-testid="leaflet-map-wrapper"
          className="relative isolate z-0 h-64 w-full overflow-hidden rounded-xl border border-slate-200 bg-slate-100 sm:h-72 lg:h-80"
        >
          <MapContainer
            center={[defaultView.lat, defaultView.lng]}
            zoom={defaultView.zoom}
            maxZoom={20}
            scrollWheelZoom
            className="h-full w-full"
          >
            <TileLayer
              url={tileUrl}
              maxZoom={20}
              attribution='Powered by <a href="https://www.geoapify.com/" target="_blank" rel="noreferrer">Geoapify</a> | &copy; <a href="https://openmaptiles.org/" target="_blank" rel="noreferrer">OpenMapTiles</a> &copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">OpenStreetMap</a> contributors'
              eventHandlers={{
                loading: () =>
                  setTileStatus((prev) => ({ ...prev, loading: true })),
                load: () => setTileStatus({ loading: false, error: false }),
                tileerror: () =>
                  setTileStatus({ loading: false, error: true }),
              }}
            />

            <MapController
              activeTarget={activeTarget}
              pickupPin={pickupPin}
              dropPin={dropPin}
              countryCode={countryCode}
              onSelectPin={onSelectPin}
              readOnly={readOnly}
              mapRef={mapRef}
            />

            {pickupPin?.lat != null && pickupPin?.lng != null && (
              <Marker
                position={[Number(pickupPin.lat), Number(pickupPin.lng)]}
                icon={pickupIcon}
                draggable={!readOnly}
                eventHandlers={
                  readOnly
                    ? undefined
                    : {
                        dragend: (event) => {
                          const pos = event.target?.getLatLng?.();
                          if (!pos) return;
                          onSelectPin?.("pickup", {
                            lat: Number(pos.lat).toFixed(6),
                            lng: Number(pos.lng).toFixed(6),
                          });
                        },
                      }
                }
              >
                <Popup>
                  <div className="text-xs">
                    <strong className="text-[#3144D3]">Pickup</strong>
                    <p className="mt-0.5 text-slate-600">
                      {pickupAddress || formatCoord(pickupPin.lat, pickupPin.lng)}
                    </p>
                  </div>
                </Popup>
              </Marker>
            )}

            {dropPin?.lat != null && dropPin?.lng != null && (
              <Marker
                position={[Number(dropPin.lat), Number(dropPin.lng)]}
                icon={dropIcon}
                draggable={!readOnly}
                eventHandlers={
                  readOnly
                    ? undefined
                    : {
                        dragend: (event) => {
                          const pos = event.target?.getLatLng?.();
                          if (!pos) return;
                          onSelectPin?.("drop", {
                            lat: Number(pos.lat).toFixed(6),
                            lng: Number(pos.lng).toFixed(6),
                          });
                        },
                      }
                }
              >
                <Popup>
                  <div className="text-xs">
                    <strong className="text-amber-700">Drop</strong>
                    <p className="mt-0.5 text-slate-600">
                      {dropAddress || formatCoord(dropPin.lat, dropPin.lng)}
                    </p>
                  </div>
                </Popup>
              </Marker>
            )}

            {hasValidPolyline && (
              <Polyline
                positions={routeGeometry}
                pathOptions={{
                  color: "#3144D3",
                  weight: 4,
                  opacity: 0.85,
                }}
              />
            )}
          </MapContainer>

          {tileStatus.loading && (
            <div
              role="status"
              aria-live="polite"
              className="pointer-events-none absolute right-2 top-2 z-[450] inline-flex items-center gap-1.5 rounded-md bg-white/92 px-2.5 py-1 text-[11px] font-medium text-slate-700 shadow-2xs"
            >
              <span className="data-table__spinner" aria-hidden="true" />
              <span>Loading map tiles...</span>
            </div>
          )}

          {tileStatus.error && (
            <div
              role="alert"
              className="absolute left-2 right-2 top-2 z-[450] flex items-center gap-2 rounded-md border border-red-200 bg-red-50/95 px-3 py-1.5 text-[11px] font-medium text-red-700 shadow-xs"
            >
              <AlertTriangle size={14} className="shrink-0" />
              <span>
                Unable to load some Geoapify map tiles. Check network access or
                HTTP referrer key restrictions.
              </span>
            </div>
          )}

          {!readOnly && (
            <div className="pointer-events-none absolute bottom-7 left-2 z-[450] max-w-[calc(100%-1rem)] rounded-md bg-white/92 px-2.5 py-1 text-[11px] font-medium text-slate-600 shadow-2xs">
              Click on the map to set the{" "}
              <strong className="text-[#111A33]">{activeTarget}</strong> pin, or
              drag markers to adjust.
            </div>
          )}
        </div>
      )}

      {/* SELECTED PIN SUMMARY CHIPS */}
      <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
        <div className="flex items-center justify-between gap-2 rounded-lg border border-slate-200 bg-slate-50/70 px-3 py-2 text-xs">
          <span className="inline-flex items-center gap-1.5 font-semibold text-[#3144D3]">
            <span className="h-2.5 w-2.5 rounded-full bg-[#3144D3]" />
            Pickup
          </span>
          <span className="truncate font-mono text-[11px] text-slate-600">
            {reverseGeocodingTarget === "pickup"
              ? "Resolving address..."
              : formatCoord(pickupPin?.lat, pickupPin?.lng)}
          </span>
        </div>

        <div className="flex items-center justify-between gap-2 rounded-lg border border-slate-200 bg-slate-50/70 px-3 py-2 text-xs">
          <span className="inline-flex items-center gap-1.5 font-semibold text-amber-700">
            <span className="h-2.5 w-2.5 rounded-full bg-[#FFB238]" />
            Drop
          </span>
          <span className="truncate font-mono text-[11px] text-slate-600">
            {reverseGeocodingTarget === "drop"
              ? "Resolving address..."
              : formatCoord(dropPin?.lat, dropPin?.lng)}
          </span>
        </div>
      </div>
    </div>
  );
}

export default LocationPinMap;
