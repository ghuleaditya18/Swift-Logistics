import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { ArrowRight, MapPin, RefreshCw } from "lucide-react";

import Button from "../../components/common/Button";
import DriverLocationBanner from "../../components/driver/DriverLocationBanner";
import { getDriverJobs } from "../../api/driverJobs";
import { useDriverLocationSharing } from "../../hooks/useDriverLocationSharing";
import { getStatusLabel } from "../../components/orders/orderStatusUtils";
import { getErrorMessage } from "../../utils/formatters";

function DriverLocationPage() {
  const navigate = useNavigate();
  const [jobs, setJobs] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [reloadKey, setReloadKey] = useState(0);

  const refresh = useCallback(() => {
    setLoading(true);
    setError("");
    setReloadKey((prev) => prev + 1);
  }, []);

  useEffect(() => {
    let active = true;
    getDriverJobs()
      .then((data) => {
        if (!active) return;
        setJobs(Array.isArray(data?.items) ? data.items : []);
      })
      .catch((err) => {
        if (!active) return;
        setError(getErrorMessage(err, "Unable to load active job status."));
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [reloadKey]);

  const activeJob =
    jobs.find((job) => job.status === "in_transit") ||
    jobs.find((job) => job.status === "assigned") ||
    null;

  const tracking = useDriverLocationSharing({
    activeOrder: activeJob,
    enabled: !loading,
  });

  return (
    <section aria-labelledby="driver-location-heading" className="page-shell">
      <div className="mx-auto w-full max-w-2xl space-y-4">
        <div className="flex items-center justify-between gap-3">
          <div>
            <h1
              id="driver-location-heading"
              className="text-lg font-bold tracking-tight text-[#111A33] sm:text-xl"
            >
              Location Sharing
            </h1>
            <p className="mt-0.5 text-xs text-slate-600">
              GPS updates are sent every 10 seconds only while you have an active job.
            </p>
          </div>
          <Button
            type="button"
            size="small"
            variant="secondary"
            disabled={loading}
            onClick={refresh}
          >
            <RefreshCw
              size={14}
              aria-hidden="true"
              className={loading ? "animate-spin" : ""}
            />
            <span className="hidden sm:inline">Refresh</span>
          </Button>
        </div>

        {error && (
          <div
            role="alert"
            className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-xs font-medium text-red-700"
          >
            {error}
          </div>
        )}

        <DriverLocationBanner tracking={tracking} />

        {activeJob ? (
          <section className="space-y-3 rounded-xl border border-slate-200 bg-white p-4 shadow-2xs">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <MapPin size={16} className="text-[#3144D3]" aria-hidden="true" />
                <div>
                  <p className="font-mono text-sm font-bold text-[#111A33]">
                    {activeJob.number}
                  </p>
                  <p className="text-xs text-slate-600">
                    Status: {getStatusLabel(activeJob.status)}
                  </p>
                </div>
              </div>
              <Button
                type="button"
                size="small"
                onClick={() => navigate(`/jobs/${activeJob.id}`)}
              >
                <span>Open Job</span>
                <ArrowRight size={14} aria-hidden="true" />
              </Button>
            </div>
            {tracking.lastCoords && (
              <p className="font-mono text-xs text-slate-600">
                Latest sent coordinates: {tracking.lastCoords.lat.toFixed(5)},{" "}
                {tracking.lastCoords.lng.toFixed(5)}
              </p>
            )}
          </section>
        ) : (
          !loading && (
            <section className="rounded-xl border border-dashed border-slate-300 bg-white p-6 text-center text-xs text-slate-600 shadow-2xs">
              You have no active assigned or in-transit job. Location tracking is
              paused to protect your privacy and battery life.
            </section>
          )
        )}
      </div>
    </section>
  );
}

export default DriverLocationPage;
