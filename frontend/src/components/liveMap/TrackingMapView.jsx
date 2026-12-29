import { useEffect, useMemo, useRef, useState } from "react";
import {
  MapContainer,
  Marker,
  Polyline,
  Popup,
  TileLayer,
  useMap,
} from "react-leaflet";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { AlertTriangle, RotateCcw, ZoomIn, ZoomOut } from "lucide-react";

import {
  createDriverMarkerIcon,
  createDropMarkerIcon,
  createPickupMarkerIcon,
} from "../orders/leafletIcons";

const DEFAULT_CENTER = { lat: 20.5937, lng: 78.9629, zoom: 5 };

function getGeoapifyTileApiKey() {
  return String(import.meta.env?.VITE_GEOAPIFY_API_KEY || "").trim();
}

function FitBoundsController({ points, focusPoint, mapRef, fitOnceKey }) {
  const map = useMap();
  const lastFitKeyRef = useRef(null);

  useEffect(() => {
    mapRef.current = map;
    return () => {
      if (mapRef.current === map) {
        mapRef.current = null;
      }
    };
  }, [map, mapRef]);

  useEffect(() => {
    if (focusPoint?.lat != null && focusPoint?.lng != null) {
      map.setView([Number(focusPoint.lat), Number(focusPoint.lng)], Math.max(map.getZoom() || 12, 13), {
        animate: true,
      });
    }
  }, [map, focusPoint]);

  useEffect(() => {
    if (lastFitKeyRef.current === fitOnceKey && fitOnceKey != null) {
      return;
    }
    const valid = (points || []).filter(
      (pt) => Number.isFinite(Number(pt?.lat)) && Number.isFinite(Number(pt?.lng)),
    );
    if (valid.length === 0) return;

    lastFitKeyRef.current = fitOnceKey;
    if (valid.length === 1) {
      map.setView([Number(valid[0].lat), Number(valid[0].lng)], 13);
      return;
    }
    const bounds = L.latLngBounds(
      valid.map((pt) => [Number(pt.lat), Number(pt.lng)]),
    );
    map.fitBounds(bounds, { padding: [48, 48], maxZoom: 15 });
  }, [map, points, fitOnceKey]);

  return null;
}

/**
 * Reusable Leaflet tracking map using the existing Geoapify tile provider.
 * Supports multi-driver live fleet view and single-order public tracking view.
 */
