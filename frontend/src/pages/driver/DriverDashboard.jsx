import { useCallback, useEffect, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import {
  ArrowRight,
  CheckCircle2,
  MapPin,
  Package,
  Phone,
  RefreshCw,
  Truck,
  User,
} from "lucide-react";

import Button from "../../components/common/Button";
import DriverLocationBanner from "../../components/driver/DriverLocationBanner";
import { getDriverJobs } from "../../api/driverJobs";
import { useDriverLocationSharing } from "../../hooks/useDriverLocationSharing";
import {
  STATUS_BADGE_STYLES,
  getStatusLabel,
} from "../../components/orders/orderStatusUtils";
import {
  buildTelHref,
  getDriverStatusBadgeClasses,
} from "../../utils/driverUtils";
import {
  formatDateTime,
  formatFieldLabel,
  getErrorMessage,
} from "../../utils/formatters";

function DriverDashboard() {
  const navigate = useNavigate();
  const location = useLocation();

  const [driver, setDriver] = useState(null);
  const [jobs, setJobs] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [bannerMessage, setBannerMessage] = useState(
    () => location.state?.statusMessage || "",
  );
  const [reloadKey, setReloadKey] = useState(0);

  const refreshJobs = useCallback(() => {
    setLoading(true);
    setError("");
    setReloadKey((prev) => prev + 1);
  }, []);

  useEffect(() => {
    let active = true;

    const loadJobs = async () => {
      try {
        const data = await getDriverJobs();
        if (!active) return;
        setDriver(data?.driver || null);
        setJobs(Array.isArray(data?.items) ? data.items : []);
        setError("");
      } catch (err) {
        if (!active) return;
        setError(getErrorMessage(err, "Unable to load your assigned jobs."));
      } finally {
        if (active) setLoading(false);
      }
    };

    loadJobs();

    return () => {
      active = false;
    };
  }, [reloadKey]);

  const activeJob =
    jobs.find((job) => job.status === "in_transit") ||
    jobs.find((job) => job.status === "assigned") ||
    null;

  const locationTracking = useDriverLocationSharing({
    activeOrder: activeJob,
    enabled: !loading,
  });

  return (
    <section
      aria-labelledby="driver-jobs-heading"
      className="page-shell"
    >
      <div className="mx-auto w-full max-w-3xl space-y-4">
        {/* TOP HEADER */}
        <div className="flex items-center justify-between gap-3">
          <div className="min-w-0">
            <h1
              id="driver-jobs-heading"
              className="text-lg font-bold tracking-tight text-[#111A33] sm:text-xl"
            >
              My Jobs
            </h1>
            <p className="mt-0.5 text-xs text-slate-600">
              Active pickups and deliveries assigned to you.
            </p>
          </div>

          <Button
            type="button"
            size="small"
            variant="secondary"
            disabled={loading}
            onClick={refreshJobs}
            aria-label="Refresh assigned jobs"
            className="shrink-0 max-sm:min-w-[40px]! max-sm:px-2.5!"
          >
            <RefreshCw
              size={14}
              aria-hidden="true"
              className={loading ? "animate-spin" : ""}
            />
            <span className="hidden sm:inline">Refresh</span>
          </Button>
        </div>

        {/* DRIVER PROFILE CARD */}
        {driver && (
          <section
            aria-label="Driver profile"
            className="rounded-xl border border-slate-200 bg-white p-4 shadow-2xs"
          >
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div className="flex min-w-0 items-center gap-3">
                <span
                  aria-hidden="true"
                  className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-[#EEF1FF] text-[#3144D3]"
                >
                  <Truck size={20} />
                </span>
                <div className="min-w-0">
                  <p className="truncate text-sm font-bold text-[#111A33]">
                    {driver.full_name || driver.email}
                  </p>
                  {driver.full_name && (
                    <p className="truncate text-xs text-slate-600">
                      {driver.email}
                    </p>
                  )}
                  <p className="mt-1 text-xs font-medium text-slate-600">
                    {formatFieldLabel(driver.vehicle_type)} · {driver.vehicle_no} ·{" "}
                    <span className="font-mono">{driver.licence_no}</span>
                  </p>
                </div>
              </div>

              <span
                className={`inline-flex shrink-0 items-center rounded-full border px-2.5 py-0.5 text-xs font-semibold ${getDriverStatusBadgeClasses(
                  driver.status,
                )}`}
              >
                {formatFieldLabel(driver.status)}
              </span>
            </div>
          </section>
        )}

        {/* DRIVER LIVE LOCATION SHARING */}
        {!loading && <DriverLocationBanner tracking={locationTracking} />}

        {bannerMessage && (
          <div
            role="status"
            className="flex items-center justify-between gap-2 rounded-xl border border-emerald-200 bg-emerald-50 px-3.5 py-2.5 text-xs font-medium text-emerald-800"
          >
            <span>{bannerMessage}</span>
            <button
              type="button"
              onClick={() => setBannerMessage("")}
              aria-label="Dismiss status message"
              className="shrink-0 font-bold"
            >
              ×
            </button>
          </div>
        )}

        {error && (
          <div
            role="alert"
            className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-red-200 bg-red-50 px-3.5 py-2.5 text-xs font-medium text-red-700"
          >
            <span>{error}</span>
            <Button
              type="button"
              size="small"
              variant="secondary"
              onClick={refreshJobs}
            >
              Retry
            </Button>
          </div>
        )}

        {/* ACTIVE JOBS LIST */}
        {loading ? (
          <div
            role="status"
            aria-live="polite"
            className="flex items-center justify-center gap-2.5 rounded-xl border border-slate-200 bg-white py-12 text-sm text-slate-600 shadow-2xs"
          >
            <span className="data-table__spinner" aria-hidden="true" />
            <span>Loading assigned jobs...</span>
          </div>
        ) : jobs.length === 0 ? (
          <section className="rounded-xl border border-dashed border-slate-300 bg-white px-5 py-10 text-center shadow-2xs">
            <Package
              size={28}
              aria-hidden="true"
              className="mx-auto text-slate-400"
            />
            <h2 className="mt-3 text-sm font-bold text-[#111A33]">
              No active jobs assigned right now
            </h2>
            <p className="mx-auto mt-1 max-w-sm text-xs leading-5 text-slate-600">
              New pickups and deliveries assigned to you will appear here.
            </p>
          </section>
        ) : (
          <div className="space-y-3" aria-label="Assigned jobs list">
            {jobs.map((job) => {
              const telHref = buildTelHref(job.customer_phone);

              return (
                <article
                  key={job.id}
                  className="space-y-3 rounded-xl border border-slate-200 bg-white p-4 shadow-2xs"
                >
                  {/* Job Header */}
                  <div className="flex flex-wrap items-start justify-between gap-2 border-b border-slate-100 pb-3">
                    <div className="min-w-0">
                      <p className="font-mono text-sm font-bold text-[#111A33]">
                        {job.number}
                      </p>
                      {job.assigned_at && (
                        <p className="mt-0.5 text-xs text-slate-600">
                          Assigned {formatDateTime(job.assigned_at)}
                        </p>
                      )}
                    </div>

                    <div className="flex flex-wrap items-center gap-1.5">
                      {job.accepted_at && (
                        <span className="inline-flex items-center gap-1 rounded-full border border-emerald-200 bg-emerald-50 px-2.5 py-0.5 text-xs font-semibold text-emerald-700">
                          <CheckCircle2 size={12} aria-hidden="true" />
                          <span>Accepted</span>
                        </span>
                      )}
                      <span
                        className={`inline-flex whitespace-nowrap rounded-full border px-2.5 py-0.5 text-xs font-semibold ${
                          STATUS_BADGE_STYLES[job.status] ||
                          "border-slate-200 bg-slate-100 text-slate-700"
                        }`}
                      >
                        {getStatusLabel(job.status)}
                      </span>
                    </div>
                  </div>

                  {/* Customer Info */}
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex min-w-0 items-center gap-2">
                      <User
                        size={15}
                        aria-hidden="true"
                        className="shrink-0 text-slate-500"
                      />
                      <div className="min-w-0">
                        <p className="truncate text-sm font-semibold text-[#111A33]">
                          {job.customer_name}
                        </p>
                        <p className="font-mono text-xs text-slate-600">
                          {job.customer_phone}
                        </p>
                      </div>
                    </div>

                    {telHref && (
                      <a
                        href={telHref}
                        aria-label={`Call ${job.customer_name}`}
                        className="inline-flex min-h-[40px] items-center gap-1.5 rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs font-semibold text-[#111A33] transition hover:border-[#3144D3] hover:text-[#3144D3]"
                      >
                        <Phone size={14} aria-hidden="true" />
                        <span>Call</span>
                      </a>
                    )}
                  </div>

                  {/* Pickup & Drop Locations */}
                  <div className="space-y-2 rounded-lg border border-slate-100 bg-slate-50/70 p-3 text-xs">
                    <div className="flex items-start gap-2">
                      <MapPin
                        size={14}
                        aria-hidden="true"
                        className="mt-0.5 shrink-0 text-[#3144D3]"
                      />
                      <div className="min-w-0">
                        <span className="block font-semibold uppercase tracking-wide text-[#3144D3]">
                          Pickup
                        </span>
                        <span className="block break-words text-[13px] font-medium text-[#111A33]">
                          {job.pickup_address}
                        </span>
                      </div>
                    </div>

                    <div className="flex items-start gap-2 border-t border-slate-200/70 pt-2">
                      <MapPin
                        size={14}
                        aria-hidden="true"
                        className="mt-0.5 shrink-0 text-amber-700"
                      />
                      <div className="min-w-0">
                        <span className="block font-semibold uppercase tracking-wide text-amber-700">
                          Drop
                        </span>
                        <span className="block break-words text-[13px] font-medium text-[#111A33]">
                          {job.drop_address}
                        </span>
                      </div>
                    </div>
                  </div>

                  {/* Parcel Info & Instructions */}
                  <div className="flex flex-wrap items-center gap-2 text-xs text-slate-600">
                    <span className="inline-flex items-center gap-1 rounded-md border border-slate-200 bg-white px-2.5 py-1 font-semibold text-[#111A33]">
                      <Package size={13} aria-hidden="true" />
                      <span>{formatFieldLabel(job.category)}</span>
                    </span>
                    <span className="inline-flex items-center rounded-md border border-slate-200 bg-white px-2.5 py-1 font-semibold text-[#111A33]">
                      {Number(job.weight_kg).toFixed(2)} kg
                    </span>
                  </div>

                  {job.instructions && (
                    <div className="rounded-lg border border-amber-200 bg-amber-50/70 px-3 py-2 text-xs text-amber-900">
                      <span className="font-semibold">Instructions: </span>
                      <span className="break-words">{job.instructions}</span>
                    </div>
                  )}

                  {/* Primary Action */}
                  <Button
                    type="button"
                    variant="primary"
                    onClick={() => navigate(`/jobs/${job.id}`)}
                    className="min-h-[44px]! w-full"
                  >
                    <span>View Job Details</span>
                    <ArrowRight size={15} aria-hidden="true" />
                  </Button>
                </article>
              );
            })}
          </div>
        )}
      </div>
    </section>
  );
}

export default DriverDashboard;
