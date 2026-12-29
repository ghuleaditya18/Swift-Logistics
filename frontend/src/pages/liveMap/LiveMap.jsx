import { useCallback, useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  AlertTriangle,
  ExternalLink,
  MapPinOff,
  Navigation,
  RefreshCw,
  Truck,
  Wifi,
  WifiOff,
} from "lucide-react";

import Button from "../../components/common/Button";
import SummaryCard from "../../components/common/SummaryCard";
import TrackingMapView from "../../components/liveMap/TrackingMapView";
import {
  STATUS_BADGE_STYLES,
  getStatusLabel,
} from "../../components/orders/orderStatusUtils";
import { getAccessToken } from "../../api/client";
import { buildWebSocketUrl, getLiveMapSnapshot } from "../../api/tracking";
import { useReconnectingWebSocket } from "../../hooks/useReconnectingWebSocket";
import {
  formatDateTime,
  formatFieldLabel,
  getErrorMessage,
} from "../../utils/formatters";

const DELAYED_THRESHOLD_SECONDS = 30;

function computeFreshnessFromTimestamp(isoTimestamp, staleThresholdSeconds) {
  if (!isoTimestamp) return { freshness: "no_location", ageSeconds: null };
  const ms = new Date(isoTimestamp).getTime();
  if (Number.isNaN(ms)) return { freshness: "no_location", ageSeconds: null };
  const ageSeconds = Math.max(0, Math.floor((Date.now() - ms) / 1000));
  if (ageSeconds >= staleThresholdSeconds) return { freshness: "stale", ageSeconds };
  if (ageSeconds >= DELAYED_THRESHOLD_SECONDS) return { freshness: "delayed", ageSeconds };
  return { freshness: "fresh", ageSeconds };
}

function formatRelativeAge(ageSeconds) {
  if (ageSeconds == null) return "No location yet";
  if (ageSeconds < 5) return "Just now";
  if (ageSeconds < 60) return `${ageSeconds}s ago`;
  const mins = Math.floor(ageSeconds / 60);
  if (mins < 60) return `${mins}m ago`;
  const hrs = Math.floor(mins / 60);
  return `${hrs}h ${mins % 60}m ago`;
}

const FRESHNESS_BADGE = {
  fresh: { label: "Live", cls: "border-emerald-200 bg-emerald-50 text-emerald-700" },
  delayed: { label: "Delayed", cls: "border-amber-200 bg-amber-50 text-amber-800" },
  stale: { label: "Stale", cls: "border-slate-300 bg-slate-100 text-slate-700" },
  no_location: {
    label: "No Location",
    cls: "border-slate-200 bg-slate-50 text-slate-500",
  },
};

function ConnectionPill({ status, attemptCount, onReconnect }) {
  if (status === "connected") {
    return (
      <span
        role="status"
        className="inline-flex items-center gap-1.5 rounded-full border border-emerald-200 bg-emerald-50 px-2.5 py-1 text-xs font-semibold text-emerald-700"
      >
        <Wifi size={13} aria-hidden="true" />
        <span>Live Connected</span>
      </span>
    );
  }
  if (status === "reconnecting" || status === "connecting") {
    return (
      <span
        role="status"
        className="inline-flex items-center gap-1.5 rounded-full border border-amber-200 bg-amber-50 px-2.5 py-1 text-xs font-semibold text-amber-800"
      >
        <RefreshCw size={12} className="animate-spin" aria-hidden="true" />
        <span>
          {status === "reconnecting"
            ? `Reconnecting${attemptCount > 0 ? ` (${attemptCount})` : ""}...`
            : "Connecting..."}
        </span>
      </span>
    );
  }
  return (
    <button
      type="button"
      onClick={onReconnect}
      className="inline-flex items-center gap-1.5 rounded-full border border-red-200 bg-red-50 px-2.5 py-1 text-xs font-semibold text-red-700 hover:bg-red-100"
    >
      <WifiOff size={13} aria-hidden="true" />
      <span>Disconnected · Retry</span>
    </button>
  );
}

