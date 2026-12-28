import { useEffect, useMemo, useState } from "react";
import {
  CheckCircle2,
  Search,
  ShieldCheck,
  ShieldAlert,
  Sparkles,
  UserCheck,
} from "lucide-react";

import Dialog from "../common/Dialog";
import Button from "../common/Button";
import { TextArea } from "../common/FormField";
import ProofOfDeliveryDialog from "./ProofOfDeliveryDialog";
import {
  assignOrder,
  getOrderDrivers,
  updateOrderStatus,
} from "../../api/orders";
import { extractApiErrors, formatFieldLabel } from "../../utils/formatters";

function getIneligibilityReason(drv) {
  if (drv.is_active === false) return "Inactive account";
  if (!drv.is_verified) return "Unverified driver";
  if (drv.has_active_order) return "Has active order";
  if (drv.status !== "available") {
    return formatFieldLabel(drv.status);
  }
  return "";
}

function OrderStatusDialog({
  open,
  order,
  action,
  onClose,
  onSuccess,
}) {
  const [assignmentMode, setAssignmentMode] = useState("manual");
  const [driverId, setDriverId] = useState("");
  const [driverSearch, setDriverSearch] = useState("");
  const [reason, setReason] = useState("");

  const [drivers, setDrivers] = useState([]);
  const [loadingDrivers, setLoadingDrivers] = useState(
    Boolean(open && action?.requiresDriver),
  );

  const [submitting, setSubmitting] = useState(false);
  const [fieldErrors, setFieldErrors] = useState({});
  const [submitError, setSubmitError] = useState("");

  useEffect(() => {
    if (!open || !action?.requiresDriver) return undefined;

    let active = true;
    const loadDrivers = async () => {
      try {
        const res = await getOrderDrivers({ include_inactive: true });
        if (!active) return;
        setDrivers(res?.items || []);
      } catch (err) {
        if (!active) return;
        const parsed = extractApiErrors(
          err,
          "Unable to load available drivers.",
        );
        setSubmitError(parsed.message);
      } finally {
        if (active) setLoadingDrivers(false);
      }
    };

    loadDrivers();

    return () => {
      active = false;
    };
  }, [open, action?.requiresDriver]);

  const filteredDrivers = useMemo(() => {
    const q = driverSearch.trim().toLowerCase();
    const list = q
      ? drivers.filter((drv) =>
          [drv.full_name, drv.email, drv.vehicle_no, drv.vehicle_type, drv.licence_no]
            .filter(Boolean)
            .some((val) => String(val).toLowerCase().includes(q)),
        )
      : drivers;

    return [...list].sort((a, b) => {
      const aEligible = !getIneligibilityReason(a) ? 0 : 1;
      const bEligible = !getIneligibilityReason(b) ? 0 : 1;
      return aEligible - bEligible;
    });
  }, [drivers, driverSearch]);

  const eligibleDriverCount = useMemo(
    () => drivers.filter((drv) => !getIneligibilityReason(drv)).length,
    [drivers],
  );

  if (!order || !action) return null;

  if (action.requiresDeliveryProof) {
    return (
      <ProofOfDeliveryDialog
        open={open}
        order={order}
        onClose={onClose}
        onSubmitProof={(orderId, formData) =>
          updateOrderStatus(orderId, formData)
        }
        onSuccess={(updated) => onSuccess?.(updated, action)}
      />
    );
  }

  const validate = () => {
    const errors = {};
    if (action.requiresDriver && assignmentMode === "manual") {
      const chosen = drivers.find((drv) => drv.id === driverId);
      if (!driverId || !chosen) {
        errors.driver_id = "Select an available, verified driver.";
      } else if (getIneligibilityReason(chosen)) {
        errors.driver_id = "Selected driver is not eligible for assignment.";
      }
    }
    if (action.requiresReason && !reason.trim()) {
      errors.reason = `${action.reasonLabel || "Reason"} is required.`;
    }
    return errors;
  };

  const handleSubmit = async (event) => {
    event.preventDefault();
    if (submitting) return;

    const errors = validate();
    if (Object.keys(errors).length > 0) {
      setFieldErrors(errors);
      return;
    }

    try {
      setSubmitting(true);
      setSubmitError("");
      setFieldErrors({});

      let updated;
      if (action.requiresDriver) {
        const assignPayload = {
          mode: assignmentMode,
          ...(assignmentMode === "manual" ? { driver_id: driverId } : {}),
          ...(order.version != null ? { expected_version: order.version } : {}),
          ...(reason.trim() ? { reason: reason.trim() } : {}),
        };
        updated = await assignOrder(order.id, assignPayload);
      } else {
        const payload = {
          status: action.targetStatus,
          ...(order.version != null ? { expected_version: order.version } : {}),
          ...(action.requiresDriver ? { driver_id: driverId } : {}),
          ...(reason.trim() ? { reason: reason.trim() } : {}),
        };
        updated = await updateOrderStatus(order.id, payload);
      }

      onSuccess?.(updated, action);
    } catch (err) {
      const parsed = extractApiErrors(
        err,
        "Unable to update order status.",
      );
      setSubmitError(parsed.message);
      if (Object.keys(parsed.fieldErrors).length > 0) {
        setFieldErrors((prev) => ({ ...prev, ...parsed.fieldErrors }));
      }
    } finally {
      setSubmitting(false);
    }
  };

  const formId = "order-status-transition-form";

  return (
    <Dialog
      open={open}
      onClose={submitting ? undefined : onClose}
      title={action.title}
      description={`${order.number} · Current status: ${formatFieldLabel(order.status)}`}
      size={action.requiresDriver ? "large" : "medium"}
      closeOnOverlay={!submitting}
      footer={
        <>
          <Button
            type="button"
            variant="secondary"
            onClick={onClose}
            disabled={submitting}
          >
            Cancel
          </Button>
          <Button
            type="submit"
            form={formId}
            variant={action.variant === "danger" ? "danger" : "primary"}
            loading={submitting}
            disabled={submitting || loadingDrivers}
          >
            {action.requiresDriver && assignmentMode === "automatic"
              ? "Auto-Assign Driver"
              : action.label}
          </Button>
        </>
      }
    >
      <form id={formId} onSubmit={handleSubmit} noValidate className="space-y-3">
        <p className="text-xs leading-relaxed text-[var(--text-secondary)]">
          {action.description}
        </p>

        {submitError && (
          <div
            role="alert"
            className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs font-medium text-red-700"
          >
            {submitError}
          </div>
        )}

        {action.requiresDriver && (
          <div className="space-y-3">
            <div
              role="tablist"
              aria-label="Assignment mode"
              className="grid grid-cols-2 gap-1.5 rounded-xl border border-[var(--border)] bg-[var(--surface-muted)] p-1"
            >
              <button
                type="button"
                role="tab"
                aria-selected={assignmentMode === "manual"}
                disabled={submitting}
                onClick={() => {
                  setAssignmentMode("manual");
                  setSubmitError("");
                  setFieldErrors((prev) => ({ ...prev, driver_id: "" }));
                }}
                className={`inline-flex items-center justify-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
                  assignmentMode === "manual"
                    ? "bg-[var(--surface)] text-[var(--primary)] shadow-2xs ring-1 ring-[var(--border)]"
                    : "text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                }`}
              >
                <UserCheck size={14} aria-hidden="true" />
                <span>Manual Selection</span>
              </button>

              <button
                type="button"
                role="tab"
                aria-selected={assignmentMode === "automatic"}
                disabled={submitting}
                onClick={() => {
                  setAssignmentMode("automatic");
                  setSubmitError("");
                  setFieldErrors((prev) => ({ ...prev, driver_id: "" }));
                }}
                className={`inline-flex items-center justify-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
                  assignmentMode === "automatic"
                    ? "bg-[var(--surface)] text-[var(--primary)] shadow-2xs ring-1 ring-[var(--border)]"
                    : "text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                }`}
              >
                <Sparkles size={14} aria-hidden="true" />
                <span>Auto Assign</span>
              </button>
            </div>

            {assignmentMode === "automatic" ? (
              <div className="space-y-2 rounded-xl border border-[var(--border)] bg-[var(--surface-muted)] p-3.5 text-xs">
                <p className="font-semibold text-[var(--text-primary)]">
                  Automatic Driver Selection
                </p>
                <p className="leading-relaxed text-[var(--text-secondary)]">
                  Assigns the nearest verified, available driver with a location
                  updated within the last 10 minutes. If none have a recent
                  location, the longest-idle eligible driver is selected
                  automatically.
                </p>
                {!loadingDrivers && (
                  <p
                    className={`font-medium ${
                      eligibleDriverCount > 0
                        ? "text-emerald-600"
                        : "text-amber-600"
                    }`}
                  >
                    {eligibleDriverCount > 0
                      ? `${eligibleDriverCount} eligible driver${
                          eligibleDriverCount === 1 ? "" : "s"
                        } currently ready.`
                      : "No eligible available drivers detected right now."}
                  </p>
                )}
              </div>
            ) : (
              <div className="space-y-2.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <label className="form-field__label">
                    Assign Driver{" "}
                    <span className="form-field__required" aria-hidden="true">
                      *
                    </span>
                  </label>

                  <div className="relative w-full sm:w-64">
                    <Search
                      size={13}
                      aria-hidden="true"
                      className="absolute left-2.5 top-1/2 -translate-y-1/2 text-slate-400"
                    />
                    <input
                      type="search"
                      value={driverSearch}
                      onChange={(e) => setDriverSearch(e.target.value)}
                      placeholder="Search driver or vehicle..."
                      aria-label="Search drivers to assign"
                      className="h-8 w-full rounded-lg border border-[var(--border)] bg-[var(--surface)] pl-8 pr-2.5 text-xs text-[var(--text-primary)] outline-none focus:border-[var(--primary)]"
                    />
                  </div>
                </div>

                {loadingDrivers ? (
                  <div
                    role="status"
                    className="flex items-center justify-center gap-2 rounded-lg border border-[var(--border)] bg-[var(--surface-muted)] py-6 text-xs text-[var(--text-secondary)]"
                  >
                    <span className="data-table__spinner" aria-hidden="true" />
                    <span>Loading drivers...</span>
                  </div>
                ) : filteredDrivers.length === 0 ? (
                  <div className="rounded-lg border border-[var(--border)] bg-[var(--surface-muted)] p-4 text-center text-xs text-[var(--text-secondary)]">
                    No verified available drivers match your search.
                  </div>
                ) : (
                  <div
                    role="radiogroup"
                    aria-label="Available drivers"
                    className="grid max-h-64 grid-cols-1 gap-2 overflow-y-auto pr-1 sm:grid-cols-2"
                  >
                    {filteredDrivers.map((drv) => {
                      const blockedReason = getIneligibilityReason(drv);
                      const eligible = !blockedReason;
                      const selected = driverId === drv.id;

                      return (
                        <button
                          key={drv.id}
                          type="button"
                          role="radio"
                          aria-checked={selected}
                          disabled={!eligible || submitting}
                          onClick={() => {
                            if (!eligible) return;
                            setDriverId(drv.id);
                            setFieldErrors((prev) => ({
                              ...prev,
                              driver_id: "",
                            }));
                          }}
                          className={`rounded-xl border p-3 text-left transition focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--primary)] ${
                            !eligible
                              ? "cursor-not-allowed border-[var(--border)] bg-[var(--surface-muted)] opacity-60"
                              : selected
                                ? "border-[var(--primary)] bg-[var(--primary-soft)] ring-1 ring-[var(--primary)]"
                                : "border-[var(--border)] bg-[var(--surface)] hover:border-[var(--primary)]/60 hover:bg-[var(--surface-hover)]"
                          }`}
                        >
                          <div className="flex items-start justify-between gap-2">
                            <div className="min-w-0">
                              <p className="truncate text-[13px] font-semibold text-[var(--text-primary)]">
                                {drv.full_name || drv.email}
                              </p>
                              <p className="truncate text-[11.5px] text-[var(--text-secondary)]">
                                {drv.email}
                              </p>
                            </div>
                            {selected && (
                              <CheckCircle2
                                size={16}
                                className="shrink-0 text-[var(--primary)]"
                                aria-hidden="true"
                              />
                            )}
                          </div>

                          <dl className="mt-2 grid grid-cols-2 gap-x-2 gap-y-1 text-[11px]">
                            <div>
                              <dt className="text-[var(--text-muted)]">
                                Vehicle Type
                              </dt>
                              <dd className="font-medium text-[var(--text-primary)]">
                                {formatFieldLabel(drv.vehicle_type)}
                              </dd>
                            </div>
                            <div>
                              <dt className="text-[var(--text-muted)]">
                                Registration
                              </dt>
                              <dd className="font-medium text-[var(--text-primary)]">
                                {drv.vehicle_no}
                              </dd>
                            </div>
                            <div>
                              <dt className="text-[var(--text-muted)]">
                                Licence
                              </dt>
                              <dd className="truncate font-mono text-[var(--text-secondary)]">
                                {drv.licence_no}
                              </dd>
                            </div>
                            <div>
                              <dt className="text-[var(--text-muted)]">
                                Availability
                              </dt>
                              <dd
                                className={`font-semibold ${
                                  eligible
                                    ? "text-emerald-600"
                                    : "text-amber-600"
                                }`}
                              >
                                {eligible ? "Available" : blockedReason}
                              </dd>
                            </div>
                          </dl>

                          <div className="mt-2 flex items-center justify-between border-t border-[var(--border-subtle)] pt-1.5 text-[11px]">
                            <span
                              className={`inline-flex items-center gap-1 font-semibold ${
                                drv.is_verified
                                  ? "text-emerald-600"
                                  : "text-amber-600"
                              }`}
                            >
                              {drv.is_verified ? (
                                <ShieldCheck size={12} aria-hidden="true" />
                              ) : (
                                <ShieldAlert size={12} aria-hidden="true" />
                              )}
                              {drv.is_verified ? "Verified" : "Unverified"}
                            </span>
                            <span className="text-[var(--text-secondary)]">
                              {formatFieldLabel(drv.status)}
                            </span>
                          </div>
                        </button>
                      );
                    })}
                  </div>
                )}

                {fieldErrors.driver_id && (
                  <span className="form-field__error block" role="alert">
                    {fieldErrors.driver_id}
                  </span>
                )}
              </div>
            )}
          </div>
        )}

        <TextArea
          name="reason"
          label={
            action.requiresReason
              ? action.reasonLabel || "Reason"
              : "Notes (Optional)"
          }
          rows={3}
          value={reason}
          onChange={(event) => {
            setReason(event.target.value);
            setFieldErrors((prev) => ({ ...prev, reason: "" }));
          }}
          placeholder={
            action.requiresReason
              ? "Provide a clear reason..."
              : "Optional handover or dispatch note..."
          }
          error={fieldErrors.reason}
          required={Boolean(action.requiresReason)}
          maxLength={1000}
          disabled={submitting}
        />
      </form>
    </Dialog>
  );
}

export default OrderStatusDialog;
