import { useCallback, useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import {
  Archive,
  ArrowLeft,
  Check,
  Copy,
  CreditCard,
  ExternalLink,
  FileCheck2,
  History,
  MapPin,
  Package,
  Pencil,
  Receipt,
  RefreshCw,
  RotateCcw,
  Truck,
  User,
} from "lucide-react";

import Button from "../../components/common/Button";
import LocationPinMap from "../../components/orders/LocationPinMap";
import OrderArchiveDialog from "../../components/orders/OrderArchiveDialog";
import OrderEditDialog from "../../components/orders/OrderEditDialog";
import OrderStatusDialog from "../../components/orders/OrderStatusDialog";
import OrderTimeline from "../../components/orders/OrderTimeline";
import OrdersToast from "../../components/orders/OrdersToast";
import {
  STATUS_BADGE_STYLES,
  getAllowedStatusActions,
  getStatusLabel,
} from "../../components/orders/orderStatusUtils";
import { getLocationConfig, getOrderDetail, getOrderProofBlob } from "../../api/orders";
import { useAuth } from "../../context/useAuth";
import {
  formatCurrency,
  formatDateTime,
  formatFieldLabel,
  getErrorMessage,
} from "../../utils/formatters";

function InfoRow({ label, value, mono = false }) {
  return (
    <div className="space-y-0.5">
      <dt className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">
        {label}
      </dt>
      <dd
        className={`break-words text-[13px] font-medium text-[#111A33] ${
          mono ? "font-mono text-[12px]" : ""
        }`}
      >
        {value ?? "—"}
      </dd>
    </div>
  );
}

function SectionCard({ icon: Icon, title, badge = null, children }) {
  return (
    <section className="surface-card space-y-4 p-4 sm:p-5">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 pb-3">
        <div className="flex items-center gap-2">
          {Icon && (
            <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-[#EEF1FF] text-[#3144D3]">
              <Icon size={15} aria-hidden="true" />
            </span>
          )}
          <h2 className="text-sm font-bold text-[#111A33]">{title}</h2>
        </div>
        {badge}
      </div>
      {children}
    </section>
  );
}

function formatCoords(lat, lng) {
  if (lat == null || lng == null) return "Not pinned";
  const numLat = Number(lat);
  const numLng = Number(lng);
  if (Number.isNaN(numLat) || Number.isNaN(numLng)) return "Not pinned";
  return `${numLat.toFixed(5)}, ${numLng.toFixed(5)}`;
}

function OrderDetails() {
  const { id } = useParams();
  const navigate = useNavigate();
  const { role } = useAuth();
  const isStaff = role === "admin" || role === "dispatcher";
  const isDriver = role === "driver";
  const listRoute = isDriver ? "/jobs" : "/orders";

  const [order, setOrder] = useState(null);
  const [countryCode, setCountryCode] = useState("+91");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [reloadKey, setReloadKey] = useState(0);
  const [copiedTracking, setCopiedTracking] = useState(false);

  const [toast, setToast] = useState(null);
  const [editOpen, setEditOpen] = useState(false);
  const [proofPreviewUrl, setProofPreviewUrl] = useState("");
  const [proofLoading, setProofLoading] = useState(false);
  const [proofError, setProofError] = useState("");
  const [statusDialog, setStatusDialog] = useState({
    open: false,
    action: null,
  });
  const [archiveDialog, setArchiveDialog] = useState({
    open: false,
    mode: "single",
  });

  const showToast = useCallback((message, tone = "success") => {
    setToast({
      id: Date.now(),
      tone,
      durationMs: 4000,
      dismissLabel: "Dismiss notification",
      message,
    });
  }, []);

  const triggerRefresh = useCallback(() => {
    setLoading(true);
    setError("");
    setReloadKey((k) => k + 1);
  }, []);

  useEffect(() => {
    if (!id) return undefined;
    let active = true;

    const loadOrder = async () => {
      try {
        const data = await getOrderDetail(id);
        if (!active) return;
        setOrder(data);
        setError("");
      } catch (err) {
        if (!active) return;
        setOrder(null);
        setError(getErrorMessage(err, "Unable to load order details."));
      } finally {
        if (active) setLoading(false);
      }
    };

    loadOrder();

    return () => {
      active = false;
    };
  }, [id, reloadKey]);

  useEffect(() => {
    if (!isStaff) return undefined;
    let active = true;
    getLocationConfig()
      .then((cfg) => {
        if (active && cfg?.country_code) {
          setCountryCode(cfg.country_code);
        }
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [isStaff]);

  useEffect(() => {
    return () => {
      if (proofPreviewUrl) {
        try {
          URL.revokeObjectURL(proofPreviewUrl);
        } catch {
          // Ignore revoke errors in constrained environments
        }
      }
    };
  }, [proofPreviewUrl]);

  const handleLoadStaffProof = async () => {
    if (!order?.id || proofLoading || !isStaff) return;
    try {
      setProofLoading(true);
      setProofError("");
      const blob = await getOrderProofBlob(order.id);
      const url = typeof URL.createObjectURL === "function" ? URL.createObjectURL(blob) : "";
      if (!url) {
        setProofError("Unable to render proof image preview.");
        return;
      }
      setProofPreviewUrl((prev) => {
        if (prev) {
          try {
            URL.revokeObjectURL(prev);
          } catch {
            // Ignore revoke errors
          }
        }
        return url;
      });
    } catch (err) {
      setProofError(getErrorMessage(err, "Unable to load proof image."));
    } finally {
      setProofLoading(false);
    }
  };

  const handleCopyTracking = async () => {
    if (!order?.tracking_code || !navigator.clipboard?.writeText) return;
    try {
      await navigator.clipboard.writeText(order.tracking_code);
      setCopiedTracking(true);
      window.setTimeout(() => setCopiedTracking(false), 1800);
    } catch {
      // ignore clipboard errors cleanly
    }
  };

  if (loading && !order) {
    return (
      <div className="page-shell">
        <div
          role="status"
          aria-live="polite"
          className="surface-card flex items-center justify-center gap-2.5 py-14 text-sm text-slate-600"
        >
          <span className="data-table__spinner" aria-hidden="true" />
          <span>Loading order details...</span>
        </div>
      </div>
    );
  }

  if (error && !order) {
    return (
      <div className="page-shell space-y-4">
        <div className="page-toolbar">
          <Button
            type="button"
            variant="secondary"
            size="small"
            onClick={() => navigate(listRoute)}
          >
            <ArrowLeft size={14} aria-hidden="true" />
            <span>{isDriver ? "Back to My Jobs" : "Back to Orders"}</span>
          </Button>
        </div>

        <section role="alert" className="surface-card space-y-3 py-8 text-center">
          <p className="text-sm font-semibold text-red-700">{error}</p>
          <div className="flex justify-center gap-2">
            <Button type="button" size="small" onClick={triggerRefresh}>
              <RefreshCw size={14} aria-hidden="true" />
              <span>Retry</span>
            </Button>
            <Button
              type="button"
              size="small"
              variant="secondary"
              onClick={() => navigate(listRoute)}
            >
              Return to List
            </Button>
          </div>
        </section>
      </div>
    );
  }

  if (!order) return null;

  const isArchived = Boolean(order.archived_at);
  const canEdit = isStaff && !isArchived && order.status === "pending";
  const statusActions = isArchived ? [] : getAllowedStatusActions(order, role);
  const canArchive = isStaff && !isArchived && order.status === "cancelled";
  const canRestore = isStaff && isArchived;

  const pricing = order.pricing || {
    currency_code: "INR",
    distance_km: order.distance_km,
    base_amount: order.base_amount,
    distance_amount: order.distance_amount,
    weight_kg: order.weight_kg,
    weight_amount: order.weight_amount,
    subtotal: order.total,
    tax_rate: order.tax_rate ?? "0.1800",
    tax_amount: order.tax ?? "0.00",
    final_total: order.final_total ?? order.total,
    is_estimate: true,
    pricing_source: "estimated_from_settings",
  };

  const taxPercentLabel = (Number(pricing.tax_rate || 0) * 100).toFixed(2).replace(/\.00$/, "");

  return (
    <div className="page-shell space-y-4">
      {/* TOOLBAR */}
      <div className="page-toolbar">
        <div className="page-toolbar__copy">
          <div className="flex flex-wrap items-center gap-2.5">
            <Button
              type="button"
              variant="secondary"
              size="small"
              onClick={() => navigate(listRoute)}
            >
              <ArrowLeft size={14} aria-hidden="true" />
              <span>{isDriver ? "Back to My Jobs" : "Back to Orders"}</span>
            </Button>
            <span className="font-mono text-sm font-bold text-[#111A33]">
              {order.number}
            </span>
            <span
              className={`inline-flex whitespace-nowrap rounded-full border px-2.5 py-0.5 text-[11.5px] font-semibold ${
                STATUS_BADGE_STYLES[order.status] ||
                "border-slate-200 bg-slate-100 text-slate-600"
              }`}
            >
              {getStatusLabel(order.status)}
            </span>
            {isArchived && (
              <span className="inline-flex items-center gap-1 rounded-full border border-slate-300 bg-slate-100 px-2.5 py-0.5 text-[11px] font-semibold text-slate-700">
                <Archive size={11} aria-hidden="true" />
                Archived
              </span>
            )}
          </div>

        </div>

        <div className="page-toolbar__actions">
          <Button
            type="button"
            variant="secondary"
            size="small"
            disabled={loading}
            onClick={triggerRefresh}
          >
            <RefreshCw
              size={14}
              aria-hidden="true"
              className={loading ? "animate-spin" : ""}
            />
            <span>Refresh</span>
          </Button>

          {canEdit && (
            <Button
              type="button"
              variant="secondary"
              size="small"
              onClick={() => setEditOpen(true)}
            >
              <Pencil size={14} aria-hidden="true" />
              <span>Edit Order</span>
            </Button>
          )}

          {statusActions.map((act) => (
            <Button
              key={act.key}
              type="button"
              size="small"
              variant={act.variant === "danger" ? "danger" : act.variant === "primary" ? "primary" : "secondary"}
              onClick={() => setStatusDialog({ open: true, action: act })}
            >
              {act.label}
            </Button>
          ))}

          {canArchive && (
            <Button
              type="button"
              size="small"
              variant="danger"
              onClick={() => setArchiveDialog({ open: true, mode: "single" })}
            >
              <Archive size={14} aria-hidden="true" />
              <span>Archive Order</span>
            </Button>
          )}

          {canRestore && (
            <Button
              type="button"
              size="small"
              variant="secondary"
              onClick={() => setArchiveDialog({ open: true, mode: "restore" })}
            >
              <RotateCcw size={14} aria-hidden="true" />
              <span>Restore Order</span>
            </Button>
          )}
        </div>
      </div>

      {isArchived && (
        <div
          role="status"
          className="rounded-xl border border-slate-200 bg-slate-50 px-4 py-3 text-xs text-slate-700"
        >
          <span className="font-semibold text-[#111A33]">Archived Record:</span>{" "}
          Archived on {formatDateTime(order.archived_at)}
          {order.archived_by_full_name || order.archived_by_email
            ? ` by ${order.archived_by_full_name || order.archived_by_email}`
            : ""}
          {order.archive_reason ? ` · Reason: ${order.archive_reason}` : ""}
        </div>
      )}

      {/* MAIN GRID: SECTIONS 1-6 LEFT/MAIN + 7 TIMELINE RIGHT */}
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-12">
        <div className="space-y-4 xl:col-span-8">
          {/* 1. ORDER OVERVIEW */}
          <SectionCard
            icon={Package}
            title="Order Overview"
            badge={
              <span className="font-mono text-[11px] font-medium text-slate-500">
                v{order.version}
              </span>
            }
          >
            <dl className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
              <InfoRow label="Order Number" value={order.number} mono />
              <div className="space-y-0.5">
                <dt className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">
                  Tracking Code
                </dt>
                <dd className="flex items-center gap-1.5 font-mono text-[12px] font-medium text-[#111A33]">
                  <span className="truncate">{order.tracking_code}</span>
                  <button
                    type="button"
                    onClick={handleCopyTracking}
                    aria-label="Copy tracking code"
                    title="Copy tracking code"
                    className="inline-flex h-6 w-6 shrink-0 items-center justify-center rounded border border-slate-200 bg-white text-slate-500 hover:text-[#3144D3]"
                  >
                    {copiedTracking ? <Check size={12} /> : <Copy size={12} />}
                  </button>
                  <a
                    href={`/track/${encodeURIComponent(order.tracking_code)}`}
                    target="_blank"
                    rel="noopener noreferrer"
                    aria-label="Open public tracking page"
                    title="Open public tracking page"
                    className="inline-flex h-6 w-6 shrink-0 items-center justify-center rounded border border-slate-200 bg-white text-slate-500 hover:text-[#3144D3]"
                  >
                    <ExternalLink size={12} />
                  </a>
                </dd>
              </div>
              <InfoRow
                label="Parcel Category"
                value={formatFieldLabel(order.category)}
              />
              <InfoRow
                label="Weight"
                value={`${Number(order.weight_kg).toFixed(2)} kg`}
              />
              <InfoRow
                label="Distance"
                value={`${Number(order.distance_km).toFixed(2)} km`}
              />
              <InfoRow
                label="Retry Attempts"
                value={`${order.retry_count ?? 0} / 3`}
              />
              <div className="sm:col-span-2 lg:col-span-3">
                <InfoRow label="Parcel Description" value={order.description} />
              </div>
              <div className="sm:col-span-2 lg:col-span-3">
                <InfoRow
                  label="Special Instructions"
                  value={order.instructions || "None specified"}
                />
              </div>
              {order.failure_reason && (
                <div className="sm:col-span-2 lg:col-span-3">
                  <InfoRow label="Failure Reason" value={order.failure_reason} />
                </div>
              )}
              <InfoRow
                label="Created At"
                value={formatDateTime(order.created_at)}
              />
              <InfoRow
                label="Last Updated"
                value={formatDateTime(order.updated_at)}
              />
              {order.assigned_at && (
                <InfoRow
                  label="Assigned At"
                  value={formatDateTime(order.assigned_at)}
                />
              )}
              {order.picked_up_at && (
                <InfoRow
                  label="Picked Up At"
                  value={formatDateTime(order.picked_up_at)}
                />
              )}
              {order.delivered_at && (
                <InfoRow
                  label="Delivered At"
                  value={formatDateTime(order.delivered_at)}
                />
              )}
            </dl>
          </SectionCard>

          {/* 2. CUSTOMER INFORMATION & 4. DRIVER INFORMATION */}
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
            <SectionCard icon={User} title="Customer Information">
              <dl className="space-y-3">
                <InfoRow label="Customer Name" value={order.customer_name} />
                <InfoRow label="Customer Phone" value={order.customer_phone} mono />
                <InfoRow
                  label="Customer Email"
                  value={order.customer_email || "Not provided"}
                />
              </dl>
            </SectionCard>

            <SectionCard icon={Truck} title="Driver Information">
              {order.driver ? (
                <dl className="space-y-3">
                  <InfoRow
                    label="Assigned Driver"
                    value={order.driver.full_name || order.driver.email}
                  />
                  <InfoRow
                    label="Driver Contact Email"
                    value={order.driver.email}
                  />
                  <InfoRow
                    label="Vehicle"
                    value={`${formatFieldLabel(order.driver.vehicle_type)} · ${order.driver.vehicle_no}`}
                  />
                  <div className="grid grid-cols-2 gap-3">
                    <InfoRow
                      label="Licence Number"
                      value={order.driver.licence_no}
                      mono
                    />
                    <InfoRow
                      label="Driver Status"
                      value={`${formatFieldLabel(order.driver.status)} (${order.driver.is_verified ? "Verified" : "Unverified"})`}
                    />
                  </div>
                </dl>
              ) : (
                <div className="rounded-lg border border-dashed border-slate-200 bg-slate-50/70 px-4 py-6 text-center text-xs text-slate-500">
                  No driver is currently assigned to this order.
                </div>
              )}
            </SectionCard>
          </div>

          {/* 3. PICKUP AND DROP INFORMATION + ROUTE MAP */}
          <SectionCard icon={MapPin} title="Pickup and Drop Information">
            <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
              <div className="rounded-lg border border-slate-200 bg-slate-50/60 p-3.5">
                <p className="text-[11px] font-bold uppercase tracking-wide text-[#3144D3]">
                  Pickup Location
                </p>
                <p className="mt-1 text-[13px] font-medium text-[#111A33]">
                  {order.pickup_address}
                </p>
                <p className="mt-1 font-mono text-[11px] text-slate-500">
                  {formatCoords(order.pickup_lat, order.pickup_lng)}
                </p>
              </div>

              <div className="rounded-lg border border-slate-200 bg-slate-50/60 p-3.5">
                <p className="text-[11px] font-bold uppercase tracking-wide text-amber-700">
                  Drop Location
                </p>
                <p className="mt-1 text-[13px] font-medium text-[#111A33]">
                  {order.drop_address}
                </p>
                <p className="mt-1 font-mono text-[11px] text-slate-500">
                  {formatCoords(order.drop_lat, order.drop_lng)}
                </p>
              </div>
            </div>

            <LocationPinMap
              readOnly
              pickupPin={{ lat: order.pickup_lat, lng: order.pickup_lng }}
              dropPin={{ lat: order.drop_lat, lng: order.drop_lng }}
              pickupAddress={order.pickup_address}
              dropAddress={order.drop_address}
              countryCode={countryCode}
            />
          </SectionCard>

          {/* 5. PRICING BREAKDOWN & 6. DELIVERY PROOF & INVOICE */}
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
            <SectionCard
              icon={CreditCard}
              title="Pricing Breakdown"
              badge={
                <span
                  className={`inline-flex rounded-full border px-2 py-0.5 text-[11px] font-semibold ${
                    pricing.is_estimate
                      ? "border-amber-200 bg-amber-50 text-amber-700"
                      : "border-emerald-200 bg-emerald-50 text-emerald-700"
                  }`}
                >
                  {pricing.is_estimate ? "Tax Estimated" : "Invoiced"}
                </span>
              }
            >
              <dl className="space-y-2 text-[13px]">
                <div className="flex items-center justify-between gap-2">
                  <dt className="text-slate-600">Base Amount</dt>
                  <dd className="font-medium text-[#111A33]">
                    {formatCurrency(pricing.base_amount, pricing.currency_code)}
                  </dd>
                </div>
                <div className="flex items-center justify-between gap-2">
                  <dt className="text-slate-600">
                    Distance Charge ({Number(pricing.distance_km).toFixed(2)} km)
                  </dt>
                  <dd className="font-medium text-[#111A33]">
                    {formatCurrency(pricing.distance_amount, pricing.currency_code)}
                  </dd>
                </div>
                <div className="flex items-center justify-between gap-2">
                  <dt className="text-slate-600">
                    Extra Weight Charge ({Number(pricing.weight_kg).toFixed(2)} kg)
                  </dt>
                  <dd className="font-medium text-[#111A33]">
                    {formatCurrency(pricing.weight_amount, pricing.currency_code)}
                  </dd>
                </div>
                <div className="flex items-center justify-between gap-2 border-t border-slate-100 pt-2">
                  <dt className="font-semibold text-[#111A33]">
                    Subtotal (Pre-tax)
                  </dt>
                  <dd className="font-semibold text-[#111A33]">
                    {formatCurrency(pricing.subtotal, pricing.currency_code)}
                  </dd>
                </div>
                <div className="flex items-center justify-between gap-2">
                  <dt className="text-slate-600">
                    {pricing.is_estimate
                      ? `Estimated Tax (${taxPercentLabel}%)`
                      : `Tax (${taxPercentLabel}%)`}
                  </dt>
                  <dd className="font-medium text-[#111A33]">
                    {formatCurrency(pricing.tax_amount, pricing.currency_code)}
                  </dd>
                </div>
                <div className="flex items-center justify-between gap-2 border-t border-slate-200 pt-2.5 text-sm">
                  <dt className="font-bold text-[#111A33]">
                    {pricing.is_estimate ? "Estimated Final Total" : "Final Total"}
                  </dt>
                  <dd className="font-bold text-[#3144D3]">
                    {formatCurrency(pricing.final_total, pricing.currency_code)}
                  </dd>
                </div>
              </dl>
              <p className="text-[11px] leading-relaxed text-slate-500">
                {pricing.is_estimate
                  ? "Order total stored is the pre-tax subtotal. Tax and final total are estimated using current Settings until an invoice is generated."
                  : "Amounts reflect the persisted historical invoice generated upon delivery."}
              </p>
            </SectionCard>

            <SectionCard icon={FileCheck2} title="Delivery Proof and Invoice">
              <div className="space-y-4">
                <div className="space-y-2">
                  <h3 className="text-xs font-bold uppercase tracking-wide text-slate-500">
                    Proof of Delivery
                  </h3>
                  {order.proof ? (
                    <div className="space-y-2.5">
                      <dl className="grid grid-cols-2 gap-2.5 rounded-lg border border-slate-200 bg-slate-50/60 p-3">
                        <InfoRow
                          label="Receiver Name"
                          value={order.proof.receiver_name}
                        />
                        <InfoRow
                          label="Proof Type"
                          value={formatFieldLabel(order.proof.proof_type)}
                        />
                        <InfoRow
                          label="Delivered At"
                          value={formatDateTime(order.proof.delivered_at)}
                        />
                        <InfoRow
                          label="Proof File"
                          value={
                            order.proof.has_file
                              ? `Uploaded (${(order.proof.file_extension || "image").toUpperCase()})`
                              : "Recorded"
                          }
                        />
                      </dl>

                      {isStaff && order.proof.has_file && (
                        <div className="space-y-2">
                          {proofPreviewUrl ? (
                            <div className="overflow-hidden rounded-lg border border-slate-200 bg-white p-2">
                              <img
                                src={proofPreviewUrl}
                                alt={`Proof of delivery for ${order.number}`}
                                className="mx-auto max-h-56 w-full object-contain"
                              />
                            </div>
                          ) : (
                            <Button
                              type="button"
                              size="small"
                              variant="secondary"
                              loading={proofLoading}
                              disabled={proofLoading}
                              onClick={handleLoadStaffProof}
                            >
                              <span>View Proof Image</span>
                            </Button>
                          )}
                          {proofError && (
                            <p role="alert" className="text-xs text-red-600">
                              {proofError}
                            </p>
                          )}
                        </div>
                      )}
                    </div>
                  ) : (
                    <p className="rounded-lg border border-dashed border-slate-200 bg-slate-50/60 px-3 py-3 text-xs text-slate-500">
                      Delivery proof will appear once the order is marked Delivered.
                    </p>
                  )}
                </div>

                <div className="space-y-2">
                  <h3 className="inline-flex items-center gap-1.5 text-xs font-bold uppercase tracking-wide text-slate-500">
                    <Receipt size={12} aria-hidden="true" />
                    <span>Invoice</span>
                  </h3>
                  {order.invoice ? (
                    <dl className="grid grid-cols-2 gap-2.5 rounded-lg border border-slate-200 bg-slate-50/60 p-3">
                      <InfoRow
                        label="Invoice Number"
                        value={order.invoice.number}
                        mono
                      />
                      <InfoRow
                        label="Invoice Date"
                        value={formatDateTime(order.invoice.created_at)}
                      />
                      <InfoRow
                        label="Invoice Total"
                        value={formatCurrency(
                          order.invoice.total,
                          pricing.currency_code,
                        )}
                      />
                      <InfoRow
                        label="Payment Status"
                        value={
                          order.invoice.paid_at
                            ? `Paid (${order.invoice.method || "Recorded"})`
                            : "Unpaid"
                        }
                      />
                    </dl>
                  ) : (
                    <p className="rounded-lg border border-dashed border-slate-200 bg-slate-50/60 px-3 py-3 text-xs text-slate-500">
                      Invoice will be generated upon delivery.
                    </p>
                  )}
                </div>
              </div>
            </SectionCard>
          </div>
        </div>

        {/* 7. ORDER HISTORY TIMELINE */}
        <div className="xl:col-span-4">
          <SectionCard
            icon={History}
            title="Order History Timeline"
            badge={
              <span className="text-[11px] font-medium text-slate-500">
                {(order.events || []).length} event
                {(order.events || []).length === 1 ? "" : "s"}
              </span>
            }
          >
            <OrderTimeline events={order.events || []} />
          </SectionCard>
        </div>
      </div>

      {/* CONTEXT-AWARE DIALOGS */}
      <OrderEditDialog
        key={editOpen && order?.id ? `detail-edit-${order.id}-${order.version}` : "detail-edit-closed"}
        open={editOpen}
        order={order}
        onClose={() => setEditOpen(false)}
        onSuccess={(updated) => {
          setEditOpen(false);
          showToast(
            `Order ${updated.number} updated (Subtotal: ${formatCurrency(updated.total)}).`,
          );
          triggerRefresh();
        }}
        onConflictRefresh={() => {
          setEditOpen(false);
          triggerRefresh();
        }}
      />

      <OrderStatusDialog
        key={`detail-status-${order?.id}-${statusDialog.action?.key || "none"}`}
        open={statusDialog.open}
        order={order}
        action={statusDialog.action}
        onClose={() => setStatusDialog({ open: false, action: null })}
        onSuccess={(updated) => {
          setStatusDialog({ open: false, action: null });
          const driverLabel =
            updated?.driver_full_name || updated?.driver_email;
          const assignNote =
            updated?.status === "assigned" && driverLabel
              ? ` · Assigned to ${driverLabel}`
              : "";
          const invNote = updated?.invoice_number
            ? ` · Invoice ${updated.invoice_number} generated`
            : "";
          showToast(
            `Order ${updated.number} updated to ${getStatusLabel(updated.status)}${assignNote}${invNote}.`,
          );
          triggerRefresh();
        }}
      />

      <OrderArchiveDialog
        key={`detail-archive-${archiveDialog.mode}-${order?.id}`}
        open={archiveDialog.open}
        mode={archiveDialog.mode}
        order={order}
        selectedOrders={[]}
        onClose={() => setArchiveDialog({ open: false, mode: "single" })}
        onSuccess={({ mode }) => {
          setArchiveDialog({ open: false, mode: "single" });
          showToast(
            mode === "restore"
              ? `Order ${order.number} restored to Active Orders.`
              : `Order ${order.number} moved to Archived Orders.`,
          );
          triggerRefresh();
        }}
      />

      {toast && (
        <OrdersToast
          key={`detail-toast-${toast.id}`}
          toast={toast}
          onDismiss={() => setToast(null)}
        />
      )}
    </div>
  );
}

export default OrderDetails;
