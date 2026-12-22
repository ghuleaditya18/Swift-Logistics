import { formatFieldLabel } from "../../utils/formatters";

export const STATUS_OPTIONS = [
  { value: "pending", label: "Pending" },
  { value: "assigned", label: "Assigned" },
  { value: "in_transit", label: "In Transit" },
  { value: "delivered", label: "Delivered" },
  { value: "failed", label: "Failed" },
  { value: "cancelled", label: "Cancelled" },
];

export const CATEGORY_OPTIONS = [
  { value: "document", label: "Document" },
  { value: "parcel", label: "Parcel" },
  { value: "fragile", label: "Fragile" },
  { value: "food", label: "Food" },
  { value: "bulk", label: "Bulk" },
];

export const SORT_BY_OPTIONS = [
  { value: "created_at", label: "Creation Date" },
  { value: "number", label: "Order #" },
  { value: "customer_name", label: "Customer Name" },
  { value: "status", label: "Status" },
  { value: "total", label: "Price" },
  { value: "weight_kg", label: "Weight" },
  { value: "distance_km", label: "Distance" },
];

export const STATUS_BADGE_STYLES = {
  pending: "border-amber-200 bg-amber-50 text-amber-800",
  assigned: "border-blue-200 bg-blue-50 text-[#3144D3]",
  in_transit: "border-indigo-200 bg-indigo-50 text-indigo-700",
  delivered: "border-emerald-200 bg-emerald-50 text-emerald-700",
  failed: "border-red-200 bg-red-50 text-red-700",
  cancelled: "border-slate-200 bg-slate-100 text-slate-600",
};

export function getStatusLabel(status) {
  return formatFieldLabel(status || "pending");
}

/**
 * Returns the exact status transitions allowed for an order and role.
 */
export function getAllowedStatusActions(order, role) {
  if (!order || !role || order.archived_at) return [];
  const status = order.status;
  const isStaff = role === "admin" || role === "dispatcher";
  const isAdmin = role === "admin";
  const isDriver = role === "driver";
  const retryCount = Number(order.retry_count || 0);

  const actions = [];

  if (status === "pending") {
    if (isStaff) {
      actions.push({
        key: "assign",
        targetStatus: "assigned",
        label: "Assign Driver",
        title: "Assign Driver to Order",
        description: "Select a verified, available driver to dispatch this order.",
        variant: "primary",
        requiresDriver: true,
        requiresReason: false,
      });
      actions.push({
        key: "cancel",
        targetStatus: "cancelled",
        label: "Cancel",
        title: "Cancel Order",
        description: "Provide a mandatory cancellation reason before cancelling this order.",
        variant: "danger",
        requiresReason: true,
        reasonLabel: "Cancellation Reason",
      });
    }
  } else if (status === "assigned") {
    if (isAdmin || isDriver) {
      actions.push({
        key: "in_transit",
        targetStatus: "in_transit",
        label: "Start Transit",
        title: "Start Order Transit",
        description: "Confirm pickup and mark this order as In Transit.",
        variant: "primary",
        requiresReason: false,
      });
    }
    if (isStaff || isDriver) {
      actions.push({
        key: "unassign",
        targetStatus: "pending",
        label: isDriver ? "Release" : "Unassign",
        title: "Return Order to Pending",
        description: "Release the assigned driver and return this order to Pending.",
        variant: "secondary",
        requiresReason: true,
        reasonLabel: "Reason for Returning to Pending",
      });
    }
    if (isStaff) {
      actions.push({
        key: "cancel",
        targetStatus: "cancelled",
        label: "Cancel",
        title: "Cancel Assigned Order",
        description: "Cancel this order and release the assigned driver back to available.",
        variant: "danger",
        requiresReason: true,
        reasonLabel: "Cancellation Reason",
      });
    }
  } else if (status === "in_transit") {
    if (isAdmin || isDriver) {
      actions.push({
        key: "deliver",
        targetStatus: "delivered",
        label: "Deliver",
        title: "Confirm Delivery & Upload Proof",
        description: "Enter receiver name and upload photo or signature proof to complete delivery.",
        variant: "primary",
        requiresDeliveryProof: true,
      });
      actions.push({
        key: "fail",
        targetStatus: "failed",
        label: "Mark Failed",
        title: "Mark Delivery Failed",
        description: "Record why the delivery attempt failed and release the driver.",
        variant: "danger",
        requiresReason: true,
        reasonLabel: "Failure Reason",
      });
    }
  } else if (status === "failed") {
    if (isStaff && retryCount < 3) {
      actions.push({
        key: "retry",
        targetStatus: "pending",
        label: `Retry (${retryCount}/3)`,
        title: "Re-queue Failed Order",
        description: `Queue this order back to Pending for retry attempt ${retryCount + 1} of 3.`,
        variant: "primary",
        requiresReason: false,
      });
    }
  }

  return actions;
}
