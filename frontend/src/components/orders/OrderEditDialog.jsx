import { useCallback, useEffect, useRef, useState } from "react";
import { AlertTriangle, MapPin, RefreshCw, Search } from "lucide-react";

import Dialog from "../common/Dialog";
import Button from "../common/Button";
import { SelectInput, TextArea, TextInput } from "../common/FormField";
import LocationPinMap from "./LocationPinMap";
import {
  getLocationConfig,
  getOrderDetail,
  quoteOrder,
  reverseGeocodeLocation,
  searchLocations,
  updateOrder,
} from "../../api/orders";
import {
  extractApiErrors,
  formatCurrency,
  isValidEmail,
} from "../../utils/formatters";
import { CATEGORY_OPTIONS } from "./orderStatusUtils";

function validateEditForm(form) {
  const errors = {};
  const trimmedName = form.customer_name.trim();
  if (!trimmedName || trimmedName.length < 2 || trimmedName.length > 120) {
    errors.customer_name = "Customer name must be 2 to 120 characters.";
  }

  const cleanedPhone = form.customer_phone.trim();
  if (!cleanedPhone || cleanedPhone.replace(/\D/g, "").length < 7) {
    errors.customer_phone = "Enter a valid customer phone number.";
  }

  const trimmedEmail = form.customer_email.trim();
  if (trimmedEmail && !isValidEmail(trimmedEmail)) {
    errors.customer_email = "Enter a valid email address.";
  }

  if (form.pickup_address.trim().length < 3) {
    errors.pickup_address = "Pickup address must be at least 3 characters.";
  }
  if (
    form.pickup_lat == null ||
    form.pickup_lng == null ||
    !form.pickup_confirmed
  ) {
    errors.pickup_pin =
      "Confirm pickup coordinates by selecting a suggestion or clicking the map.";
  }

  if (form.drop_address.trim().length < 3) {
    errors.drop_address = "Drop address must be at least 3 characters.";
  }
  if (form.drop_lat == null || form.drop_lng == null || !form.drop_confirmed) {
    errors.drop_pin =
      "Confirm drop coordinates by selecting a suggestion or clicking the map.";
  }

  if (!form.category) {
    errors.category = "Select a parcel category.";
  }
  if (form.description.trim().length < 2) {
    errors.description = "Parcel description is required.";
  }

  const numericWeight = Number(form.weight_kg);
  if (
    !String(form.weight_kg).trim() ||
    Number.isNaN(numericWeight) ||
    numericWeight < 0.1 ||
    numericWeight > 1000
  ) {
    errors.weight_kg = "Weight must be between 0.1 kg and 1000 kg.";
  }

  return errors;
}

function buildInitialForm(order) {
  return {
    customer_name: order?.customer_name || "",
    customer_phone: order?.customer_phone || "",
    customer_email: order?.customer_email || "",
    pickup_address: order?.pickup_address || "",
    pickup_lat: order?.pickup_lat != null ? String(order.pickup_lat) : null,
    pickup_lng: order?.pickup_lng != null ? String(order.pickup_lng) : null,
    pickup_confirmed: order?.pickup_lat != null && order?.pickup_lng != null,
    pickup_manual_fallback: false,
    drop_address: order?.drop_address || "",
    drop_lat: order?.drop_lat != null ? String(order.drop_lat) : null,
    drop_lng: order?.drop_lng != null ? String(order.drop_lng) : null,
    drop_confirmed: order?.drop_lat != null && order?.drop_lng != null,
    drop_manual_fallback: false,
    category: order?.category || "parcel",
    description: order?.description || "",
    weight_kg: order?.weight_kg != null ? String(order.weight_kg) : "1.0",
    instructions: order?.instructions || "",
  };
}

function formatCoordSummary(lat, lng) {
  if (lat == null || lng == null || lat === "" || lng === "") {
    return "Not pinned";
  }
  const numLat = Number(lat);
  const numLng = Number(lng);
  if (Number.isNaN(numLat) || Number.isNaN(numLng)) {
    return "Not pinned";
  }
  return `(${numLat.toFixed(4)}, ${numLng.toFixed(4)})`;
}

