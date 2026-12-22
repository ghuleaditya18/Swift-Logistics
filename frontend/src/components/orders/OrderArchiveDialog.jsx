import { useState } from "react";
import { AlertTriangle, RotateCcw } from "lucide-react";

import Dialog from "../common/Dialog";
import Button from "../common/Button";
import { TextArea } from "../common/FormField";
import {
  archiveOrder,
  bulkArchiveOrders,
  restoreOrder,
} from "../../api/orders";
import { extractApiErrors } from "../../utils/formatters";

function OrderArchiveDialog({
  open,
  mode = "single", // "single" | "bulk" | "restore"
  order = null,
  selectedOrders = [],
  onClose,
  onSuccess,
}) {
  const [archiveReason, setArchiveReason] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");

  if (!open) return null;
  if ((mode === "single" || mode === "restore") && !order) return null;
  if (mode === "bulk" && selectedOrders.length === 0) return null;

  const isRestore = mode === "restore";
  const isBulk = mode === "bulk";

  const title = isRestore
    ? "Restore Archived Order"
    : isBulk
      ? `Archive ${selectedOrders.length} Cancelled Order${selectedOrders.length === 1 ? "" : "s"}`
      : "Archive Cancelled Order";

  const description = isRestore
    ? `${order.number} · Returns this order to the active Orders list as Cancelled.`
    : isBulk
      ? `${selectedOrders.length} cancelled order${selectedOrders.length === 1 ? "" : "s"} selected for archival.`
      : `${order.number} · Cancelled orders can be safely archived without losing history.`;

  const handleConfirm = async (event) => {
    event.preventDefault();
    if (submitting) return;

    try {
      setSubmitting(true);
      setError("");

      if (isRestore) {
        const restored = await restoreOrder(order.id);
        onSuccess?.({ mode: "restore", order: restored });
      } else if (isBulk) {
        const res = await bulkArchiveOrders({
          order_ids: selectedOrders.map((item) => item.id),
          archive_reason: archiveReason.trim() || null,
        });
        onSuccess?.({ mode: "bulk", result: res });
      } else {
        const archived = await archiveOrder(order.id, {
          archive_reason: archiveReason.trim() || null,
        });
        onSuccess?.({ mode: "single", order: archived });
      }
    } catch (err) {
      const parsed = extractApiErrors(
        err,
        isRestore
          ? "Unable to restore order."
          : "Unable to archive selected order(s).",
      );
      setError(parsed.message);
    } finally {
      setSubmitting(false);
    }
  };

  const formId = "order-archive-form";

  return (
    <Dialog
      open={open}
      onClose={submitting ? undefined : onClose}
      title={title}
      description={description}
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
            variant={isRestore ? "primary" : "danger"}
            loading={submitting}
            disabled={submitting}
          >
            {isRestore
              ? "Restore Order"
              : isBulk
                ? "Archive Selected"
                : "Archive Order"}
          </Button>
        </>
      }
    >
      <form id={formId} onSubmit={handleConfirm} noValidate className="space-y-3">
        {error && (
          <div
            role="alert"
            className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs font-medium text-red-700"
          >
            {error}
          </div>
        )}

        {isRestore ? (
          <div className="flex items-start gap-2.5 rounded-lg border border-blue-200 bg-blue-50/70 p-3 text-xs text-[#111A33]">
            <RotateCcw
              size={16}
              className="mt-0.5 shrink-0 text-[#3144D3]"
              aria-hidden="true"
            />
            <div className="space-y-1">
              <p className="font-semibold">
                This order will return to the active Orders listing.
              </p>
              <p className="text-slate-600">
                Its Cancelled status, cancellation reason, audit records, and
                full event history remain preserved. Restoring does not reopen
                delivery.
              </p>
            </div>
          </div>
        ) : (
          <div className="flex items-start gap-2.5 rounded-lg border border-amber-200 bg-amber-50/80 p-3 text-xs text-[#111A33]">
            <AlertTriangle
              size={16}
              className="mt-0.5 shrink-0 text-amber-700"
              aria-hidden="true"
            />
            <ul className="list-disc space-y-1 pl-4 text-slate-700">
              <li>
                {isBulk
                  ? "Selected orders will disappear from the active Orders list."
                  : "This order will disappear from the active Orders list."}
              </li>
              <li>
                The database record will be retained in PostgreSQL (soft archive).
              </li>
              <li>
                Cancellation reason, audit log, and status history will remain
                available under <strong>Archived Orders</strong>.
              </li>
            </ul>
          </div>
        )}

        {!isRestore && (
          <TextArea
            name="archive_reason"
            label="Archive Note (Optional)"
            rows={2}
            value={archiveReason}
            onChange={(event) => setArchiveReason(event.target.value)}
            placeholder="Optional note for audit trail..."
            maxLength={1000}
            disabled={submitting}
          />
        )}
      </form>
    </Dialog>
  );
}

export default OrderArchiveDialog;
