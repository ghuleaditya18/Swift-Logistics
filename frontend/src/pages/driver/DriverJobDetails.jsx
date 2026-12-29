import { useCallback, useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import {
  AlertTriangle,
  ArrowLeft,
  CheckCircle2,
  MapPin,
  Navigation,
  Package,
  Phone,
  Play,
  RefreshCw,
  RotateCcw,
  ShieldCheck,
  User,
} from "lucide-react";

import Button from "../../components/common/Button";
import Dialog from "../../components/common/Dialog";
import DriverLocationBanner from "../../components/driver/DriverLocationBanner";
import { TextArea } from "../../components/common/FormField";
import ProofOfDeliveryDialog from "../../components/orders/ProofOfDeliveryDialog";
import { useDriverLocationSharing } from "../../hooks/useDriverLocationSharing";
import {
  STATUS_BADGE_STYLES,
  getStatusLabel,
} from "../../components/orders/orderStatusUtils";
import {
  acceptDriverJob,
  deliverDriverJob,
  failDriverJob,
  getDriverJobDetail,
  releaseDriverJob,
  startDriverJob,
} from "../../api/driverJobs";
import { buildMapNavigationUrl, buildTelHref } from "../../utils/driverUtils";
import {
  formatDateTime,
  formatFieldLabel,
  getErrorMessage,
} from "../../utils/formatters";

function formatCoords(lat, lng) {
  if (lat == null || lng == null) return "Not available";
  const numLat = Number(lat);
  const numLng = Number(lng);
  if (Number.isNaN(numLat) || Number.isNaN(numLng)) return "Not available";
  return `${numLat.toFixed(5)}, ${numLng.toFixed(5)}`;
}

function DetailRow({ label, value, mono = false }) {
  return (
    <div className="space-y-0.5">
      <dt className="text-xs font-semibold uppercase tracking-wide text-slate-600">
        {label}
      </dt>
      <dd
        className={`break-words text-sm font-medium text-[#111A33] ${
          mono ? "font-mono text-[13px]" : ""
        }`}
      >
        {value ?? "—"}
      </dd>
    </div>
  );
}

function DriverJobDetails() {
  const { id } = useParams();
  const navigate = useNavigate();

  const [job, setJob] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [actionSuccess, setActionSuccess] = useState("");
  const [actionError, setActionError] = useState("");
  const [actionBusy, setActionBusy] = useState(false);
  const [reloadKey, setReloadKey] = useState(0);

  // Reason modal ("release" | "fail" | null)
  const [reasonModalMode, setReasonModalMode] = useState(null);
  const [reasonText, setReasonText] = useState("");
  const [reasonError, setReasonError] = useState("");

  // Proof of Delivery modal
  const [podOpen, setPodOpen] = useState(false);

  const locationTracking = useDriverLocationSharing({
    activeOrder: job,
    enabled: Boolean(
      job && (job.status === "assigned" || job.status === "in_transit"),
    ),
  });

  const triggerReload = useCallback(() => {
    setLoading(true);
    setError("");
    setReloadKey((prev) => prev + 1);
  }, []);

  useEffect(() => {
    if (!id) return undefined;
    let active = true;

    const loadJob = async () => {
      try {
        const data = await getDriverJobDetail(id);
        if (!active) return;
        setJob(data);
        setError("");
      } catch (err) {
        if (!active) return;
        setJob(null);
        setError(getErrorMessage(err, "Unable to load job details."));
      } finally {
        if (active) setLoading(false);
      }
    };

    loadJob();

    return () => {
      active = false;
    };
  }, [id, reloadKey]);

  const handleAcceptJob = async () => {
    if (!job || actionBusy) return;
    try {
      setActionBusy(true);
      setActionError("");
      setActionSuccess("");
      const updated = await acceptDriverJob(job.id, {
        expected_version: job.version,
      });
      setJob(updated);
      setActionSuccess("Job accepted. Ready to start delivery when picked up.");
    } catch (err) {
      setActionError(getErrorMessage(err, "Unable to accept job."));
    } finally {
      setActionBusy(false);
    }
  };

  const handleStartDelivery = async () => {
    if (!job || actionBusy) return;
    try {
      setActionBusy(true);
      setActionError("");
      setActionSuccess("");
      const updated = await startDriverJob(job.id, {
        expected_version: job.version,
      });
      setJob((prev) => (prev ? { ...prev, ...updated } : updated));
      setActionSuccess("Delivery started. Order is now In transit.");
    } catch (err) {
      setActionError(getErrorMessage(err, "Unable to start delivery."));
    } finally {
      setActionBusy(false);
    }
  };

  const openReasonModal = (mode) => {
    setReasonModalMode(mode);
    setReasonText("");
    setReasonError("");
    setActionError("");
  };

  const closeReasonModal = () => {
    if (actionBusy) return;
    setReasonModalMode(null);
    setReasonText("");
    setReasonError("");
  };

  const handleSubmitReasonAction = async (event) => {
    event.preventDefault();
    if (!job || actionBusy || !reasonModalMode) return;

    const trimmed = reasonText.trim();
    if (!trimmed) {
      setReasonError(
        reasonModalMode === "release"
          ? "Please enter a reason for releasing this job."
          : "Please enter a reason for delivery failure.",
      );
      return;
    }

    try {
      setActionBusy(true);
      setReasonError("");
      setActionError("");
      setActionSuccess("");

      if (reasonModalMode === "release") {
        await releaseDriverJob(job.id, {
          reason: trimmed,
          expected_version: job.version,
        });
        setReasonModalMode(null);
        navigate("/jobs", {
          replace: true,
          state: {
            statusMessage: `Job ${job.number} released back to Pending.`,
          },
        });
      } else {
        const updated = await failDriverJob(job.id, {
          reason: trimmed,
          expected_version: job.version,
        });
        setJob((prev) => (prev ? { ...prev, ...updated } : updated));
        setReasonModalMode(null);
        setActionSuccess(
          `Delivery marked as Failed for ${job.number}.`,
        );
      }
    } catch (err) {
      setReasonError(
        getErrorMessage(
          err,
          reasonModalMode === "release"
            ? "Unable to release job."
            : "Unable to report delivery failure.",
        ),
      );
    } finally {
      setActionBusy(false);
    }
  };

  if (loading && !job) {
    return (
      <div className="page-shell">
        <div
          role="status"
          aria-live="polite"
          className="mx-auto flex w-full max-w-3xl items-center justify-center gap-2.5 rounded-xl border border-slate-200 bg-white py-14 text-sm text-slate-600 shadow-2xs"
        >
          <span className="data-table__spinner" aria-hidden="true" />
          <span>Loading job details...</span>
        </div>
      </div>
    );
  }

  if (error && !job) {
    return (
      <div className="page-shell">
        <div className="mx-auto w-full max-w-3xl space-y-4">
          <Button
            type="button"
            variant="secondary"
            size="small"
            onClick={() => navigate("/jobs")}
          >
            <ArrowLeft size={14} aria-hidden="true" />
            <span>Back to My Jobs</span>
          </Button>

          <section
            role="alert"
            className="space-y-3 rounded-xl border border-red-200 bg-white p-6 text-center shadow-2xs"
          >
            <p className="text-sm font-semibold text-red-700">{error}</p>
            <div className="flex justify-center gap-2">
              <Button type="button" size="small" onClick={triggerReload}>
                <RefreshCw size={14} aria-hidden="true" />
                <span>Retry</span>
              </Button>
              <Button
                type="button"
                size="small"
                variant="secondary"
                onClick={() => navigate("/jobs")}
              >
                Return to My Jobs
              </Button>
            </div>
          </section>
        </div>
      </div>
    );
  }

  if (!job) return null;

  const telHref = buildTelHref(job.customer_phone);
  const pickupNavUrl = buildMapNavigationUrl({
    lat: job.pickup_lat,
    lng: job.pickup_lng,
    address: job.pickup_address,
  });
  const dropNavUrl = buildMapNavigationUrl({
    lat: job.drop_lat,
    lng: job.drop_lng,
    address: job.drop_address,
  });

  const isAssigned = job.status === "assigned";
  const isInTransit = job.status === "in_transit";

  return (
    <section aria-labelledby="driver-job-heading" className="page-shell">
      <div className="mx-auto w-full max-w-3xl space-y-4">
        {/* TOP NAVIGATION BAR */}
        <div className="flex items-center justify-between gap-2">
          <Button
            type="button"
            variant="secondary"
            size="small"
            onClick={() => navigate("/jobs")}
            className="min-h-[40px]!"
          >
            <ArrowLeft size={14} aria-hidden="true" />
            <span>Back to My Jobs</span>
          </Button>

          <Button
            type="button"
            variant="secondary"
            size="small"
            disabled={loading || actionBusy}
            onClick={triggerReload}
            aria-label="Refresh job details"
            className="min-h-[40px]! max-sm:min-w-[40px]! max-sm:px-2.5!"
          >
            <RefreshCw
              size={14}
              aria-hidden="true"
              className={loading ? "animate-spin" : ""}
            />
            <span className="hidden sm:inline">Refresh</span>
          </Button>
        </div>

        {/* ORDER SUMMARY HEADER */}
        <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-2xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h1
                id="driver-job-heading"
                className="font-mono text-base font-bold text-[#111A33] sm:text-lg"
              >
                {job.number}
              </h1>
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
        </section>

        {actionSuccess && (
          <div
            role="status"
            className="rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-xs font-medium text-emerald-800"
          >
            {actionSuccess}
          </div>
        )}

        {actionError && (
          <div
            role="alert"
            className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-xs font-medium text-red-700"
          >
            {actionError}
          </div>
        )}

        {/* LIVE LOCATION SHARING */}
        <DriverLocationBanner tracking={locationTracking} />

        {/* JOB ACTIONS */}
        {(isAssigned || isInTransit) && (
          <section
            aria-label="Job actions"
            className="space-y-2.5 rounded-xl border border-slate-200 bg-white p-4 shadow-2xs"
          >
            <h2 className="text-sm font-bold text-[#111A33]">Job Actions</h2>

            <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
              {isAssigned && !job.accepted_at && (
                <Button
                  type="button"
                  variant="secondary"
                  loading={actionBusy}
                  disabled={actionBusy}
                  onClick={handleAcceptJob}
                  className="min-h-[46px]! w-full"
                >
                  <ShieldCheck size={16} aria-hidden="true" />
                  <span>Accept Job</span>
                </Button>
              )}

              {isAssigned && (
                <Button
                  type="button"
                  variant="primary"
                  loading={actionBusy}
                  disabled={actionBusy}
                  onClick={handleStartDelivery}
                  className="min-h-[46px]! w-full"
                >
                  <Play size={16} aria-hidden="true" />
                  <span>Start Delivery</span>
                </Button>
              )}

              {isAssigned && (
                <Button
                  type="button"
                  variant="secondary"
                  disabled={actionBusy}
                  onClick={() => openReasonModal("release")}
                  className="min-h-[46px]! w-full border-amber-300! text-amber-800! hover:bg-amber-50!"
                >
                  <RotateCcw size={16} aria-hidden="true" />
                  <span>Release Job</span>
                </Button>
              )}

              {isInTransit && (
                <Button
                  type="button"
                  variant="primary"
                  disabled={actionBusy}
                  onClick={() => setPodOpen(true)}
                  className="min-h-[46px]! w-full"
                >
                  <CheckCircle2 size={16} aria-hidden="true" />
                  <span>Mark as Delivered</span>
                </Button>
              )}

              {isInTransit && (
                <Button
                  type="button"
                  variant="danger"
                  disabled={actionBusy}
                  onClick={() => openReasonModal("fail")}
                  className="min-h-[46px]! w-full"
                >
                  <AlertTriangle size={16} aria-hidden="true" />
                  <span>Report Delivery Failure</span>
                </Button>
              )}
            </div>
          </section>
        )}

        {/* CUSTOMER INFORMATION */}
        <section className="space-y-3 rounded-xl border border-slate-200 bg-white p-4 shadow-2xs">
          <div className="flex items-center gap-2 border-b border-slate-100 pb-2.5">
            <User size={16} className="text-[#3144D3]" aria-hidden="true" />
            <h2 className="text-sm font-bold text-[#111A33]">
              Customer Information
            </h2>
          </div>

          <dl className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <DetailRow label="Customer Name" value={job.customer_name} />
            <DetailRow
              label="Customer Phone"
              value={job.customer_phone}
              mono
            />
          </dl>

          {telHref && (
            <a
              href={telHref}
              className="inline-flex min-h-[44px] w-full items-center justify-center gap-2 rounded-lg border border-slate-300 bg-slate-50 px-4 py-2 text-sm font-semibold text-[#111A33] transition hover:border-[#3144D3] hover:text-[#3144D3]"
            >
              <Phone size={16} aria-hidden="true" />
              <span>Call Customer ({job.customer_phone})</span>
            </a>
          )}
        </section>

        {/* PICKUP INFORMATION */}
        <section className="space-y-3 rounded-xl border border-slate-200 bg-white p-4 shadow-2xs">
          <div className="flex items-center gap-2 border-b border-slate-100 pb-2.5">
            <MapPin size={16} className="text-[#3144D3]" aria-hidden="true" />
            <h2 className="text-sm font-bold text-[#111A33]">
              Pickup Information
            </h2>
          </div>

          <dl className="space-y-2.5">
            <DetailRow label="Pickup Address" value={job.pickup_address} />
            <DetailRow
              label="Pickup Coordinates"
              value={formatCoords(job.pickup_lat, job.pickup_lng)}
              mono
            />
          </dl>

          {pickupNavUrl && (
            <a
              href={pickupNavUrl}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex min-h-[44px] w-full items-center justify-center gap-2 rounded-lg border border-[#3144D3]/30 bg-[#EEF1FF] px-4 py-2 text-sm font-semibold text-[#3144D3] transition hover:bg-[#dfe6ff]"
            >
              <Navigation size={16} aria-hidden="true" />
              <span>Navigate to Pickup</span>
            </a>
          )}
        </section>

        {/* DROP INFORMATION */}
        <section className="space-y-3 rounded-xl border border-slate-200 bg-white p-4 shadow-2xs">
          <div className="flex items-center gap-2 border-b border-slate-100 pb-2.5">
            <MapPin size={16} className="text-amber-700" aria-hidden="true" />
            <h2 className="text-sm font-bold text-[#111A33]">
              Drop Information
            </h2>
          </div>

          <dl className="space-y-2.5">
            <DetailRow label="Drop Address" value={job.drop_address} />
            <DetailRow
              label="Drop Coordinates"
              value={formatCoords(job.drop_lat, job.drop_lng)}
              mono
            />
          </dl>

          {dropNavUrl && (
            <a
              href={dropNavUrl}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex min-h-[44px] w-full items-center justify-center gap-2 rounded-lg border border-amber-300 bg-amber-50 px-4 py-2 text-sm font-semibold text-amber-800 transition hover:bg-amber-100"
            >
              <Navigation size={16} aria-hidden="true" />
              <span>Navigate to Drop Location</span>
            </a>
          )}
        </section>

        {/* ORDER INFORMATION */}
        <section className="space-y-3 rounded-xl border border-slate-200 bg-white p-4 shadow-2xs">
          <div className="flex items-center gap-2 border-b border-slate-100 pb-2.5">
            <Package size={16} className="text-[#3144D3]" aria-hidden="true" />
            <h2 className="text-sm font-bold text-[#111A33]">
              Order Information
            </h2>
          </div>

          <dl className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <DetailRow label="Order Number" value={job.number} mono />
            <DetailRow
              label="Order Status"
              value={getStatusLabel(job.status)}
            />
            <DetailRow
              label="Parcel Category"
              value={formatFieldLabel(job.category)}
            />
            <DetailRow
              label="Parcel Weight"
              value={`${Number(job.weight_kg).toFixed(2)} kg`}
            />
            <div className="sm:col-span-2">
              <DetailRow label="Parcel Description" value={job.description} />
            </div>
            <div className="sm:col-span-2">
              <DetailRow
                label="Delivery Instructions"
                value={job.instructions || "None specified"}
              />
            </div>
          </dl>
        </section>
      </div>

      {/* RELEASE / FAIL CONFIRMATION DIALOG */}
      <Dialog
        open={Boolean(reasonModalMode)}
        onClose={closeReasonModal}
        title={
          reasonModalMode === "release"
            ? "Release Assigned Job"
            : "Report Delivery Failure"
        }
        description={`${job.number} · Current status: ${getStatusLabel(job.status)}`}
        size="medium"
        closeOnOverlay={!actionBusy}
        footer={
          <>
            <Button
              type="button"
              variant="secondary"
              disabled={actionBusy}
              onClick={closeReasonModal}
            >
              Cancel
            </Button>
            <Button
              type="submit"
              form="driver-reason-form"
              variant={reasonModalMode === "fail" ? "danger" : "primary"}
              loading={actionBusy}
              disabled={actionBusy}
            >
              {reasonModalMode === "release"
                ? "Confirm Release"
                : "Confirm Failure"}
            </Button>
          </>
        }
      >
        <form
          id="driver-reason-form"
          onSubmit={handleSubmitReasonAction}
          noValidate
          className="space-y-3"
        >
          <p className="text-xs leading-relaxed text-[var(--text-secondary)]">
            {reasonModalMode === "release"
              ? "Releasing this job returns the order to Pending so dispatch can reassign it."
              : "Reporting a delivery failure releases this order from active transit and notifies dispatch."}
          </p>

          <TextArea
            name="reason"
            label={
              reasonModalMode === "release"
                ? "Release Reason"
                : "Failure Reason"
            }
            rows={3}
            value={reasonText}
            onChange={(event) => {
              setReasonText(event.target.value);
              setReasonError("");
            }}
            placeholder={
              reasonModalMode === "release"
                ? "e.g. Vehicle issue or route conflict"
                : "e.g. Customer unavailable after multiple calls"
            }
            error={reasonError}
            maxLength={1000}
            required
            disabled={actionBusy}
          />
        </form>
      </Dialog>

      {/* PROOF OF DELIVERY DIALOG */}
      <ProofOfDeliveryDialog
        key={`driver-pod-${job.id}-${podOpen ? "open" : "closed"}`}
        open={podOpen}
        order={job}
        onClose={() => setPodOpen(false)}
        onSubmitProof={(orderId, formData) =>
          deliverDriverJob(orderId, formData)
        }
        onSuccess={(updated) => {
          setPodOpen(false);
          setJob((prev) => (prev ? { ...prev, ...updated } : updated));
          setActionSuccess(
            `Delivery completed for ${job.number}${
              updated?.invoice_number
                ? ` · Invoice ${updated.invoice_number} generated`
                : ""
            }.`,
          );
        }}
      />
    </section>
  );
}

export default DriverJobDetails;
