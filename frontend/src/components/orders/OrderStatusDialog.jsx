import { useEffect, useMemo, useState } from "react";
import { CheckCircle2, Search, ShieldCheck, ShieldAlert, Upload } from "lucide-react";

import Dialog from "../common/Dialog";
import Button from "../common/Button";
import { SelectInput, TextArea, TextInput } from "../common/FormField";
import { getOrderDrivers, updateOrderStatus } from "../../api/orders";
import { extractApiErrors, formatFieldLabel } from "../../utils/formatters";

const PROOF_TYPE_OPTIONS = [
  { value: "photo", label: "Photo Proof" },
  { value: "signature", label: "Signature Proof" },
];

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
  const [driverId, setDriverId] = useState("");
  const [driverSearch, setDriverSearch] = useState("");
  const [reason, setReason] = useState("");
  const [receiverName, setReceiverName] = useState("");
  const [proofType, setProofType] = useState("photo");
  const [proofFile, setProofFile] = useState(null);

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

  if (!order || !action) return null;

  const validate = () => {
    const errors = {};
    if (action.requiresDriver) {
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
    if (action.requiresDeliveryProof) {
      const trimmedReceiver = receiverName.trim();
      if (trimmedReceiver.length < 2 || trimmedReceiver.length > 120) {
        errors.receiver_name =
          "Receiver name must be between 2 and 120 characters.";
      }
      if (!proofType) {
        errors.proof_type = "Select photo or signature proof.";
      }
      if (!proofFile) {
        errors.proof_file = "Upload a photo or signature image file.";
      }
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
      if (action.requiresDeliveryProof) {
        const formData = new FormData();
        formData.append("status", action.targetStatus);
        formData.append("receiver_name", receiverName.trim());
        formData.append("proof_type", proofType);
        formData.append("proof_file", proofFile);
        if (reason.trim()) {
          formData.append("reason", reason.trim());
        }
        if (order.version != null) {
          formData.append("expected_version", String(order.version));
        }
        updated = await updateOrderStatus(order.id, formData);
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
            {action.label}
          </Button>
        </>
      }
    >
      <form id={formId} onSubmit={handleSubmit} noValidate className="space-y-3">
        <p className="text-xs leading-relaxed text-slate-600">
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
                  className="h-8 w-full rounded-lg border border-slate-200 bg-white pl-8 pr-2.5 text-xs text-[#111A33] outline-none focus:border-[#3144D3]"
                />
              </div>
            </div>

            {loadingDrivers ? (
              <div
                role="status"
                className="flex items-center justify-center gap-2 rounded-lg border border-slate-200 bg-slate-50 py-6 text-xs text-slate-600"
              >
                <span className="data-table__spinner" aria-hidden="true" />
                <span>Loading drivers...</span>
              </div>
            ) : filteredDrivers.length === 0 ? (
              <div className="rounded-lg border border-slate-200 bg-slate-50 p-4 text-center text-xs text-slate-500">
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
                        setFieldErrors((prev) => ({ ...prev, driver_id: "" }));
                      }}
                      className={`rounded-xl border p-3 text-left transition focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#3144D3] ${
                        !eligible
                          ? "cursor-not-allowed border-slate-200 bg-slate-100/80 opacity-65"
                          : selected
                            ? "border-[#3144D3] bg-[#EEF1FF]/70 ring-1 ring-[#3144D3]"
                            : "border-slate-200 bg-white hover:border-[#3144D3]/60 hover:bg-slate-50/70"
                      }`}
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div className="min-w-0">
                          <p className="truncate text-[13px] font-semibold text-[#111A33]">
                            {drv.full_name || drv.email}
                          </p>
                          <p className="truncate text-[11.5px] text-slate-500">
                            {drv.email}
                          </p>
                        </div>
                        {selected && (
                          <CheckCircle2
                            size={16}
                            className="shrink-0 text-[#3144D3]"
                            aria-hidden="true"
                          />
                        )}
                      </div>

                      <dl className="mt-2 grid grid-cols-2 gap-x-2 gap-y-1 text-[11px]">
                        <div>
                          <dt className="text-slate-400">Vehicle Type</dt>
                          <dd className="font-medium text-[#111A33]">
                            {formatFieldLabel(drv.vehicle_type)}
                          </dd>
                        </div>
                        <div>
                          <dt className="text-slate-400">Registration</dt>
                          <dd className="font-medium text-[#111A33]">
                            {drv.vehicle_no}
                          </dd>
                        </div>
                        <div>
                          <dt className="text-slate-400">Licence</dt>
                          <dd className="truncate font-mono text-slate-600">
                            {drv.licence_no}
                          </dd>
                        </div>
                        <div>
                          <dt className="text-slate-400">Availability</dt>
                          <dd
                            className={`font-semibold ${
                              eligible ? "text-emerald-700" : "text-amber-700"
                            }`}
                          >
                            {eligible ? "Available" : blockedReason}
                          </dd>
                        </div>
                      </dl>

                      <div className="mt-2 flex items-center justify-between border-t border-slate-200/70 pt-1.5 text-[11px]">
                        <span
                          className={`inline-flex items-center gap-1 font-semibold ${
                            drv.is_verified
                              ? "text-emerald-700"
                              : "text-amber-700"
                          }`}
                        >
                          {drv.is_verified ? (
                            <ShieldCheck size={12} aria-hidden="true" />
                          ) : (
                            <ShieldAlert size={12} aria-hidden="true" />
                          )}
                          {drv.is_verified ? "Verified" : "Unverified"}
                        </span>
                        <span className="text-slate-500">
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

        {action.requiresDeliveryProof && (
          <>
            <TextInput
              name="receiver_name"
              label="Receiver Name"
              value={receiverName}
              onChange={(event) => {
                setReceiverName(event.target.value);
                setFieldErrors((prev) => ({ ...prev, receiver_name: "" }));
              }}
              placeholder="Full name of person receiving parcel"
              error={fieldErrors.receiver_name}
              maxLength={120}
              required
              disabled={submitting}
            />

            <SelectInput
              name="proof_type"
              label="Proof Type"
              value={proofType}
              onChange={(event) => {
                setProofType(event.target.value);
                setFieldErrors((prev) => ({ ...prev, proof_type: "" }));
              }}
              options={PROOF_TYPE_OPTIONS}
              error={fieldErrors.proof_type}
              required
              disabled={submitting}
            />

            <div className="form-field">
              <label
                htmlFor="delivery-proof-file"
                className="form-field__label"
              >
                Proof File (PNG, JPG, WEBP)
                <span className="form-field__required" aria-hidden="true">
                  {" "}
                  *
                </span>
              </label>

              <label
                htmlFor="delivery-proof-file"
                className={`flex cursor-pointer items-center justify-between gap-2 rounded-lg border border-dashed px-3 py-2.5 text-xs transition ${
                  fieldErrors.proof_file
                    ? "border-red-400 bg-red-50/40"
                    : "border-slate-300 bg-slate-50/70 hover:border-[#3144D3]"
                }`}
              >
                <span className="flex min-w-0 items-center gap-2 text-slate-700">
                  <Upload size={15} className="shrink-0 text-[#3144D3]" />
                  <span className="truncate">
                    {proofFile
                      ? `${proofFile.name} (${Math.max(1, Math.round(proofFile.size / 1024))} KB)`
                      : "Choose photo or signature image (max 5 MB)"}
                  </span>
                </span>
                <span className="shrink-0 rounded border border-slate-200 bg-white px-2 py-0.5 text-[11px] font-semibold text-slate-700">
                  Browse
                </span>
              </label>

              <input
                id="delivery-proof-file"
                name="proof_file"
                type="file"
                accept="image/png,image/jpeg,image/webp"
                disabled={submitting}
                onChange={(event) => {
                  const file = event.target.files?.[0] || null;
                  setProofFile(file);
                  setFieldErrors((prev) => ({ ...prev, proof_file: "" }));
                }}
                className="sr-only"
              />

              {fieldErrors.proof_file && (
                <span className="form-field__error" role="alert">
                  {fieldErrors.proof_file}
                </span>
              )}
            </div>
          </>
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