function OrderEditDialog({ open, order, onClose, onSuccess, onConflictRefresh }) {
  const [activeOrder, setActiveOrder] = useState(order);
  const [form, setForm] = useState(() => buildInitialForm(order));
  const [fieldErrors, setFieldErrors] = useState({});
  const [submitError, setSubmitError] = useState("");
  const [isConflictError, setIsConflictError] = useState(false);
  const [reloadingLatest, setReloadingLatest] = useState(false);
  const [reloadNotice, setReloadNotice] = useState("");
  const [saving, setSaving] = useState(false);

  const [showMap, setShowMap] = useState(false);
  const [activePinTarget, setActivePinTarget] = useState("pickup");
  const [countryCode, setCountryCode] = useState("+91");

  const [pickupSuggestions, setPickupSuggestions] = useState([]);
  const [dropSuggestions, setDropSuggestions] = useState([]);
  const [reverseTarget, setReverseTarget] = useState(null);
  const [quotePreview, setQuotePreview] = useState(null);

  const searchSeqRef = useRef({ pickup: 0, drop: 0 });
  const geocodeSeqRef = useRef({ pickup: 0, drop: 0 });
  const skipSearchNextRef = useRef({ pickup: true, drop: true });

  useEffect(() => {
    if (!open) return undefined;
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
  }, [open]);

  const runSearch = useCallback(async (target, query, setFn) => {
    const seq = ++searchSeqRef.current[target];
    const trimmed = query.trim();
    if (trimmed.length < 2) {
      setFn([]);
      return;
    }
    try {
      const data = await searchLocations(trimmed, 5, "autocomplete");
      if (searchSeqRef.current[target] !== seq) return;
      setFn(
        (data?.suggestions || []).map((item, idx) => ({
          key: item.place_id || `${item.address}-${idx}`,
          address: item.address,
          primaryText: item.primary_text || item.address,
          secondaryText: item.secondary_text || "",
          lat: String(item.lat),
          lng: String(item.lng),
        })),
      );
    } catch {
      if (searchSeqRef.current[target] === seq) setFn([]);
    }
  }, []);

  useEffect(() => {
    if (!open) return undefined;
    if (skipSearchNextRef.current.pickup) {
      skipSearchNextRef.current.pickup = false;
      return undefined;
    }
    const timer = window.setTimeout(() => {
      runSearch("pickup", form.pickup_address, setPickupSuggestions);
    }, 300);
    return () => window.clearTimeout(timer);
  }, [open, form.pickup_address, runSearch]);

  useEffect(() => {
    if (!open) return undefined;
    if (skipSearchNextRef.current.drop) {
      skipSearchNextRef.current.drop = false;
      return undefined;
    }
    const timer = window.setTimeout(() => {
      runSearch("drop", form.drop_address, setDropSuggestions);
    }, 300);
    return () => window.clearTimeout(timer);
  }, [open, form.drop_address, runSearch]);

  const coordsOrWeightChanged = Boolean(
    activeOrder &&
      form.pickup_confirmed &&
      form.drop_confirmed &&
      (String(form.pickup_lat) !== String(activeOrder.pickup_lat) ||
        String(form.pickup_lng) !== String(activeOrder.pickup_lng) ||
        String(form.drop_lat) !== String(activeOrder.drop_lat) ||
        String(form.drop_lng) !== String(activeOrder.drop_lng) ||
        Number(form.weight_kg) !== Number(activeOrder.weight_kg)),
  );

  useEffect(() => {
    if (!open || !coordsOrWeightChanged) return undefined;
    const w = Number(form.weight_kg);
    if (Number.isNaN(w) || w < 0.1 || w > 1000) return undefined;

    let active = true;
    const timer = window.setTimeout(async () => {
      try {
        const res = await quoteOrder({
          pickup_lat: form.pickup_lat,
          pickup_lng: form.pickup_lng,
          drop_lat: form.drop_lat,
          drop_lng: form.drop_lng,
          weight_kg: form.weight_kg,
        });
        if (active) setQuotePreview(res);
      } catch {
        if (active) setQuotePreview(null);
      }
    }, 350);

    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [
    open,
    coordsOrWeightChanged,
    form.pickup_lat,
    form.pickup_lng,
    form.drop_lat,
    form.drop_lng,
    form.weight_kg,
  ]);

  if (!activeOrder) return null;

  const isStillEditable =
    activeOrder.status === "pending" && !activeOrder.archived_at;

  const handleFieldChange = (event) => {
    const { name, value } = event.target;
    setForm((prev) => ({ ...prev, [name]: value }));
    setFieldErrors((prev) => ({ ...prev, [name]: "" }));
    setSubmitError("");
    setIsConflictError(false);
    setReloadNotice("");
  };

  const handleReloadLatest = async () => {
    if (!activeOrder?.id || reloadingLatest || saving) return;
    setReloadingLatest(true);
    setSubmitError("");
    try {
      const latest = await getOrderDetail(activeOrder.id);
      skipSearchNextRef.current = { pickup: true, drop: true };
      setActiveOrder(latest);
      setForm(buildInitialForm(latest));
      setFieldErrors({});
      setPickupSuggestions([]);
      setDropSuggestions([]);
      setQuotePreview(null);
      setIsConflictError(false);
      setReloadNotice(
        latest.status === "pending" && !latest.archived_at
          ? `Loaded latest server version (v${latest.version}). Review the updated values before saving.`
          : `Loaded latest server version (v${latest.version}). This order is now '${latest.status}' and can no longer be edited.`,
      );
    } catch (err) {
      const parsed = extractApiErrors(
        err,
        "Unable to reload the latest order details.",
      );
      setSubmitError(parsed.message);
    } finally {
      setReloadingLatest(false);
    }
  };

  const handleAddressChange = (target, value) => {
    const isPickup = target === "pickup";
    setActivePinTarget(target);
    geocodeSeqRef.current[target] += 1;

    setForm((prev) => {
      const clearCoords = isPickup
        ? prev.pickup_lat != null && !prev.pickup_manual_fallback
        : prev.drop_lat != null && !prev.drop_manual_fallback;
      if (isPickup) {
        return {
          ...prev,
          pickup_address: value,
          ...(clearCoords
            ? { pickup_lat: null, pickup_lng: null, pickup_confirmed: false }
            : {}),
        };
      }
      return {
        ...prev,
        drop_address: value,
        ...(clearCoords
          ? { drop_lat: null, drop_lng: null, drop_confirmed: false }
          : {}),
      };
    });

    setFieldErrors((prev) => ({
      ...prev,
      ...(isPickup
        ? { pickup_address: "", pickup_pin: "" }
        : { drop_address: "", drop_pin: "" }),
    }));
    setSubmitError("");
  };

  const handleSelectSuggestion = (target, item) => {
    const isPickup = target === "pickup";
    skipSearchNextRef.current[target] = true;
    setForm((prev) => ({
      ...prev,
      ...(isPickup
        ? {
            pickup_address: item.address,
            pickup_lat: item.lat,
            pickup_lng: item.lng,
            pickup_confirmed: true,
            pickup_manual_fallback: false,
          }
        : {
            drop_address: item.address,
            drop_lat: item.lat,
            drop_lng: item.lng,
            drop_confirmed: true,
            drop_manual_fallback: false,
          }),
    }));
    if (isPickup) setPickupSuggestions([]);
    else setDropSuggestions([]);
    setFieldErrors((prev) => ({
      ...prev,
      ...(isPickup
        ? { pickup_address: "", pickup_pin: "" }
        : { drop_address: "", drop_pin: "" }),
    }));
  };

  const handleSelectPin = async (target, coords) => {
    const isPickup = target === "pickup";
    const reqId = ++geocodeSeqRef.current[target];
    const latStr = String(coords.lat);
    const lngStr = String(coords.lng);

    skipSearchNextRef.current[target] = true;
    setReverseTarget(target);
    setForm((prev) => ({
      ...prev,
      ...(isPickup
        ? {
            pickup_lat: latStr,
            pickup_lng: lngStr,
            pickup_confirmed: true,
            pickup_manual_fallback: false,
          }
        : {
            drop_lat: latStr,
            drop_lng: lngStr,
            drop_confirmed: true,
            drop_manual_fallback: false,
          }),
    }));

    try {
      const res = await reverseGeocodeLocation(latStr, lngStr);
      if (geocodeSeqRef.current[target] !== reqId) return;
      if (res?.found && res?.address) {
        skipSearchNextRef.current[target] = true;
        setForm((prev) => ({
          ...prev,
          ...(isPickup
            ? { pickup_address: res.address, pickup_manual_fallback: false }
            : { drop_address: res.address, drop_manual_fallback: false }),
        }));
      } else {
        setForm((prev) => ({
          ...prev,
          ...(isPickup
            ? { pickup_manual_fallback: true }
            : { drop_manual_fallback: true }),
        }));
      }
    } catch {
      if (geocodeSeqRef.current[target] === reqId) {
        setForm((prev) => ({
          ...prev,
          ...(isPickup
            ? { pickup_manual_fallback: true }
            : { drop_manual_fallback: true }),
        }));
      }
    } finally {
      if (geocodeSeqRef.current[target] === reqId) {
        setReverseTarget(null);
      }
    }
  };

  const handleSubmit = async (event) => {
    event.preventDefault();
    if (saving || reverseTarget) return;

    const errors = validateEditForm(form);
    if (Object.keys(errors).length > 0) {
      setFieldErrors(errors);
      setSubmitError("Please fix the highlighted fields before saving.");
      return;
    }

    try {
      setSaving(true);
      setSubmitError("");
      setIsConflictError(false);
      setFieldErrors({});

      const payload = {
        customer_name: form.customer_name.trim(),
        customer_phone: form.customer_phone.trim(),
        customer_email: form.customer_email.trim() || null,
        pickup_address: form.pickup_address.trim(),
        pickup_lat: form.pickup_lat,
        pickup_lng: form.pickup_lng,
        drop_address: form.drop_address.trim(),
        drop_lat: form.drop_lat,
        drop_lng: form.drop_lng,
        category: form.category,
        description: form.description.trim(),
        weight_kg: form.weight_kg,
        instructions: form.instructions.trim() || null,
        expected_version: activeOrder.version,
      };

      const updated = await updateOrder(activeOrder.id, payload);
      onSuccess?.(updated);
    } catch (err) {
      const parsed = extractApiErrors(err, "Unable to update order.");
      const conflict = err?.response?.status === 409;
      setIsConflictError(conflict);
      setSubmitError(parsed.message);
      if (Object.keys(parsed.fieldErrors).length > 0) {
        setFieldErrors((prev) => ({ ...prev, ...parsed.fieldErrors }));
      }
    } finally {
      setSaving(false);
    }
  };

  const formId = "edit-order-form";

  return (
    <Dialog
      open={open}
      onClose={saving || reloadingLatest ? undefined : onClose}
      title="Edit Order"
      description={`${activeOrder.number} · Only Pending orders can be edited. Pricing recalculates server-side if distance or weight changes.`}
      size="large"
      closeOnOverlay={!saving && !reloadingLatest}
      footer={
        <>
          <Button
            type="button"
            variant="secondary"
            onClick={onClose}
            disabled={saving || reloadingLatest}
          >
            Cancel
          </Button>
          <Button
            type="submit"
            form={formId}
            loading={saving}
            disabled={
              saving ||
              reloadingLatest ||
              Boolean(reverseTarget) ||
              !isStillEditable
            }
          >
            Save Changes
          </Button>
        </>
      }
    >
      <form id={formId} onSubmit={handleSubmit} noValidate className="space-y-4">
        {reloadNotice && (
          <div
            role="status"
            className="rounded-lg border border-blue-200 bg-blue-50 px-3.5 py-2.5 text-xs font-medium text-[#1E3A8A]"
          >
            {reloadNotice}
          </div>
        )}

        {submitError && (
          <div
            role="alert"
            className={`rounded-lg border px-3.5 py-2.5 text-xs ${
              isConflictError
                ? "border-amber-300 bg-amber-50 text-amber-900"
                : "border-red-200 bg-red-50 font-medium text-red-700"
            }`}
          >
            {isConflictError ? (
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="flex min-w-0 flex-1 items-start gap-2">
                  <AlertTriangle
                    size={16}
                    className="mt-0.5 shrink-0 text-amber-700"
                    aria-hidden="true"
                  />
                  <div className="space-y-0.5">
                    <p className="font-bold">Update Conflict Detected</p>
                    <p className="leading-relaxed">
                      {submitError} Reload the latest server record so your
                      changes do not overwrite another user&apos;s update.
                    </p>
                  </div>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <Button
                    type="button"
                    size="small"
                    variant="primary"
                    loading={reloadingLatest}
                    onClick={handleReloadLatest}
                  >
                    <RefreshCw size={13} aria-hidden="true" />
                    <span>Reload Latest</span>
                  </Button>
                  {typeof onConflictRefresh === "function" && (
                    <Button
                      type="button"
                      size="small"
                      variant="secondary"
                      disabled={reloadingLatest}
                      onClick={onConflictRefresh}
                    >
                      <span>Close &amp; Refresh</span>
                    </Button>
                  )}
                </div>
              </div>
            ) : (
              submitError
            )}
          </div>
        )}

        <div className="grid grid-cols-1 gap-x-4 md:grid-cols-3">
          <TextInput
            name="customer_name"
            label="Customer Name"
            value={form.customer_name}
            onChange={handleFieldChange}
            error={fieldErrors.customer_name}
            maxLength={120}
            required
            disabled={saving}
          />
          <TextInput
            name="customer_phone"
            label="Phone Number"
            type="tel"
            value={form.customer_phone}
            onChange={handleFieldChange}
            error={fieldErrors.customer_phone}
            required
            disabled={saving}
          />
          <TextInput
            name="customer_email"
            label="Customer Email (Optional)"
            type="email"
            value={form.customer_email}
            onChange={handleFieldChange}
            error={fieldErrors.customer_email}
            maxLength={255}
            disabled={saving}
          />
        </div>

        <div className="grid grid-cols-1 gap-x-4 md:grid-cols-2">
          <div className="relative">
            <TextInput
              name="pickup_address"
              label="Pickup Address"
              value={form.pickup_address}
              onChange={(event) =>
                handleAddressChange("pickup", event.target.value)
              }
              error={fieldErrors.pickup_address || fieldErrors.pickup_pin}
              required
              disabled={saving}
            />
            {pickupSuggestions.length > 0 && (
              <ul
                role="listbox"
                aria-label="Pickup address suggestions"
                className="absolute z-[500] -mt-3 max-h-40 w-full overflow-y-auto rounded-lg border border-slate-200 bg-white py-1 shadow-md"
              >
                {pickupSuggestions.map((item) => (
                  <li key={item.key} role="option" aria-selected={false}>
                    <button
                      type="button"
                      onClick={() => handleSelectSuggestion("pickup", item)}
                      className="flex w-full items-start gap-2 px-3 py-1.5 text-left text-xs hover:bg-slate-50"
                    >
                      <Search size={12} className="mt-0.5 shrink-0 text-[#3144D3]" />
                      <span className="truncate">{item.address}</span>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>

          <div className="relative">
            <TextInput
              name="drop_address"
              label="Drop Address"
              value={form.drop_address}
              onChange={(event) =>
                handleAddressChange("drop", event.target.value)
              }
              error={fieldErrors.drop_address || fieldErrors.drop_pin}
              required
              disabled={saving}
            />
            {dropSuggestions.length > 0 && (
              <ul
                role="listbox"
                aria-label="Drop address suggestions"
                className="absolute z-[500] -mt-3 max-h-40 w-full overflow-y-auto rounded-lg border border-slate-200 bg-white py-1 shadow-md"
              >
                {dropSuggestions.map((item) => (
                  <li key={item.key} role="option" aria-selected={false}>
                    <button
                      type="button"
                      onClick={() => handleSelectSuggestion("drop", item)}
                      className="flex w-full items-start gap-2 px-3 py-1.5 text-left text-xs hover:bg-slate-50"
                    >
                      <Search size={12} className="mt-0.5 shrink-0 text-amber-600" />
                      <span className="truncate">{item.address}</span>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-xs">
          <span className="text-slate-600">
            Coordinates: Pickup{" "}
            <span className="font-mono text-[11.5px]">
              {formatCoordSummary(form.pickup_lat, form.pickup_lng)}
            </span>{" "}
            → Drop{" "}
            <span className="font-mono text-[11.5px]">
              {formatCoordSummary(form.drop_lat, form.drop_lng)}
            </span>
          </span>
          <button
            type="button"
            onClick={() => setShowMap((prev) => !prev)}
            className="inline-flex items-center gap-1 font-semibold text-[#3144D3] hover:underline"
          >
            <MapPin size={13} aria-hidden="true" />
            <span>{showMap ? "Hide Map Pin Picker" : "Adjust Pins on Map"}</span>
          </button>
        </div>

        {showMap && (
          <LocationPinMap
            activeTarget={activePinTarget}
            onChangeTarget={setActivePinTarget}
            pickupPin={
              form.pickup_lat != null
                ? { lat: form.pickup_lat, lng: form.pickup_lng }
                : null
            }
            dropPin={
              form.drop_lat != null
                ? { lat: form.drop_lat, lng: form.drop_lng }
                : null
            }
            pickupAddress={form.pickup_address}
            dropAddress={form.drop_address}
            routeGeometry={quotePreview?.route_geometry || null}
            onSelectPin={handleSelectPin}
            countryCode={countryCode}
            reverseGeocodingTarget={reverseTarget}
          />
        )}

        <div className="grid grid-cols-1 gap-x-4 md:grid-cols-2">
          <SelectInput
            name="category"
            label="Parcel Category"
            value={form.category}
            onChange={handleFieldChange}
            options={CATEGORY_OPTIONS}
            error={fieldErrors.category}
            required
            disabled={saving}
          />
          <TextInput
            name="weight_kg"
            label="Weight (kg)"
            type="number"
            step="0.1"
            min="0.1"
            max="1000"
            value={form.weight_kg}
            onChange={handleFieldChange}
            error={fieldErrors.weight_kg}
            required
            disabled={saving}
          />
        </div>

        <div className="grid grid-cols-1 gap-x-4 md:grid-cols-2">
          <TextArea
            name="description"
            label="Parcel Description"
            rows={2}
            value={form.description}
            onChange={handleFieldChange}
            error={fieldErrors.description}
            required
            disabled={saving}
          />
          <TextArea
            name="instructions"
            label="Special Instructions (Optional)"
            rows={2}
            value={form.instructions}
            onChange={handleFieldChange}
            error={fieldErrors.instructions}
            disabled={saving}
          />
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-indigo-100 bg-[#F5F7FC] px-3 py-2 text-xs">
          <span className="text-slate-600">
            {coordsOrWeightChanged && quotePreview
              ? `Updated estimate: ${Number(quotePreview.distance_km).toFixed(2)} km · Subtotal ${formatCurrency(quotePreview.subtotal, quotePreview.currency_code)}`
              : `Current stored subtotal: ${formatCurrency(activeOrder.total)} (${Number(activeOrder.distance_km).toFixed(2)} km)`}
          </span>
          <span className="font-medium text-slate-500">
            Version {activeOrder.version}
          </span>
        </div>
      </form>
    </Dialog>
  );
}

export default OrderEditDialog;
