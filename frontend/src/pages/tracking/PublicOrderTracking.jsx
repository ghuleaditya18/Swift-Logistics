import { useCallback, useEffect, useMemo, useState } from "react";
import { useParams } from "react-router-dom";
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  MapPin,
  Navigation,
  Package,
  RefreshCw,
  Truck,
  Wifi,
  WifiOff,
  XCircle,
} from "lucide-react";

import Button from "../../components/common/Button";
import TrackingMapView from "../../components/liveMap/TrackingMapView";
import {
  STATUS_BADGE_STYLES,
  getStatusLabel,
} from "../../components/orders/orderStatusUtils";
import { buildWebSocketUrl, getPublicTracking } from "../../api/tracking";
import { useReconnectingWebSocket } from "../../hooks/useReconnectingWebSocket";
import { formatDateTime } from "../../utils/formatters";

const TRACKING_STEPS = [
  { key: "pending", label: "Order Received" },
  { key: "assigned", label: "Driver Assigned" },
  { key: "in_transit", label: "In Transit" },
  { key: "delivered", label: "Delivered" },
];

function getStepIndex(status) {
  return TRACKING_STEPS.findIndex((s) => s.key === status);
}

function PublicOrderTracking() {
  const { code } = useParams();

  const [tracking, setTracking] = useState(null);
  const [viewState, setViewState] = useState("loading"); // loading | ok | not_found | expired | error
  const [errorMessage, setErrorMessage] = useState("");
  const [reloadKey, setReloadKey] = useState(0);

  const loadTracking = useCallback(async () => {
    if (!code) {
      setViewState("not_found");
      return;
    }
    try {
      const data = await getPublicTracking(code);
      setTracking(data);
      setViewState("ok");
      setErrorMessage("");
    } catch (err) {
      const httpStatus = err?.response?.status;
      if (httpStatus === 404) {
        setViewState("not_found");
        setTracking(null);
      } else if (httpStatus === 410) {
        setViewState("expired");
        setTracking(null);
      } else if (httpStatus === 429) {
        setViewState("error");
        setErrorMessage(
          "Too many requests right now. Please wait a moment and try again.",
        );
      } else {
        setViewState("error");
        setErrorMessage(
          "Unable to load tracking information right now. Please try again.",
        );
      }
    }
  }, [code]);

  useEffect(() => {
    if (!code) {
      return undefined;
    }
    let active = true;
    getPublicTracking(code)
      .then((data) => {
        if (!active) return;
        setTracking(data);
        setViewState("ok");
        setErrorMessage("");
      })
      .catch((err) => {
        if (!active) return;
        const httpStatus = err?.response?.status;
        if (httpStatus === 404) {
          setViewState("not_found");
          setTracking(null);
        } else if (httpStatus === 410) {
          setViewState("expired");
          setTracking(null);
        } else if (httpStatus === 429) {
          setViewState("error");
          setErrorMessage(
            "Too many requests right now. Please wait a moment and try again.",
          );
        } else {
          setViewState("error");
          setErrorMessage(
            "Unable to load tracking information right now. Please try again.",
          );
        }
      });
    return () => {
      active = false;
    };
  }, [code, reloadKey]);

  const handleWsMessage = useCallback((msg) => {
    if (!msg || typeof msg !== "object") return;
    const { type, data } = msg;
    if (!data) return;

    if (type === "tracking.snapshot") {
      setTracking(data);
      setViewState("ok");
      return;
    }

    if (type === "tracking.expired") {
      setViewState("expired");
      setTracking(null);
      return;
    }

    if (type === "driver.location_updated") {
      setTracking((prev) => {
        if (!prev || prev.status !== "in_transit") return prev;
        return {
          ...prev,
          driver_location: data.driver_location || prev.driver_location,
          eta: data.eta !== undefined ? data.eta : prev.eta,
          last_updated_at: data.last_updated_at || prev.last_updated_at,
        };
      });
      return;
    }

    if (type === "order.status_changed") {
      setTracking((prev) => {
        if (!prev) return prev;
        const nextStatus = data.status || prev.status;
        const nextTimeline = Array.isArray(prev.timeline) ? [...prev.timeline] : [];
        if (
          data.event_at &&
          !nextTimeline.some(
            (ev) => ev.status === nextStatus && ev.event_at === data.event_at,
          )
        ) {
          nextTimeline.push({ status: nextStatus, event_at: data.event_at });
        }
        return {
          ...prev,
          status: nextStatus,
          driver_first_name:
            data.driver_first_name !== undefined && data.driver_first_name !== null
              ? data.driver_first_name
              : prev.driver_first_name,
          // Hide driver coordinates immediately when no longer in transit.
          driver_location:
            nextStatus === "in_transit" ? prev.driver_location : null,
          eta: nextStatus === "in_transit" ? prev.eta : null,
          last_updated_at: data.last_updated_at || data.event_at || prev.last_updated_at,
          timeline: nextTimeline,
        };
      });
    }
  }, []);

  const handleTerminalClose = useCallback((closeCode) => {
    if (closeCode === 4410) {
      setViewState("expired");
      setTracking(null);
    } else if (closeCode === 4404) {
      setViewState("not_found");
      setTracking(null);
    }
  }, []);

  const wsUrl = useMemo(
    () => (code ? buildWebSocketUrl(`/ws/track/${encodeURIComponent(code)}`) : ""),
    [code],
  );

  const shouldConnectWs = viewState === "ok" && Boolean(tracking);
  const { status: wsStatus, reconnectNow } = useReconnectingWebSocket({
    url: wsUrl,
    enabled: shouldConnectWs,
    onMessage: handleWsMessage,
    onReconnected: loadTracking,
    onTerminalClose: handleTerminalClose,
  });

  const isInTransit = tracking?.status === "in_transit";
  const isDelivered = tracking?.status === "delivered";
  const isFailedOrCancelled =
    tracking?.status === "failed" || tracking?.status === "cancelled";

  const mapDrivers = useMemo(() => {
    if (!isInTransit || !tracking?.driver_location) return [];
    return [
      {
        id: "assigned-driver",
        label: tracking.driver_first_name || "Driver",
        lat: tracking.driver_location.lat,
        lng: tracking.driver_location.lng,
        freshness: "fresh",
        popupContent: (
          <div className="text-xs">
            <strong className="text-[#111A33]">
              {tracking.driver_first_name || "Your driver"}
            </strong>
            <p className="mt-0.5 text-slate-600">
              In transit · Updated{" "}
              {formatDateTime(tracking.driver_location.recorded_at, {
                includeSeconds: true,
              })}
            </p>
          </div>
        ),
      },
    ];
  }, [isInTransit, tracking]);

  const routeLine = useMemo(() => {
    if (!tracking?.pickup || !tracking?.drop) return null;
    if (isInTransit && tracking.driver_location) {
      return [
        [tracking.driver_location.lat, tracking.driver_location.lng],
        [tracking.drop.lat, tracking.drop.lng],
      ];
    }
    return [
      [tracking.pickup.lat, tracking.pickup.lng],
      [tracking.drop.lat, tracking.drop.lng],
    ];
  }, [tracking, isInTransit]);

  const activeStepIdx = getStepIndex(tracking?.status);

  return (
    <div className="min-h-screen bg-[#F5F7FC] px-4 py-6 sm:px-6 sm:py-8">
      <div className="mx-auto w-full max-w-2xl space-y-4">
        {/* BRAND HEADER */}
        <header className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-slate-200 bg-white px-4 py-3.5 shadow-2xs">
          <div className="flex items-center gap-2.5">
            <img
              src="/swift-logistics-mark.webp"
              alt="Swift Logistics"
              width={146}
              height={49}
              className="h-[24px] w-auto object-contain"
            />
            <div>
              <p className="text-sm font-bold leading-tight text-[#111A33]">
                Swift Logistics
              </p>
              <p className="text-[11px] font-medium text-slate-500">
                Live Order Tracking
              </p>
            </div>
          </div>

          {shouldConnectWs && (
            <div className="flex items-center gap-2">
              {wsStatus === "connected" ? (
                <span
                  role="status"
                  className="inline-flex items-center gap-1.5 rounded-full border border-emerald-200 bg-emerald-50 px-2.5 py-1 text-[11px] font-semibold text-emerald-700"
                >
                  <Wifi size={12} aria-hidden="true" />
                  <span>Live Updates</span>
                </span>
              ) : wsStatus === "reconnecting" || wsStatus === "connecting" ? (
                <span
                  role="status"
                  className="inline-flex items-center gap-1.5 rounded-full border border-amber-200 bg-amber-50 px-2.5 py-1 text-[11px] font-semibold text-amber-800"
                >
                  <RefreshCw size={11} className="animate-spin" aria-hidden="true" />
                  <span>Reconnecting...</span>
                </span>
              ) : (
                <button
                  type="button"
                  onClick={reconnectNow}
                  className="inline-flex items-center gap-1.5 rounded-full border border-red-200 bg-red-50 px-2.5 py-1 text-[11px] font-semibold text-red-700"
                >
                  <WifiOff size={12} aria-hidden="true" />
                  <span>Offline · Retry</span>
                </button>
              )}
            </div>
          )}
        </header>

        {/* LOADING */}
        {viewState === "loading" && (
          <section
            role="status"
            aria-live="polite"
            className="flex flex-col items-center justify-center gap-3 rounded-2xl border border-slate-200 bg-white py-16 text-sm text-slate-600 shadow-2xs"
          >
            <span className="data-table__spinner" aria-hidden="true" />
            <span>Loading tracking details...</span>
          </section>
        )}

        {/* INVALID TRACKING CODE */}
        {viewState === "not_found" && (
          <section
            role="alert"
            className="space-y-3 rounded-2xl border border-slate-200 bg-white px-6 py-12 text-center shadow-2xs"
          >
            <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-full bg-slate-100 text-slate-500">
              <Package size={24} aria-hidden="true" />
            </div>
            <h1 className="text-lg font-bold text-[#111A33]">
              Tracking Link Not Found
            </h1>
            <p className="mx-auto max-w-sm text-xs leading-relaxed text-slate-600">
              We could not find an order matching this tracking link. Please check
              that the URL was copied completely.
            </p>
          </section>
        )}

        {/* EXPIRED TRACKING LINK */}
        {viewState === "expired" && (
          <section
            role="alert"
            className="space-y-3 rounded-2xl border border-amber-200 bg-white px-6 py-12 text-center shadow-2xs"
          >
            <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-full bg-amber-50 text-amber-600">
              <Clock size={24} aria-hidden="true" />
            </div>
            <h1 className="text-lg font-bold text-[#111A33]">
              Tracking Link Expired
            </h1>
            <p className="mx-auto max-w-sm text-xs leading-relaxed text-slate-600">
              For your privacy, tracking links remain available for 7 days after
              an order is completed. Contact Swift Logistics support if you need
              assistance with a past delivery.
            </p>
          </section>
        )}

        {/* GENERIC ERROR */}
        {viewState === "error" && (
          <section
            role="alert"
            className="space-y-3 rounded-2xl border border-red-200 bg-white px-6 py-10 text-center shadow-2xs"
          >
            <AlertTriangle
              size={28}
              className="mx-auto text-red-500"
              aria-hidden="true"
            />
            <h1 className="text-base font-bold text-[#111A33]">
              Unable to Load Tracking
            </h1>
            <p className="text-xs text-slate-600">{errorMessage}</p>
            <Button
              type="button"
              size="small"
              onClick={() => setReloadKey((k) => k + 1)}
            >
              <RefreshCw size={14} aria-hidden="true" />
              <span>Try Again</span>
            </Button>
          </section>
        )}

        {/* VALID TRACKING VIEW */}
        {viewState === "ok" && tracking && (
          <main className="space-y-4">
            {/* STATUS CARD */}
            <section className="space-y-4 rounded-2xl border border-slate-200 bg-white p-5 shadow-2xs">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">
                    Order Number
                  </p>
                  <h1 className="font-mono text-lg font-bold text-[#111A33]">
                    {tracking.order_number}
                  </h1>
                </div>

                <span
                  className={`inline-flex rounded-full border px-3 py-1 text-xs font-semibold ${
                    STATUS_BADGE_STYLES[tracking.status] ||
                    "border-slate-200 bg-slate-100 text-slate-700"
                  }`}
                >
                  {getStatusLabel(tracking.status)}
                </span>
              </div>

              {/* Status Banner Copy */}
              {tracking.status === "pending" && (
                <p className="rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-2.5 text-xs text-slate-700">
                  Your order has been received and is awaiting driver assignment.
                </p>
              )}
              {tracking.status === "assigned" && (
                <p className="rounded-xl border border-blue-200 bg-blue-50/70 px-3.5 py-2.5 text-xs text-blue-900">
                  A driver has been assigned and will pick up your package shortly.
                </p>
              )}
              {isInTransit && (
                <p className="rounded-xl border border-emerald-200 bg-emerald-50/70 px-3.5 py-2.5 text-xs text-emerald-900">
                  Your order is on the way! Live driver position updates automatically.
                </p>
              )}
              {isDelivered && (
                <div className="flex items-center gap-2 rounded-xl border border-emerald-200 bg-emerald-50 px-3.5 py-2.5 text-xs font-medium text-emerald-800">
                  <CheckCircle2 size={16} className="shrink-0" aria-hidden="true" />
                  <span>Your order has been delivered.</span>
                </div>
              )}
              {isFailedOrCancelled && (
                <div className="flex items-center gap-2 rounded-xl border border-red-200 bg-red-50 px-3.5 py-2.5 text-xs font-medium text-red-800">
                  <XCircle size={16} className="shrink-0" aria-hidden="true" />
                  <span>
                    {tracking.status === "cancelled"
                      ? "This order was cancelled."
                      : "Delivery attempt was unsuccessful. Support will follow up with next steps."}
                  </span>
                </div>
              )}

              {/* Stepper for standard lifecycle */}
              {!isFailedOrCancelled && (
                <ol
                  aria-label="Order progress"
                  className="grid grid-cols-4 gap-2 pt-1"
                >
                  {TRACKING_STEPS.map((step, index) => {
                    const completed = activeStepIdx >= index;
                    const current = activeStepIdx === index;
                    return (
                      <li key={step.key} className="space-y-1.5 text-center">
                        <div
                          className={`mx-auto h-2 w-full rounded-full ${
                            completed ? "bg-[#3144D3]" : "bg-slate-200"
                          }`}
                        />
                        <span
                          className={`block text-[10px] font-semibold leading-tight sm:text-[11px] ${
                            current
                              ? "text-[#3144D3]"
                              : completed
                                ? "text-[#111A33]"
                                : "text-slate-400"
                          }`}
                        >
                          {step.label}
                        </span>
                      </li>
                    );
                  })}
                </ol>
              )}

              {/* DRIVER & ETA ROW */}
              <div className="grid grid-cols-1 gap-3 border-t border-slate-100 pt-3 sm:grid-cols-3">
                <div className="flex items-center gap-2">
                  <Truck size={15} className="shrink-0 text-[#3144D3]" aria-hidden="true" />
                  <div className="min-w-0">
                    <p className="text-[10px] font-semibold uppercase tracking-wide text-slate-500">
                      Driver
                    </p>
                    <p className="truncate text-xs font-semibold text-[#111A33]">
                      {tracking.driver_first_name || "Pending assignment"}
                    </p>
                  </div>
                </div>

                <div className="flex items-center gap-2">
                  <Clock size={15} className="shrink-0 text-[#3144D3]" aria-hidden="true" />
                  <div className="min-w-0">
                    <p className="text-[10px] font-semibold uppercase tracking-wide text-slate-500">
                      Estimated Arrival
                    </p>
                    <p className="truncate text-xs font-semibold text-[#111A33]">
                      {isInTransit
                        ? tracking.eta?.label || "ETA unavailable"
                        : isDelivered
                          ? "Completed"
                          : "Available when in transit"}
                    </p>
                    {isInTransit && tracking.eta?.is_approximate && (
                      <p className="text-[10px] text-slate-500">
                        Approximate estimate
                      </p>
                    )}
                  </div>
                </div>

                <div className="flex items-center gap-2">
                  <Navigation size={15} className="shrink-0 text-[#3144D3]" aria-hidden="true" />
                  <div className="min-w-0">
                    <p className="text-[10px] font-semibold uppercase tracking-wide text-slate-500">
                      Last Updated
                    </p>
                    <p className="truncate text-xs font-semibold text-[#111A33]">
                      {formatDateTime(tracking.last_updated_at, {
                        includeSeconds: true,
                      })}
                    </p>
                  </div>
                </div>
              </div>
            </section>

            {/* MAP SECTION */}
            <section className="space-y-3 rounded-2xl border border-slate-200 bg-white p-4 shadow-2xs">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="text-sm font-bold text-[#111A33]">
                  {isInTransit ? "Live Delivery Map" : "Route Overview"}
                </h2>
                {isInTransit && !tracking.driver_location && (
                  <span className="text-[11px] font-medium text-amber-700">
                    Waiting for driver GPS signal...
                  </span>
                )}
              </div>

              <TrackingMapView
                drivers={mapDrivers}
                pickup={tracking.pickup}
                drop={tracking.drop}
                routeLine={routeLine}
                heightClass="h-64 sm:h-80"
                ariaLabel="Order delivery tracking map"
                fitOnceKey={`${tracking.tracking_code}-${tracking.status}`}
              />

              {/* SAFE PICKUP / DROP CONTEXT */}
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                <div className="flex items-start gap-2 rounded-xl border border-slate-100 bg-slate-50/80 p-3 text-xs">
                  <MapPin size={14} className="mt-0.5 shrink-0 text-[#3144D3]" aria-hidden="true" />
                  <div className="min-w-0">
                    <span className="block font-semibold uppercase tracking-wide text-[#3144D3]">
                      Pickup
                    </span>
                    <span className="block break-words text-slate-700">
                      {tracking.pickup?.label}
                    </span>
                  </div>
                </div>
                <div className="flex items-start gap-2 rounded-xl border border-slate-100 bg-slate-50/80 p-3 text-xs">
                  <MapPin size={14} className="mt-0.5 shrink-0 text-amber-700" aria-hidden="true" />
                  <div className="min-w-0">
                    <span className="block font-semibold uppercase tracking-wide text-amber-700">
                      Delivery
                    </span>
                    <span className="block break-words text-slate-700">
                      {tracking.drop?.label}
                    </span>
                  </div>
                </div>
              </div>
            </section>

            {/* MINIMAL STATUS TIMELINE */}
            {Array.isArray(tracking.timeline) && tracking.timeline.length > 0 && (
              <section className="space-y-3 rounded-2xl border border-slate-200 bg-white p-4 shadow-2xs">
                <h2 className="text-sm font-bold text-[#111A33]">
                  Tracking Updates
                </h2>
                <ul className="space-y-2.5">
                  {[...tracking.timeline].reverse().map((event, idx) => (
                    <li
                      key={`${event.status}-${event.event_at}-${idx}`}
                      className="flex items-center justify-between gap-3 border-b border-slate-100 pb-2 text-xs last:border-b-0 last:pb-0"
                    >
                      <span className="font-semibold text-[#111A33]">
                        {getStatusLabel(event.status)}
                      </span>
                      <span className="shrink-0 text-slate-500">
                        {formatDateTime(event.event_at)}
                      </span>
                    </li>
                  ))}
                </ul>
              </section>
            )}

            {tracking.expires_at && (
              <p className="text-center text-[11px] text-slate-500">
                This tracking link remains accessible until{" "}
                {formatDateTime(tracking.expires_at)}.
              </p>
            )}
          </main>
        )}
      </div>
    </div>
  );
}

export default PublicOrderTracking;
