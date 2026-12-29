import {
  AlertTriangle,
  LocateFixed,
  MapPinOff,
  Radio,
  RefreshCw,
} from "lucide-react";

import Button from "../common/Button";
import { formatDateTime } from "../../utils/formatters";

function DriverLocationBanner({ tracking }) {
  if (!tracking) return null;

  const {
    supported,
    isActiveJob,
    trackedOrderNumber,
    permissionState,
    status,
    lastSentAt,
    lastAccuracy,
    lastError,
    isSending,
    sendNow,
  } = tracking;

  const isInsecure =
    typeof window !== "undefined" &&
    window.isSecureContext === false &&
    window.location.hostname !== "localhost" &&
    window.location.hostname !== "127.0.0.1";

  let toneClasses;
  let badgeClasses;
  let badgeLabel;
  let Icon;
  let description;

  if (!supported || (status === "unavailable" && !isActiveJob)) {
    toneClasses = "border-amber-200 bg-amber-50/70 text-amber-900";
    badgeClasses = "bg-amber-100 text-amber-900 border-amber-200";
    badgeLabel = "Unavailable";
    Icon = MapPinOff;
    description =
      "Geolocation is not available in this browser or device. Your job list remains usable.";
  } else if (permissionState === "denied" || status === "denied") {
    toneClasses = "border-red-200 bg-red-50/80 text-red-900";
    badgeClasses = "bg-red-100 text-red-800 border-red-200";
    badgeLabel = "Permission Denied";
    Icon = AlertTriangle;
    description =
      "Location access is required for live delivery tracking. Please allow location permissions in your browser settings.";
  } else if (!isActiveJob) {
    toneClasses = "border-slate-200 bg-slate-50/80 text-slate-700";
    badgeClasses = "bg-slate-100 text-slate-600 border-slate-200";
    badgeLabel = "Not Tracking";
    Icon = LocateFixed;
    description =
      "No active job right now. Location is not collected while you are idle.";
  } else if (status === "active") {
    toneClasses = "border-emerald-200 bg-emerald-50/70 text-emerald-900";
    badgeClasses = "bg-emerald-100 text-emerald-800 border-emerald-200";
    badgeLabel = "Sharing Live";
    Icon = Radio;
    description = `Sending your location every 10 seconds for ${
      trackedOrderNumber || "your active job"
    }.`;
  } else if (status === "error") {
    toneClasses = "border-amber-200 bg-amber-50/75 text-amber-900";
    badgeClasses = "bg-amber-100 text-amber-900 border-amber-200";
    badgeLabel = "Retrying";
    Icon = AlertTriangle;
    description =
      lastError || "Temporary issue sending location. Retrying automatically.";
  } else if (status === "unavailable") {
    toneClasses = "border-amber-200 bg-amber-50/75 text-amber-900";
    badgeClasses = "bg-amber-100 text-amber-900 border-amber-200";
    badgeLabel = "Unavailable";
    Icon = MapPinOff;
    description =
      lastError || "Location signal unavailable. Retrying automatically.";
  } else {
    toneClasses = "border-[#3144D3]/25 bg-[#EEF1FF]/70 text-[#111A33]";
    badgeClasses = "bg-white text-[#3144D3] border-[#3144D3]/30";
    badgeLabel = "Connecting";
    Icon = LocateFixed;
    description = `Preparing live GPS updates for ${
      trackedOrderNumber || "your active job"
    }...`;
  }

  return (
    <section
      aria-label="Live location status"
      className={`rounded-xl border p-3.5 shadow-2xs ${toneClasses}`}
    >
      <div className="flex flex-wrap items-start justify-between gap-2.5">
        <div className="flex min-w-0 items-start gap-2.5">
          <span
            aria-hidden="true"
            className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-white/80 text-current shadow-2xs"
          >
            <Icon size={16} />
          </span>
          <div className="min-w-0 space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-xs font-bold uppercase tracking-wide">
                Live Location Sharing
              </h2>
              <span
                className={`inline-flex items-center rounded-full border px-2 py-0.5 text-[11px] font-semibold ${badgeClasses}`}
              >
                {badgeLabel}
              </span>
            </div>
            <p className="text-xs leading-relaxed opacity-90">{description}</p>
            <div className="flex flex-wrap items-center gap-x-3 gap-y-0.5 text-[11px] opacity-80">
              <span>
                Permission:{" "}
                <strong className="capitalize">{permissionState}</strong>
              </span>
              <span>
                Last update:{" "}
                <strong>
                  {lastSentAt
                    ? formatDateTime(lastSentAt, { includeSeconds: true })
                    : "Not yet sent"}
                </strong>
              </span>
              {lastAccuracy != null && (
                <span>
                  Accuracy: <strong>±{Math.round(lastAccuracy)} m</strong>
                </span>
              )}
            </div>
            {isInsecure && (
              <p className="text-[11px] font-medium text-amber-800">
                Note: Browsers require HTTPS for GPS access outside localhost.
              </p>
            )}
          </div>
        </div>

        {isActiveJob && supported && (
          <Button
            type="button"
            size="small"
            variant="secondary"
            disabled={isSending}
            onClick={sendNow}
            className="min-h-[36px]! shrink-0"
          >
            <RefreshCw
              size={13}
              aria-hidden="true"
              className={isSending ? "animate-spin" : ""}
            />
            <span>{isSending ? "Sending..." : "Update Now"}</span>
          </Button>
        )}
      </div>
    </section>
  );
}

export default DriverLocationBanner;
