import { useRef, useState } from "react";
import {
  AlertCircle,
  AlertTriangle,
  CheckCircle2,
  Download,
  FileSpreadsheet,
  Upload,
} from "lucide-react";

import Dialog from "../common/Dialog";
import Button from "../common/Button";
import { confirmOrdersCsv, previewOrdersCsv } from "../../api/orders";
import { extractApiErrors, formatCurrency } from "../../utils/formatters";

const MAX_CSV_BYTES = 2 * 1024 * 1024;

const SAMPLE_CSV_CONTENT = [
  "customer_name,customer_phone,customer_email,pickup_address,pickup_lat,pickup_lng,drop_address,drop_lat,drop_lng,category,description,weight_kg,instructions",
  "Asha Kulkarni,+919876543210,asha@example.com,FC Road Pune,18.5204000,73.8567000,Baner Road Pune,18.5590000,73.7868000,parcel,Office documents,2.50,Call on arrival",
].join("\n");

function formatFileSize(bytes) {
  if (!Number.isFinite(bytes) || bytes < 1024) return `${bytes || 0} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

const ROW_STATUS_BADGE = {
  valid: "border-emerald-200 bg-emerald-50 text-emerald-700",
  imported: "border-emerald-200 bg-emerald-50 text-emerald-700",
  duplicate: "border-amber-200 bg-amber-50 text-amber-800",
  invalid: "border-red-200 bg-red-50 text-red-700",
  failed: "border-red-200 bg-red-50 text-red-700",
};

const ROW_STATUS_LABEL = {
  valid: "Valid",
  imported: "Imported",
  duplicate: "Duplicate",
  invalid: "Invalid",
  failed: "Failed",
};

function OrderCsvImportDialog({ open, onClose, onImported }) {
  const fileInputRef = useRef(null);

  const [step, setStep] = useState("select"); // "select" | "preview" | "results"
  const [selectedFile, setSelectedFile] = useState(null);
  const [dragActive, setDragActive] = useState(false);
  const [fileError, setFileError] = useState("");
  const [apiError, setApiError] = useState("");

  const [previewing, setPreviewing] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [previewData, setPreviewData] = useState(null);
  const [importResult, setImportResult] = useState(null);

  const busy = previewing || confirming;

  const resetToSelect = () => {
    setStep("select");
    setSelectedFile(null);
    setFileError("");
    setApiError("");
    setPreviewData(null);
    setImportResult(null);
    if (fileInputRef.current) {
      fileInputRef.current.value = "";
    }
  };

  const handleClose = () => {
    if (busy) return;
    resetToSelect();
    onClose?.();
  };

  const validateAndAcceptFile = (file) => {
    setFileError("");
    setApiError("");
    setPreviewData(null);
    setImportResult(null);

    if (!file) {
      setSelectedFile(null);
      return;
    }

    const nameLower = String(file.name || "").toLowerCase();
    if (!nameLower.endsWith(".csv")) {
      setSelectedFile(null);
      setFileError("Only .csv files are accepted.");
      return;
    }

    if (file.size === 0) {
      setSelectedFile(null);
      setFileError("The selected CSV file is empty.");
      return;
    }

    if (file.size > MAX_CSV_BYTES) {
      setSelectedFile(null);
      setFileError("CSV file exceeds the 2 MB maximum upload limit.");
      return;
    }

    setSelectedFile(file);
  };

  const handleFileInputChange = (event) => {
    const file = event.target.files?.[0] || null;
    validateAndAcceptFile(file);
  };

  const handleDrop = (event) => {
    event.preventDefault();
    setDragActive(false);
    if (busy) return;
    const file = event.dataTransfer?.files?.[0] || null;
    validateAndAcceptFile(file);
  };

  const handleDownloadSample = () => {
    if (typeof Blob === "undefined" || typeof URL.createObjectURL !== "function") {
      return;
    }
    const blob = new Blob([SAMPLE_CSV_CONTENT + "\n"], {
      type: "text/csv;charset=utf-8;",
    });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = "swift-orders-template.csv";
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    URL.revokeObjectURL(url);
  };

  const handlePreview = async () => {
    if (!selectedFile || busy) return;
    setPreviewing(true);
    setApiError("");
    try {
      const data = await previewOrdersCsv(selectedFile);
      setPreviewData(data);
      setStep("preview");
    } catch (err) {
      const parsed = extractApiErrors(
        err,
        "Unable to preview CSV file. Check headers and row formatting.",
      );
      setApiError(parsed.message);
    } finally {
      setPreviewing(false);
    }
  };

  const handleConfirm = async () => {
    if (!selectedFile || !previewData || previewData.valid_count === 0 || busy) {
      return;
    }
    setConfirming(true);
    setApiError("");
    try {
      const result = await confirmOrdersCsv(
        selectedFile,
        previewData.checksum,
      );
      setImportResult(result);
      setStep("results");
      onImported?.(result);
    } catch (err) {
      const parsed = extractApiErrors(
        err,
        "Unable to confirm CSV order import.",
      );
      setApiError(parsed.message);
    } finally {
      setConfirming(false);
    }
  };

  const renderFooter = () => {
    if (step === "select") {
      return (
        <>
          <Button
            type="button"
            variant="secondary"
            onClick={handleClose}
            disabled={busy}
          >
            Cancel
          </Button>
          <Button
            type="button"
            loading={previewing}
            disabled={!selectedFile || busy}
            onClick={handlePreview}
          >
            Preview Import
          </Button>
        </>
      );
    }

    if (step === "preview") {
      return (
        <>
          <Button
            type="button"
            variant="secondary"
            onClick={() => {
              setStep("select");
              setApiError("");
            }}
            disabled={busy}
          >
            Back
          </Button>
          <Button
            type="button"
            loading={confirming}
            disabled={
              busy || !previewData || Number(previewData.valid_count || 0) === 0
            }
            onClick={handleConfirm}
          >
            {confirming
              ? "Importing Valid Orders..."
              : `Confirm Import (${previewData?.valid_count || 0})`}
          </Button>
        </>
      );
    }

    return (
      <>
        <Button
          type="button"
          variant="secondary"
          onClick={resetToSelect}
          disabled={busy}
        >
          Import Another File
        </Button>
        <Button type="button" onClick={handleClose}>
          Done
        </Button>
      </>
    );
  };

  return (
    <Dialog
      open={open}
      onClose={busy ? undefined : handleClose}
      title="CSV Order Import"
      description="Upload up to 500 orders per .csv file. Preview validates all rows before creating orders."
      size="large"
      closeOnOverlay={!busy}
      footer={renderFooter()}
    >
      <div className="space-y-4">
        {/* STEP INDICATOR */}
        <div
          aria-label="Import progress steps"
          className="grid grid-cols-3 gap-2 rounded-lg border border-slate-200 bg-slate-50/70 p-2 text-center text-xs font-semibold"
        >
          <span
            className={`rounded-md px-2 py-1 ${
              step === "select"
                ? "bg-[#3144D3] text-white"
                : "text-slate-600"
            }`}
          >
            1. Select CSV
          </span>
          <span
            className={`rounded-md px-2 py-1 ${
              step === "preview"
                ? "bg-[#3144D3] text-white"
                : "text-slate-600"
            }`}
          >
            2. Preview &amp; Validate
          </span>
          <span
            className={`rounded-md px-2 py-1 ${
              step === "results"
                ? "bg-[#3144D3] text-white"
                : "text-slate-600"
            }`}
          >
            3. Import Results
          </span>
        </div>

        {apiError && (
          <div
            role="alert"
            className="flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 px-3.5 py-2.5 text-xs font-medium text-red-700"
          >
            <AlertCircle size={15} className="mt-0.5 shrink-0" aria-hidden="true" />
            <span>{apiError}</span>
          </div>
        )}

        {/* STEP 1: SELECT CSV */}
        {step === "select" && (
          <div className="space-y-4">
            <div
              onDragOver={(e) => {
                e.preventDefault();
                if (!busy) setDragActive(true);
              }}
              onDragLeave={() => setDragActive(false)}
              onDrop={handleDrop}
              className={`rounded-xl border-2 border-dashed p-6 text-center transition ${
                dragActive
                  ? "border-[#3144D3] bg-[#EEF1FF]"
                  : "border-slate-300 bg-slate-50/60"
              }`}
            >
              <Upload
                size={26}
                className="mx-auto mb-2 text-[#3144D3]"
                aria-hidden="true"
              />
              <p className="text-sm font-semibold text-[#111A33]">
                Drag and drop a CSV file here, or browse from your device
              </p>
              <p className="mt-1 text-xs text-slate-500">
                Accepted format: <span className="font-mono">.csv</span> · Max size:
                2 MB · Max rows: 500
              </p>

              <input
                ref={fileInputRef}
                id="orders-csv-file-input"
                type="file"
                accept=".csv,text/csv"
                aria-label="Choose CSV file"
                disabled={busy}
                onChange={handleFileInputChange}
                className="sr-only"
              />

              <div className="mt-4 flex flex-wrap items-center justify-center gap-2">
                <label
                  htmlFor="orders-csv-file-input"
                  className="inline-flex h-9 cursor-pointer items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3.5 text-xs font-semibold text-[#111A33] shadow-2xs transition hover:border-[#3144D3] hover:text-[#3144D3]"
                >
                  <FileSpreadsheet size={14} aria-hidden="true" />
                  <span>Choose CSV File</span>
                </label>

                <Button
                  type="button"
                  size="small"
                  variant="secondary"
                  onClick={handleDownloadSample}
                >
                  <Download size={13} aria-hidden="true" />
                  <span>Sample CSV Template</span>
                </Button>
              </div>
            </div>

            {fileError && (
              <div
                role="alert"
                className="flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 px-3.5 py-2.5 text-xs font-medium text-red-700"
              >
                <AlertCircle size={15} className="mt-0.5 shrink-0" aria-hidden="true" />
                <span>{fileError}</span>
              </div>
            )}

            {selectedFile && (
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-indigo-100 bg-[#EEF1FF]/70 px-3.5 py-2.5 text-xs">
                <div className="flex items-center gap-2 min-w-0">
                  <FileSpreadsheet
                    size={16}
                    className="shrink-0 text-[#3144D3]"
                    aria-hidden="true"
                  />
                  <span className="truncate font-semibold text-[#111A33]">
                    {selectedFile.name}
                  </span>
                </div>
                <span className="font-mono text-[11px] text-slate-600">
                  {formatFileSize(selectedFile.size)}
                </span>
              </div>
            )}

            <div className="rounded-lg border border-slate-200 bg-slate-50/60 p-3 text-xs text-slate-600">
              <p className="font-semibold text-[#111A33]">Required CSV Columns</p>
              <p className="mt-1 font-mono text-[11px] leading-relaxed">
                customer_name, customer_phone, pickup_address, pickup_lat,
                pickup_lng, drop_address, drop_lat, drop_lng, category,
                description, weight_kg
              </p>
              <p className="mt-1 text-[11px] text-slate-500">
                Optional columns: <span className="font-mono">customer_email</span>,{" "}
                <span className="font-mono">instructions</span>
              </p>
            </div>
          </div>
        )}

        {/* STEP 2: PREVIEW */}
        {step === "preview" && previewData && (
          <div className="space-y-3">
            <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-4">
              <div className="rounded-lg border border-slate-200 bg-slate-50/70 p-2.5">
                <p className="text-[11px] font-medium text-slate-500">Total Rows</p>
                <p className="mt-0.5 text-base font-bold text-[#111A33]">
                  {previewData.total_rows}
                </p>
              </div>
              <div className="rounded-lg border border-emerald-200 bg-emerald-50/60 p-2.5">
                <p className="text-[11px] font-medium text-emerald-700">Valid</p>
                <p className="mt-0.5 text-base font-bold text-emerald-700">
                  {previewData.valid_count}
                </p>
              </div>
              <div className="rounded-lg border border-red-200 bg-red-50/60 p-2.5">
                <p className="text-[11px] font-medium text-red-700">Invalid</p>
                <p className="mt-0.5 text-base font-bold text-red-700">
                  {previewData.invalid_count}
                </p>
              </div>
              <div className="rounded-lg border border-amber-200 bg-amber-50/60 p-2.5">
                <p className="text-[11px] font-medium text-amber-800">Duplicates</p>
                <p className="mt-0.5 text-base font-bold text-amber-800">
                  {previewData.duplicate_count}
                </p>
              </div>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-indigo-100 bg-[#F5F7FC] px-3 py-2 text-xs">
              <span className="text-slate-600">
                Estimated Pre-tax Subtotal:{" "}
                <strong className="text-[#111A33]">
                  {formatCurrency(
                    previewData.estimated_subtotal,
                    previewData.currency_code,
                  )}
                </strong>
              </span>
              <span className="text-slate-600">
                Estimated Total (Incl. Tax):{" "}
                <strong className="text-[#3144D3]">
                  {formatCurrency(
                    previewData.estimated_final_total,
                    previewData.currency_code,
                  )}
                </strong>
              </span>
            </div>

            {(previewData.invalid_count > 0 || previewData.duplicate_count > 0) && (
              <div
                role="status"
                className="flex items-start gap-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900"
              >
                <AlertTriangle size={14} className="mt-0.5 shrink-0" aria-hidden="true" />
                <span>
                  {previewData.valid_count > 0
                    ? `Only ${previewData.valid_count} valid row${previewData.valid_count === 1 ? "" : "s"} will be imported. Invalid and duplicate rows will be skipped.`
                    : "No valid non-duplicate rows were found. Fix the highlighted rows and upload again."}
                </span>
              </div>
            )}

            <div className="max-h-72 overflow-auto rounded-lg border border-slate-200">
              <table className="w-full border-collapse text-left text-xs">
                <thead className="sticky top-0 bg-slate-50 text-[11px] font-semibold uppercase tracking-wide text-slate-500">
                  <tr className="border-b border-slate-200">
                    <th className="px-3 py-2">Row</th>
                    <th className="px-3 py-2">Status</th>
                    <th className="px-3 py-2">Customer</th>
                    <th className="px-3 py-2">Category / Weight</th>
                    <th className="px-3 py-2 text-right">Estimate</th>
                    <th className="px-3 py-2">Validation Details</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {previewData.rows.map((row) => (
                    <tr key={row.row_number} className="hover:bg-slate-50/70">
                      <td className="whitespace-nowrap px-3 py-2 font-mono font-semibold text-[#111A33]">
                        Row {row.row_number}
                      </td>
                      <td className="whitespace-nowrap px-3 py-2">
                        <span
                          className={`inline-flex rounded-full border px-2 py-0.5 text-[11px] font-semibold ${
                            ROW_STATUS_BADGE[row.status] ||
                            "border-slate-200 bg-slate-100 text-slate-600"
                          }`}
                        >
                          {ROW_STATUS_LABEL[row.status] || row.status}
                        </span>
                      </td>
                      <td className="px-3 py-2">
                        <p className="font-medium text-[#111A33]">
                          {row.customer_name || "—"}
                        </p>
                        <p className="text-[11px] text-slate-500">
                          {row.customer_phone || "—"}
                        </p>
                      </td>
                      <td className="whitespace-nowrap px-3 py-2 text-slate-600">
                        {row.category || "—"}
                        {row.weight_kg != null
                          ? ` · ${Number(row.weight_kg).toFixed(1)} kg`
                          : ""}
                      </td>
                      <td className="whitespace-nowrap px-3 py-2 text-right font-semibold text-[#111A33]">
                        {row.subtotal != null
                          ? formatCurrency(
                              row.subtotal,
                              row.currency_code || previewData.currency_code,
                            )
                          : "—"}
                      </td>
                      <td className="px-3 py-2 text-[11px] text-slate-600">
                        {row.errors?.length > 0
                          ? row.errors.join(" ")
                          : row.distance_km != null
                            ? `Ready (${Number(row.distance_km).toFixed(2)} km)`
                            : "Ready"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}

        {/* STEP 3: RESULTS */}
        {step === "results" && importResult && (
          <div className="space-y-3">
            <div className="flex items-start gap-2.5 rounded-lg border border-emerald-200 bg-emerald-50 px-3.5 py-3 text-xs text-emerald-900">
              <CheckCircle2
                size={17}
                className="mt-0.5 shrink-0 text-emerald-700"
                aria-hidden="true"
              />
              <div>
                <p className="font-bold">CSV Import Processed</p>
                <p className="mt-0.5">
                  Created {importResult.imported_count} order
                  {importResult.imported_count === 1 ? "" : "s"} cleanly.
                  {importResult.failed_count > 0
                    ? ` ${importResult.failed_count} failed/invalid.`
                    : ""}
                  {importResult.skipped_duplicate_count > 0
                    ? ` ${importResult.skipped_duplicate_count} duplicate skipped.`
                    : ""}
                </p>
              </div>
            </div>

            <div className="grid grid-cols-3 gap-2.5">
              <div className="rounded-lg border border-emerald-200 bg-emerald-50/60 p-2.5">
                <p className="text-[11px] font-medium text-emerald-700">Imported</p>
                <p className="mt-0.5 text-base font-bold text-emerald-700">
                  {importResult.imported_count}
                </p>
              </div>
              <div className="rounded-lg border border-red-200 bg-red-50/60 p-2.5">
                <p className="text-[11px] font-medium text-red-700">Failed / Invalid</p>
                <p className="mt-0.5 text-base font-bold text-red-700">
                  {importResult.failed_count}
                </p>
              </div>
              <div className="rounded-lg border border-amber-200 bg-amber-50/60 p-2.5">
                <p className="text-[11px] font-medium text-amber-800">
                  Skipped Duplicates
                </p>
                <p className="mt-0.5 text-base font-bold text-amber-800">
                  {importResult.skipped_duplicate_count}
                </p>
              </div>
            </div>

            <div className="max-h-64 overflow-auto rounded-lg border border-slate-200">
              <table className="w-full border-collapse text-left text-xs">
                <thead className="sticky top-0 bg-slate-50 text-[11px] font-semibold uppercase tracking-wide text-slate-500">
                  <tr className="border-b border-slate-200">
                    <th className="px-3 py-2">Row</th>
                    <th className="px-3 py-2">Outcome</th>
                    <th className="px-3 py-2">Order</th>
                    <th className="px-3 py-2">Customer</th>
                    <th className="px-3 py-2">Details</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {importResult.row_results.map((res) => (
                    <tr key={res.row_number}>
                      <td className="whitespace-nowrap px-3 py-2 font-mono font-semibold text-[#111A33]">
                        Row {res.row_number}
                      </td>
                      <td className="whitespace-nowrap px-3 py-2">
                        <span
                          className={`inline-flex rounded-full border px-2 py-0.5 text-[11px] font-semibold ${
                            ROW_STATUS_BADGE[res.status] ||
                            "border-slate-200 bg-slate-100 text-slate-600"
                          }`}
                        >
                          {ROW_STATUS_LABEL[res.status] || res.status}
                        </span>
                      </td>
                      <td className="whitespace-nowrap px-3 py-2 font-mono text-[#111A33]">
                        {res.order_number || "—"}
                      </td>
                      <td className="px-3 py-2 text-[#111A33]">
                        {res.customer_name || "—"}
                      </td>
                      <td className="px-3 py-2 text-[11px] text-slate-600">
                        {res.status === "imported" && res.subtotal != null
                          ? `Subtotal ${formatCurrency(res.subtotal, importResult.currency_code)}`
                          : res.errors?.join(" ") || "Skipped"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </div>
    </Dialog>
  );
}

export default OrderCsvImportDialog;
