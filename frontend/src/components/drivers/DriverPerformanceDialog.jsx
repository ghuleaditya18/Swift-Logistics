import { useCallback, useEffect, useRef, useState } from "react";
import {
  CheckCircle2,
  XCircle,
  TrendingUp,
  Star,
  Clock,
  RefreshCw,
} from "lucide-react";

import Dialog from "../common/Dialog";
import Button from "../common/Button";
import { getDriverPerformance } from "../../api/drivers";
import {
  formatAverageRating,
  formatDurationMinutes,
  formatSuccessRate,
} from "../../utils/driverUtils";
import { formatFieldLabel, getErrorMessage } from "../../utils/formatters";

const CARD_TONE_STYLES = {
  blue: {
    container: "border-[#DCE4FF] bg-[#F5F7FF]",
    icon: "bg-[#E5EBFF] text-[#3144D3]",
  },
  emerald: {
    container: "border-emerald-200 bg-emerald-50/70",
    icon: "bg-emerald-100 text-emerald-700",
  },
  rose: {
    container: "border-rose-200 bg-rose-50/70",
    icon: "bg-rose-100 text-rose-700",
  },
  amber: {
    container: "border-[#FDECC8] bg-[#FFF9EC]",
    icon: "bg-[#FFF0CC] text-[#B45309]",
  },
  indigo: {
    container: "border-indigo-200 bg-indigo-50/70",
    icon: "bg-indigo-100 text-[#3144D3]",
  },
};