function LiveMap() {
  const navigate = useNavigate();

  const [driversMap, setDriversMap] = useState({});
  const [staleThresholdSeconds, setStaleThresholdSeconds] = useState(120);
  const [selectedDriverId, setSelectedDriverId] = useState(null);
  const [filterMode, setFilterMode] = useState("all");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [fitKey, setFitKey] = useState(0);
  const [, setClockTick] = useState(0);

  // Re-evaluate freshness labels every 10s so stale indicators update automatically.
  useEffect(() => {
    const id = setInterval(() => setClockTick((t) => t + 1), 10000);
    return () => clearInterval(id);
  }, []);

  const fetchSnapshot = useCallback(async ({ showSpinner = false } = {}) => {
    if (showSpinner) setLoading(true);
    try {
      const data = await getLiveMapSnapshot();
      const nextMap = {};
      for (const item of data?.items || []) {
        nextMap[item.driver_id] = item;
      }
      setDriversMap(nextMap);
      if (data?.stale_threshold_seconds) {
        setStaleThresholdSeconds(data.stale_threshold_seconds);
      }
      setError("");
      setFitKey((prev) => (prev === 0 ? 1 : prev));
    } catch (err) {
      setError(getErrorMessage(err, "Unable to load live fleet positions."));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    getLiveMapSnapshot()
      .then((data) => {
        if (!active) return;
        const nextMap = {};
        for (const item of data?.items || []) {
          nextMap[item.driver_id] = item;
        }
        setDriversMap(nextMap);
        if (data?.stale_threshold_seconds) {
          setStaleThresholdSeconds(data.stale_threshold_seconds);
        }
        setError("");
        setFitKey((prev) => (prev === 0 ? 1 : prev));
      })
      .catch((err) => {
        if (!active) return;
        setError(getErrorMessage(err, "Unable to load live fleet positions."));
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  const handleWsMessage = useCallback(
    (msg) => {
      if (!msg || typeof msg !== "object") return;
      const { type, data } = msg;
      if (!data) return;

      if (type === "driver.location_updated") {
        const driverId = data.driver_id;
        if (!driverId) return;

        setDriversMap((prev) => {
          const existing = prev[driverId];
          const updatedOrder = data.order_id
            ? {
                ...(existing?.active_order || {}),
                id: data.order_id,
                number: data.order_number || existing?.active_order?.number || "",
                status: data.order_status || existing?.active_order?.status || "in_transit",
              }
            : existing?.active_order || null;

          return {
            ...prev,
            [driverId]: {
              ...(existing || {
                driver_id: driverId,
                vehicle_type: data.vehicle_type || "van",
                vehicle_no: data.vehicle_no || "",
                is_verified: true,
              }),
              driver_id: driverId,
              driver_name: data.driver_name || existing?.driver_name || "Driver",
              status: data.driver_status || existing?.status || "busy",
              lat: Number(data.lat),
              lng: Number(data.lng),
              accuracy: data.accuracy != null ? Number(data.accuracy) : null,
              last_seen_at: data.recorded_at || new Date().toISOString(),
              active_order: updatedOrder,
            },
          };
        });
      } else if (type === "driver.status_changed" || type === "order.status_changed") {
        // Refresh full snapshot so active order assignments/releases stay exact.
        fetchSnapshot({ showSpinner: false });
      }
    },
    [fetchSnapshot],
  );

  const wsUrl = useMemo(() => buildWebSocketUrl("/ws/staff"), []);

  const handleWsTerminalClose = useCallback((closeCode, reason) => {
    if (closeCode === 4401 || closeCode === 4403) {
      setError(
        reason ||
          "Live updates authentication failed. Please refresh or sign in again.",
      );
    }
  }, []);

  const { status: wsStatus, attemptCount, lastError: wsError, reconnectNow } =
    useReconnectingWebSocket({
      url: wsUrl,
      enabled: true,
      getAuthToken: getAccessToken,
      onMessage: handleWsMessage,
      onReconnected: () => fetchSnapshot({ showSpinner: false }),
      onTerminalClose: handleWsTerminalClose,
    });

  const enrichedDrivers = useMemo(() => {
    return Object.values(driversMap).map((driver) => {
      const hasCoords = driver.lat != null && driver.lng != null;
      const { freshness, ageSeconds } = hasCoords
        ? computeFreshnessFromTimestamp(driver.last_seen_at, staleThresholdSeconds)
        : { freshness: "no_location", ageSeconds: null };
      return { ...driver, freshness, ageSeconds };
    });
  }, [driversMap, staleThresholdSeconds]);

  const summary = useMemo(() => {
    const total = enrichedDrivers.length;
    const withLoc = enrichedDrivers.filter((d) => d.freshness !== "no_location").length;
    const activeJobs = enrichedDrivers.filter((d) => Boolean(d.active_order)).length;
    const inTransit = enrichedDrivers.filter(
      (d) => d.active_order?.status === "in_transit",
    ).length;
    const stale = enrichedDrivers.filter((d) => d.freshness === "stale").length;
    const noLoc = enrichedDrivers.filter((d) => d.freshness === "no_location").length;
    return { total, withLoc, activeJobs, inTransit, stale, noLoc };
  }, [enrichedDrivers]);

  const filteredDrivers = useMemo(() => {
    if (filterMode === "active_jobs") {
      return enrichedDrivers.filter((d) => Boolean(d.active_order));
    }
    if (filterMode === "in_transit") {
      return enrichedDrivers.filter((d) => d.active_order?.status === "in_transit");
    }
    if (filterMode === "stale") {
      return enrichedDrivers.filter(
        (d) => d.freshness === "stale" || d.freshness === "no_location",
      );
    }
    return enrichedDrivers;
  }, [enrichedDrivers, filterMode]);

  const selectedDriver = useMemo(
    () => enrichedDrivers.find((d) => d.driver_id === selectedDriverId) || null,
    [enrichedDrivers, selectedDriverId],
  );

  const mapDrivers = useMemo(
    () =>
      filteredDrivers.map((d) => {
        const badge = FRESHNESS_BADGE[d.freshness] || FRESHNESS_BADGE.no_location;
        return {
          id: d.driver_id,
          label: d.driver_name,
          lat: d.lat,
          lng: d.lng,
          freshness: d.freshness,
          popupContent: (
            <div className="min-w-[180px] space-y-1 text-xs">
              <div className="flex items-center justify-between gap-2">
                <strong className="text-[#111A33]">{d.driver_name}</strong>
                <span className={`rounded-full border px-1.5 py-0.5 text-[10px] font-semibold ${badge.cls}`}>
                  {badge.label}
                </span>
              </div>
              <p className="text-slate-600">
                {formatFieldLabel(d.vehicle_type)} · {d.vehicle_no}
              </p>
              {d.active_order && (
                <p className="font-mono text-[11px] font-semibold text-[#3144D3]">
                  {d.active_order.number} ({getStatusLabel(d.active_order.status)})
                </p>
              )}
              <p className="text-[11px] text-slate-500">
                Updated: {formatRelativeAge(d.ageSeconds)}
              </p>
            </div>
          ),
        };
      }),
    [filteredDrivers],
  );

  const selectedPickup = selectedDriver?.active_order?.pickup_lat != null
    ? {
        lat: selectedDriver.active_order.pickup_lat,
        lng: selectedDriver.active_order.pickup_lng,
        label: selectedDriver.active_order.pickup_address,
      }
    : null;
  const selectedDrop = selectedDriver?.active_order?.drop_lat != null
    ? {
        lat: selectedDriver.active_order.drop_lat,
        lng: selectedDriver.active_order.drop_lng,
        label: selectedDriver.active_order.drop_address,
      }
    : null;

  return (
    <section aria-labelledby="live-map-heading" className="page-shell space-y-4">
      {/* HEADER */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1
            id="live-map-heading"
            className="text-xl font-bold tracking-tight text-[#111A33]"
          >
            Live Fleet Map
          </h1>
          <p className="mt-0.5 text-xs text-slate-500">
            Real-time driver locations, active orders, and location freshness.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <ConnectionPill
            status={wsStatus}
            attemptCount={attemptCount}
            onReconnect={reconnectNow}
          />
          <Button
            type="button"
            size="small"
            variant="secondary"
            disabled={loading}
            onClick={() => fetchSnapshot({ showSpinner: true })}
          >
            <RefreshCw
              size={14}
              aria-hidden="true"
              className={loading ? "animate-spin" : ""}
            />
            <span>Refresh</span>
          </Button>
        </div>
      </div>

      {/* SUMMARY CARDS */}
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <SummaryCard label="Active Drivers" value={summary.total} tone="info" />
        <SummaryCard label="With Location" value={summary.withLoc} tone="success" />
        <SummaryCard label="In Transit" value={summary.inTransit} tone="warning" />
        <SummaryCard label="Stale / Missing" value={summary.stale + summary.noLoc} tone="default" />
      </div>

      {(error || (wsStatus !== "connected" && wsError)) && (
        <div
          role="alert"
          className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-amber-200 bg-amber-50 px-4 py-2.5 text-xs font-medium text-amber-900"
        >
          <span className="flex items-center gap-2">
            <AlertTriangle size={15} className="shrink-0" aria-hidden="true" />
            <span>{error || wsError}</span>
          </span>
          {error && (
            <Button
              type="button"
              size="small"
              variant="secondary"
              onClick={() => fetchSnapshot({ showSpinner: true })}
            >
              Retry
            </Button>
          )}
        </div>
      )}

      {/* MAIN GRID: MAP + DRIVER PANEL */}
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-[1fr_340px]">
        <div className="space-y-3">
          <div className="flex flex-wrap items-center gap-1.5">
            {[
              { id: "all", label: `All (${summary.total})` },
              { id: "active_jobs", label: `Active Jobs (${summary.activeJobs})` },
              { id: "in_transit", label: `In Transit (${summary.inTransit})` },
              { id: "stale", label: `Stale / No GPS (${summary.stale + summary.noLoc})` },
            ].map((tab) => (
              <button
                key={tab.id}
                type="button"
                onClick={() => setFilterMode(tab.id)}
                className={`rounded-lg border px-3 py-1.5 text-xs font-semibold transition ${
                  filterMode === tab.id
                    ? "border-[#3144D3] bg-[#3144D3] text-white"
                    : "border-slate-200 bg-white text-slate-600 hover:bg-slate-50"
                }`}
              >
                {tab.label}
              </button>
            ))}
          </div>

          {loading ? (
            <div
              role="status"
              aria-live="polite"
              className="flex h-[360px] items-center justify-center gap-2.5 rounded-xl border border-slate-200 bg-white text-sm text-slate-600 sm:h-[460px]"
            >
              <span className="data-table__spinner" aria-hidden="true" />
              <span>Loading fleet locations...</span>
            </div>
          ) : (
            <TrackingMapView
              drivers={mapDrivers}
              selectedDriverId={selectedDriverId}
              onSelectDriver={setSelectedDriverId}
              pickup={selectedPickup}
              drop={selectedDrop}
              fitOnceKey={fitKey}
              ariaLabel="Staff live fleet map"
            />
          )}

          {/* Selected Driver Job Detail Card */}
          {selectedDriver && (
            <section
              aria-label="Selected driver details"
              className="rounded-xl border border-[#3144D3]/25 bg-white p-4 shadow-xs"
            >
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="min-w-0 space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <h2 className="text-sm font-bold text-[#111A33]">
                      {selectedDriver.driver_name}
                    </h2>
                    <span
                      className={`inline-flex rounded-full border px-2 py-0.5 text-[11px] font-semibold ${
                        (FRESHNESS_BADGE[selectedDriver.freshness] || FRESHNESS_BADGE.no_location).cls
                      }`}
                    >
                      {(FRESHNESS_BADGE[selectedDriver.freshness] || FRESHNESS_BADGE.no_location).label}
                    </span>
                  </div>
                  <p className="text-xs text-slate-600">
                    {formatFieldLabel(selectedDriver.vehicle_type)} ·{" "}
                    {selectedDriver.vehicle_no} · Driver status:{" "}
                    {formatFieldLabel(selectedDriver.status)}
                  </p>
                  <p className="text-xs text-slate-500">
                    Last updated:{" "}
                    {selectedDriver.last_seen_at
                      ? `${formatDateTime(selectedDriver.last_seen_at, { includeSeconds: true })} (${formatRelativeAge(selectedDriver.ageSeconds)})`
                      : "No location received yet"}
                    {selectedDriver.accuracy != null
                      ? ` · ±${Math.round(selectedDriver.accuracy)} m`
                      : ""}
                  </p>
                </div>

                {selectedDriver.active_order && (
                  <Button
                    type="button"
                    size="small"
                    onClick={() => navigate(`/orders/${selectedDriver.active_order.id}`)}
                  >
                    <span>Open Order</span>
                    <ExternalLink size={13} aria-hidden="true" />
                  </Button>
                )}
              </div>

              {selectedDriver.active_order ? (
                <div className="mt-3 grid grid-cols-1 gap-2 rounded-lg border border-slate-100 bg-slate-50/80 p-3 text-xs sm:grid-cols-2">
                  <div>
                    <span className="block font-semibold text-slate-500">Active Order</span>
                    <span className="font-mono font-bold text-[#111A33]">
                      {selectedDriver.active_order.number}
                    </span>
                    <span
                      className={`ml-2 inline-flex rounded-full border px-2 py-0.5 text-[10px] font-semibold ${
                        STATUS_BADGE_STYLES[selectedDriver.active_order.status] ||
                        "border-slate-200 bg-slate-100 text-slate-700"
                      }`}
                    >
                      {getStatusLabel(selectedDriver.active_order.status)}
                    </span>
                  </div>
                  <div>
                    <span className="block font-semibold text-slate-500">Coordinates</span>
                    <span className="font-mono text-slate-700">
                      {selectedDriver.lat != null && selectedDriver.lng != null
                        ? `${Number(selectedDriver.lat).toFixed(5)}, ${Number(selectedDriver.lng).toFixed(5)}`
                        : "Unavailable"}
                    </span>
                  </div>
                </div>
              ) : (
                <p className="mt-2 text-xs text-slate-500">
                  No active order currently assigned to this driver.
                </p>
              )}
            </section>
          )}
        </div>

        {/* DRIVER LIST SIDEBAR */}
        <aside
          aria-label="Active drivers list"
          className="flex max-h-[560px] flex-col rounded-xl border border-slate-200 bg-white shadow-2xs"
        >
          <div className="border-b border-slate-100 px-4 py-3">
            <h2 className="flex items-center gap-2 text-sm font-bold text-[#111A33]">
              <Truck size={15} className="text-[#3144D3]" aria-hidden="true" />
              <span>Drivers ({filteredDrivers.length})</span>
            </h2>
          </div>

          <div className="flex-1 divide-y divide-slate-100 overflow-y-auto">
            {!loading && filteredDrivers.length === 0 ? (
              <div className="p-6 text-center text-xs text-slate-500">
                <MapPinOff size={22} className="mx-auto mb-2 text-slate-400" aria-hidden="true" />
                <p className="font-semibold text-slate-700">No drivers match this view</p>
                <p className="mt-1">
                  Active drivers with live GPS updates will appear here automatically.
                </p>
              </div>
            ) : (
              filteredDrivers.map((driver) => {
                const badge =
                  FRESHNESS_BADGE[driver.freshness] || FRESHNESS_BADGE.no_location;
                const isSelected = driver.driver_id === selectedDriverId;

                return (
                  <button
                    key={driver.driver_id}
                    type="button"
                    onClick={() => setSelectedDriverId(driver.driver_id)}
                    className={`w-full px-4 py-3 text-left transition ${
                      isSelected ? "bg-[#EEF1FF]/70" : "hover:bg-slate-50"
                    }`}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <span className="truncate text-xs font-bold text-[#111A33]">
                        {driver.driver_name}
                      </span>
                      <span
                        className={`inline-flex shrink-0 rounded-full border px-2 py-0.5 text-[10px] font-semibold ${badge.cls}`}
                      >
                        {badge.label}
                      </span>
                    </div>

                    <p className="mt-0.5 text-[11px] text-slate-500">
                      {formatFieldLabel(driver.vehicle_type)} · {driver.vehicle_no}
                    </p>

                    {driver.active_order && (
                      <div className="mt-1.5 flex items-center gap-1.5 text-[11px]">
                        <Navigation size={11} className="text-[#3144D3]" aria-hidden="true" />
                        <span className="font-mono font-semibold text-[#3144D3]">
                          {driver.active_order.number}
                        </span>
                        <span className="text-slate-500">
                          · {getStatusLabel(driver.active_order.status)}
                        </span>
                      </div>
                    )}

                    <p className="mt-1 text-[11px] text-slate-500">
                      {driver.freshness === "no_location"
                        ? "No location data reported yet"
                        : `Updated ${formatRelativeAge(driver.ageSeconds)}`}
                    </p>
                  </button>
                );
              })
            )}
          </div>
        </aside>
      </div>
    </section>
  );
}

export default LiveMap;