function TrackingMapView({
  drivers = [],
  selectedDriverId = null,
  onSelectDriver = null,
  pickup = null,
  drop = null,
  routeLine = null,
  heightClass = "h-[360px] sm:h-[460px] lg:h-[520px]",
  ariaLabel = "Live tracking map",
  fitOnceKey = "initial",
}) {
  const tileApiKey = getGeoapifyTileApiKey();
  const tilesConfigured = Boolean(tileApiKey);
  const mapRef = useRef(null);
  const [tileError, setTileError] = useState(false);

  const pickupIcon = useMemo(() => createPickupMarkerIcon(), []);
  const dropIcon = useMemo(() => createDropMarkerIcon(), []);

  const tileUrl = tilesConfigured
    ? `https://maps.geoapify.com/v1/tile/osm-bright/{z}/{x}/{y}.png?apiKey=${encodeURIComponent(tileApiKey)}`
    : "";

  const mappableDrivers = useMemo(
    () =>
      (drivers || []).filter(
        (d) =>
          d?.lat != null &&
          d?.lng != null &&
          Number.isFinite(Number(d.lat)) &&
          Number.isFinite(Number(d.lng)),
      ),
    [drivers],
  );

  const fitPoints = useMemo(() => {
    const pts = [];
    for (const d of mappableDrivers) {
      pts.push({ lat: d.lat, lng: d.lng });
    }
    if (pickup?.lat != null && pickup?.lng != null) {
      pts.push({ lat: pickup.lat, lng: pickup.lng });
    }
    if (drop?.lat != null && drop?.lng != null) {
      pts.push({ lat: drop.lat, lng: drop.lng });
    }
    return pts;
  }, [mappableDrivers, pickup, drop]);

  const focusPoint = useMemo(() => {
    if (!selectedDriverId) return null;
    const found = mappableDrivers.find((d) => d.id === selectedDriverId);
    return found ? { lat: found.lat, lng: found.lng } : null;
  }, [selectedDriverId, mappableDrivers]);

  const handleResetView = () => {
    const map = mapRef.current;
    if (!map) return;
    if (fitPoints.length === 0) {
      map.setView([DEFAULT_CENTER.lat, DEFAULT_CENTER.lng], DEFAULT_CENTER.zoom);
      return;
    }
    if (fitPoints.length === 1) {
      map.setView([Number(fitPoints[0].lat), Number(fitPoints[0].lng)], 13);
      return;
    }
    const bounds = L.latLngBounds(
      fitPoints.map((pt) => [Number(pt.lat), Number(pt.lng)]),
    );
    map.fitBounds(bounds, { padding: [48, 48], maxZoom: 15 });
  };

  if (!tilesConfigured) {
    return (
      <div
        role="region"
        aria-label="Map tile configuration notice"
        className="rounded-xl border border-amber-200 bg-amber-50/70 p-4 text-xs text-[#111A33] sm:p-5"
      >
        <div className="flex items-start gap-3">
          <AlertTriangle
            size={18}
            className="mt-0.5 shrink-0 text-amber-600"
            aria-hidden="true"
          />
          <div className="space-y-1">
            <p className="font-bold">Geoapify map tile key is not configured</p>
            <p className="leading-relaxed text-slate-600">
              Set{" "}
              <code className="rounded bg-amber-100 px-1 py-0.5 font-mono text-[11px]">
                VITE_GEOAPIFY_API_KEY
              </code>{" "}
              to display interactive map tiles. Live tracking data and updates
              continue to stream normally.
            </p>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div
      role="region"
      aria-label={ariaLabel}
      data-testid="tracking-map-wrapper"
      className={`relative isolate z-0 w-full overflow-hidden rounded-xl border border-slate-200 bg-slate-100 ${heightClass}`}
    >
      <MapContainer
        center={[DEFAULT_CENTER.lat, DEFAULT_CENTER.lng]}
        zoom={DEFAULT_CENTER.zoom}
        maxZoom={20}
        scrollWheelZoom
        className="h-full w-full"
      >
        <TileLayer
          url={tileUrl}
          maxZoom={20}
          attribution='Powered by <a href="https://www.geoapify.com/" target="_blank" rel="noreferrer">Geoapify</a> | &copy; <a href="https://openmaptiles.org/" target="_blank" rel="noreferrer">OpenMapTiles</a> &copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">OpenStreetMap</a> contributors'
          eventHandlers={{
            load: () => setTileError(false),
            tileerror: () => setTileError(true),
          }}
        />

        <FitBoundsController
          points={fitPoints}
          focusPoint={focusPoint}
          mapRef={mapRef}
          fitOnceKey={fitOnceKey}
        />

        {pickup?.lat != null && pickup?.lng != null && (
          <Marker
            position={[Number(pickup.lat), Number(pickup.lng)]}
            icon={pickupIcon}
          >
            <Popup>
              <div className="text-xs">
                <strong className="text-[#3144D3]">Pickup</strong>
                {pickup.label && (
                  <p className="mt-0.5 text-slate-600">{pickup.label}</p>
                )}
              </div>
            </Popup>
          </Marker>
        )}

        {drop?.lat != null && drop?.lng != null && (
          <Marker
            position={[Number(drop.lat), Number(drop.lng)]}
            icon={dropIcon}
          >
            <Popup>
              <div className="text-xs">
                <strong className="text-amber-700">Drop</strong>
                {drop.label && (
                  <p className="mt-0.5 text-slate-600">{drop.label}</p>
                )}
              </div>
            </Popup>
          </Marker>
        )}

        {Array.isArray(routeLine) && routeLine.length >= 2 && (
          <Polyline
            positions={routeLine}
            pathOptions={{
              color: "#3144D3",
              weight: 3,
              opacity: 0.7,
              dashArray: "6 6",
            }}
          />
        )}

        {mappableDrivers.map((driver) => {
          const icon = createDriverMarkerIcon({
            label: driver.label || "Driver",
            freshness: driver.freshness || "fresh",
            selected: driver.id === selectedDriverId,
          });
          return (
            <Marker
              key={driver.id}
              position={[Number(driver.lat), Number(driver.lng)]}
              icon={icon}
              eventHandlers={
                onSelectDriver
                  ? { click: () => onSelectDriver(driver.id) }
                  : undefined
              }
            >
              {driver.popupContent && <Popup>{driver.popupContent}</Popup>}
            </Marker>
          );
        })}
      </MapContainer>

      {/* Map zoom/reset controls */}
      <div className="absolute right-2 top-2 z-[450] flex flex-col gap-1">
        <button
          type="button"
          onClick={() => mapRef.current?.zoomIn?.()}
          aria-label="Zoom in map"
          className="flex h-8 w-8 items-center justify-center rounded-md border border-slate-200 bg-white/95 text-slate-700 shadow-xs transition hover:bg-slate-50"
        >
          <ZoomIn size={15} />
        </button>
        <button
          type="button"
          onClick={() => mapRef.current?.zoomOut?.()}
          aria-label="Zoom out map"
          className="flex h-8 w-8 items-center justify-center rounded-md border border-slate-200 bg-white/95 text-slate-700 shadow-xs transition hover:bg-slate-50"
        >
          <ZoomOut size={15} />
        </button>
        <button
          type="button"
          onClick={handleResetView}
          aria-label="Fit map bounds"
          className="flex h-8 w-8 items-center justify-center rounded-md border border-slate-200 bg-white/95 text-slate-700 shadow-xs transition hover:bg-slate-50"
        >
          <RotateCcw size={14} />
        </button>
      </div>

      {tileError && (
        <div
          role="alert"
          className="absolute bottom-2 left-2 right-12 z-[450] flex items-center gap-2 rounded-md border border-red-200 bg-red-50/95 px-3 py-1.5 text-[11px] font-medium text-red-700 shadow-xs"
        >
          <AlertTriangle size={14} className="shrink-0" />
          <span>Unable to load some map tiles. Live markers remain active.</span>
        </div>
      )}
    </div>
  );
}

export default TrackingMapView;