function MetricCard({ label, value, helper, icon: Icon, tone = "blue" }) {
  const styles = CARD_TONE_STYLES[tone] || CARD_TONE_STYLES.blue;

  return (
    <article
      className={`flex min-w-0 items-start justify-between gap-3 rounded-xl border p-3.5 ${styles.container}`}
    >
      <div className="min-w-0 flex-1">
        <p className="text-xs font-medium text-slate-600">{label}</p>
        <p className="mt-1 break-words text-xl font-bold leading-tight tracking-tight text-[#111A33] tabular-nums">
          {value}
        </p>
        {helper && (
          <p className="mt-1 text-[11px] leading-snug text-slate-500">
            {helper}
          </p>
        )}
      </div>

      {Icon && (
        <span
          aria-hidden="true"
          className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-lg ${styles.icon}`}
        >
          <Icon size={18} strokeWidth={2} />
        </span>
      )}
    </article>
  );
}

function DriverPerformanceDialog({ driver, onClose }) {
  if (!driver) return null;

  return (
    <DriverPerformanceModal
      key={driver.id}
      driver={driver}
      onClose={onClose}
    />
  );
}

function DriverPerformanceModal({ driver, onClose }) {
  const [performance, setPerformance] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const inFlightRef = useRef(false);
  const requestIdRef = useRef(0);

  const driverId = driver.id;

  const fetchPerformance = useCallback(async (targetDriverId) => {
    if (!targetDriverId || inFlightRef.current) return;

    const currentRequestId = requestIdRef.current + 1;
    requestIdRef.current = currentRequestId;
    inFlightRef.current = true;
    setLoading(true);
    setError("");

    try {
      const response = await getDriverPerformance(targetDriverId);
      if (requestIdRef.current !== currentRequestId) return;
      setPerformance(response?.performance || null);
    } catch (err) {
      if (requestIdRef.current !== currentRequestId) return;
      setPerformance(null);
      setError(
        getErrorMessage(err, "Unable to load driver performance metrics."),
      );
    } finally {
      if (requestIdRef.current === currentRequestId) {
        inFlightRef.current = false;
        setLoading(false);
      }
    }
  }, []);

  useEffect(() => {
    let active = true;
    const currentRequestId = requestIdRef.current + 1;
    requestIdRef.current = currentRequestId;
    inFlightRef.current = true;

    getDriverPerformance(driverId)
      .then((response) => {
        if (!active || requestIdRef.current !== currentRequestId) return;
        setPerformance(response?.performance || null);
        setError("");
      })
      .catch((err) => {
        if (!active || requestIdRef.current !== currentRequestId) return;
        setPerformance(null);
        setError(
          getErrorMessage(err, "Unable to load driver performance metrics."),
        );
      })
      .finally(() => {
        if (active && requestIdRef.current === currentRequestId) {
          inFlightRef.current = false;
          setLoading(false);
        }
      });

    return () => {
      active = false;
      requestIdRef.current += 1;
      inFlightRef.current = false;
    };
  }, [driverId]);

  const handleRetry = () => {
    if (loading) return;
    fetchPerformance(driverId);
  };

  const hasCompletedOutcomes =
    performance &&
    performance.delivered_orders + performance.failed_orders > 0;

  const driverName = driver.full_name || driver.email;
  const description = `${driver.vehicle_no} · ${formatFieldLabel(driver.vehicle_type)} · Licence ${driver.licence_no}`;

  return (
    <Dialog
      open
      onClose={onClose}
      title={`Driver Performance: ${driverName}`}
      description={description}
      size="large"
      footer={
        <>
          <Button
            type="button"
            variant="secondary"
            disabled={loading}
            onClick={handleRetry}
          >
            <RefreshCw
              size={14}
              aria-hidden="true"
              className={loading ? "animate-spin" : ""}
            />
            <span>{loading ? "Loading..." : "Refresh"}</span>
          </Button>
          <Button type="button" variant="primary" onClick={onClose}>
            Close
          </Button>
        </>
      }
    >
      <div className="space-y-4">
        {loading ? (
          <div
            role="status"
            aria-live="polite"
            className="flex items-center justify-center gap-2.5 rounded-xl border border-slate-200 bg-slate-50/70 py-10 text-sm text-slate-600"
          >
            <span className="data-table__spinner" aria-hidden="true" />
            <span>Loading performance metrics...</span>
          </div>
        ) : error ? (
          <div
            role="alert"
            className="flex flex-col items-start justify-between gap-3 rounded-xl border border-red-200 bg-red-50 p-4 text-xs text-red-700 sm:flex-row sm:items-center"
          >
            <p className="font-medium">{error}</p>
            <Button
              type="button"
              size="small"
              variant="secondary"
              disabled={loading}
              onClick={handleRetry}
            >
              Retry
            </Button>
          </div>
        ) : performance ? (
          <>
            {!hasCompletedOutcomes && (
              <div
                role="status"
                className="rounded-xl border border-dashed border-slate-300 bg-slate-50/80 px-4 py-3 text-xs text-slate-600"
              >
                No completed deliveries or failed delivery attempts have been
                recorded for this driver yet.
              </div>
            )}

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
              <MetricCard
                label="Delivered Orders"
                value={performance.delivered_orders}
                helper="Distinct completed deliveries"
                icon={CheckCircle2}
                tone="emerald"
              />
              <MetricCard
                label="Failed Orders"
                value={performance.failed_orders}
                helper="Includes distinct retried failures"
                icon={XCircle}
                tone="rose"
              />
              <MetricCard
                label="Success Rate"
                value={formatSuccessRate(performance.success_rate)}
                helper={
                  hasCompletedOutcomes
                    ? "Delivered ÷ (Delivered + Failed)"
                    : "No completed orders yet"
                }
                icon={TrendingUp}
                tone="blue"
              />
              <MetricCard
                label="Average Rating"
                value={formatAverageRating(performance.average_rating)}
                helper={
                  performance.average_rating === null
                    ? "No customer ratings recorded"
                    : "From delivered order ratings (1–5)"
                }
                icon={Star}
                tone="amber"
              />
              <MetricCard
                label="Average Delivery Time"
                value={formatDurationMinutes(
                  performance.average_delivery_time_minutes,
                )}
                helper={
                  performance.average_delivery_time_minutes === null
                    ? "No valid pickup-to-delivery times"
                    : "Average pickup to delivery duration"
                }
                icon={Clock}
                tone="indigo"
              />
            </div>

            <p className="text-[11px] leading-relaxed text-slate-500">
              Figures reflect persisted order, failure-retry, and rating records
              for this driver. Pending, assigned, in-transit, and cancelled
              orders are excluded from the success-rate calculation.
            </p>
          </>
        ) : null}
      </div>
    </Dialog>
  );
}

export default DriverPerformanceDialog;
