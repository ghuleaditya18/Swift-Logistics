import { useEffect, useState } from "react";
import { Camera, PenTool, Trash2, Upload } from "lucide-react";

import Dialog from "../common/Dialog";
import Button from "../common/Button";
import { TextArea, TextInput } from "../common/FormField";
import SignaturePad from "./SignaturePad";
import {
  validateProofFileMetadata,
  validateProofImageSignature,
} from "../../utils/driverUtils";
import { extractApiErrors, formatFieldLabel } from "../../utils/formatters";

function createSafeObjectUrl(file) {
  if (!file || typeof URL.createObjectURL !== "function") return "";
  try {
    return URL.createObjectURL(file);
  } catch {
    return "";
  }
}

function revokeSafeObjectUrl(url) {
  if (!url || typeof URL.revokeObjectURL !== "function") return;
  try {
    URL.revokeObjectURL(url);
  } catch {
    // Ignore revoke errors in constrained test environments
  }
}

function ProofOfDeliveryDialog({
  open,
  order,
  onClose,
  onSubmitProof,
  onSuccess,
}) {
  const [receiverName, setReceiverName] = useState("");
  const [proofType, setProofType] = useState("photo");
  const [photoFile, setPhotoFile] = useState(null);
  const [photoPreviewUrl, setPhotoPreviewUrl] = useState("");
  const [signatureFile, setSignatureFile] = useState(null);
  const [signaturePreviewUrl, setSignaturePreviewUrl] = useState("");
  const [notes, setNotes] = useState("");

  const [submitting, setSubmitting] = useState(false);
  const [fieldErrors, setFieldErrors] = useState({});
  const [submitError, setSubmitError] = useState("");

  useEffect(() => {
    return () => {
      revokeSafeObjectUrl(photoPreviewUrl);
    };
  }, [photoPreviewUrl]);

  useEffect(() => {
    return () => {
      revokeSafeObjectUrl(signaturePreviewUrl);
    };
  }, [signaturePreviewUrl]);

  if (!order) return null;

  const handlePhotoChange = async (event) => {
    const file = event.target.files?.[0] || null;
    event.target.value = "";

    if (!file) return;

    const metaErr = validateProofFileMetadata(file);
    if (metaErr) {
      setPhotoFile(null);
      setPhotoPreviewUrl("");
      setFieldErrors((prev) => ({ ...prev, proof_file: metaErr }));
      return;
    }

    const sigErr = await validateProofImageSignature(file);
    if (sigErr) {
      setPhotoFile(null);
      setPhotoPreviewUrl("");
      setFieldErrors((prev) => ({ ...prev, proof_file: sigErr }));
      return;
    }

    const url = createSafeObjectUrl(file);
    setPhotoFile(file);
    setPhotoPreviewUrl(url);
    setFieldErrors((prev) => ({ ...prev, proof_file: "" }));
  };

  const handleRemovePhoto = () => {
    setPhotoFile(null);
    setPhotoPreviewUrl("");
    setFieldErrors((prev) => ({ ...prev, proof_file: "" }));
  };

  const handleSaveSignature = (file) => {
    const url = createSafeObjectUrl(file);
    setSignatureFile(file);
    setSignaturePreviewUrl(url);
    setFieldErrors((prev) => ({ ...prev, proof_file: "" }));
  };

  const handleClearSignature = () => {
    setSignatureFile(null);
    setSignaturePreviewUrl("");
  };

  const handleSubmit = async (event) => {
    event.preventDefault();
    if (submitting) return;

    const errors = {};
    const trimmedReceiver = receiverName.trim();
    if (!trimmedReceiver) {
      errors.receiver_name = "Receiver name is required.";
    } else if (trimmedReceiver.length < 2 || trimmedReceiver.length > 120) {
      errors.receiver_name =
        "Receiver name must be between 2 and 120 characters.";
    }

    const activeFile = proofType === "photo" ? photoFile : signatureFile;
    if (!activeFile) {
      errors.proof_file =
        proofType === "photo"
          ? "Upload a delivery photograph (JPEG or PNG, max 5 MB)."
          : "Draw and save the receiver's signature before submitting.";
    }

    if (Object.keys(errors).length > 0) {
      setFieldErrors(errors);
      return;
    }

    try {
      setSubmitting(true);
      setSubmitError("");
      setFieldErrors({});

      const formData = new FormData();
      formData.append("status", "delivered");
      formData.append("receiver_name", trimmedReceiver);
      formData.append("proof_type", proofType);
      formData.append("proof_file", activeFile);
      if (notes.trim()) {
        formData.append("reason", notes.trim());
      }
      if (order.version != null) {
        formData.append("expected_version", String(order.version));
      }

      const updated = await onSubmitProof(order.id, formData);
      onSuccess?.(updated);
    } catch (err) {
      const parsed = extractApiErrors(
        err,
        "Unable to submit delivery proof.",
      );
      setSubmitError(parsed.message);
      if (Object.keys(parsed.fieldErrors).length > 0) {
        setFieldErrors((prev) => ({ ...prev, ...parsed.fieldErrors }));
      }
    } finally {
      setSubmitting(false);
    }
  };

  const formId = "proof-of-delivery-form";

  return (
    <Dialog
      open={open}
      onClose={submitting ? undefined : onClose}
      title="Proof of Delivery"
      description={`${order.number} · Status: ${formatFieldLabel(order.status)}`}
      size="medium"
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
            variant="primary"
            loading={submitting}
            disabled={submitting}
          >
            Confirm Delivery
          </Button>
        </>
      }
    >
      <form id={formId} onSubmit={handleSubmit} noValidate className="space-y-3.5">
        <p className="text-xs leading-relaxed text-[var(--text-secondary)]">
          Enter the receiver&apos;s name and provide either a delivery photograph
          or a drawn signature.
        </p>

        {submitError && (
          <div
            role="alert"
            className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs font-medium text-red-700"
          >
            {submitError}
          </div>
        )}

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

        {/* Proof Method Switch */}
        <div className="space-y-1.5">
          <span className="form-field__label block">
            Proof Method{" "}
            <span className="form-field__required" aria-hidden="true">
              *
            </span>
          </span>
          <div
            role="tablist"
            aria-label="Proof method"
            className="grid grid-cols-2 gap-1.5 rounded-xl border border-[var(--border)] bg-[var(--surface-muted)] p-1"
          >
            <button
              type="button"
              role="tab"
              aria-selected={proofType === "photo"}
              disabled={submitting}
              onClick={() => {
                setProofType("photo");
                setFieldErrors((prev) => ({ ...prev, proof_file: "" }));
              }}
              className={`inline-flex min-h-[38px] items-center justify-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
                proofType === "photo"
                  ? "bg-[var(--surface)] text-[var(--primary)] shadow-2xs ring-1 ring-[var(--border)]"
                  : "text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
              }`}
            >
              <Camera size={14} aria-hidden="true" />
              <span>Delivery Photo</span>
            </button>

            <button
              type="button"
              role="tab"
              aria-selected={proofType === "signature"}
              disabled={submitting}
              onClick={() => {
                setProofType("signature");
                setFieldErrors((prev) => ({ ...prev, proof_file: "" }));
              }}
              className={`inline-flex min-h-[38px] items-center justify-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
                proofType === "signature"
                  ? "bg-[var(--surface)] text-[var(--primary)] shadow-2xs ring-1 ring-[var(--border)]"
                  : "text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
              }`}
            >
              <PenTool size={14} aria-hidden="true" />
              <span>Drawn Signature</span>
            </button>
          </div>
        </div>

        {proofType === "photo" ? (
          <div className="form-field">
            <label htmlFor="pod-photo-input" className="form-field__label">
              Delivery Photograph (JPEG, JPG, PNG · max 5 MB)
              <span className="form-field__required" aria-hidden="true">
                {" "}
                *
              </span>
            </label>

            {photoFile ? (
              <div className="space-y-2.5 rounded-xl border border-slate-200 bg-slate-50/70 p-3">
                {photoPreviewUrl && (
                  <div className="overflow-hidden rounded-lg border border-slate-200 bg-white">
                    <img
                      src={photoPreviewUrl}
                      alt="Selected delivery photograph preview"
                      className="mx-auto max-h-48 w-full object-contain"
                    />
                  </div>
                )}

                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="min-w-0 flex-1 truncate text-xs font-medium text-[#111A33]">
                    {photoFile.name} (
                    {Math.max(1, Math.round(photoFile.size / 1024))} KB)
                  </span>
                  <div className="flex items-center gap-2">
                    <label
                      htmlFor="pod-photo-input"
                      className="inline-flex min-h-[34px] cursor-pointer items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-2.5 py-1 text-xs font-semibold text-[#111A33] hover:bg-slate-50"
                    >
                      <Upload size={13} aria-hidden="true" />
                      <span>Replace</span>
                    </label>
                    <Button
                      type="button"
                      size="small"
                      variant="danger"
                      disabled={submitting}
                      onClick={handleRemovePhoto}
                    >
                      <Trash2 size={13} aria-hidden="true" />
                      <span>Remove</span>
                    </Button>
                  </div>
                </div>
              </div>
            ) : (
              <label
                htmlFor="pod-photo-input"
                className={`flex min-h-[56px] cursor-pointer items-center justify-between gap-2 rounded-xl border border-dashed px-3.5 py-3 text-xs transition ${
                  fieldErrors.proof_file
                    ? "border-red-400 bg-red-50/40"
                    : "border-slate-300 bg-slate-50/70 hover:border-[#3144D3]"
                }`}
              >
                <span className="flex min-w-0 items-center gap-2 text-slate-700">
                  <Upload
                    size={16}
                    className="shrink-0 text-[#3144D3]"
                    aria-hidden="true"
                  />
                  <span>Choose JPEG or PNG image (max 5 MB)</span>
                </span>
                <span className="shrink-0 rounded-md border border-slate-200 bg-white px-2.5 py-1 text-xs font-semibold text-[#111A33]">
                  Browse
                </span>
              </label>
            )}

            <input
              id="pod-photo-input"
              name="proof_file"
              type="file"
              accept="image/jpeg,image/png,.jpg,.jpeg,.png"
              disabled={submitting}
              onChange={handlePhotoChange}
              className="sr-only"
            />

            {fieldErrors.proof_file && (
              <span className="form-field__error" role="alert">
                {fieldErrors.proof_file}
              </span>
            )}
          </div>
        ) : (
          <SignaturePad
            savedBlob={signatureFile}
            savedPreviewUrl={signaturePreviewUrl}
            disabled={submitting}
            error={fieldErrors.proof_file}
            onSaveSignature={handleSaveSignature}
            onClearSignature={handleClearSignature}
          />
        )}

        <TextArea
          name="reason"
          label="Delivery Notes (Optional)"
          rows={2}
          value={notes}
          onChange={(event) => setNotes(event.target.value)}
          placeholder="Optional handover note (e.g. Left at reception desk)..."
          maxLength={1000}
          disabled={submitting}
        />
      </form>
    </Dialog>
  );
}

export default ProofOfDeliveryDialog;
