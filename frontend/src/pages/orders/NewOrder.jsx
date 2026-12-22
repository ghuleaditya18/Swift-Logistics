import { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  User,
  MapPin,
  Package,
  Calculator,
  ArrowLeft,
  Save,
  Info,
  Search,
  CheckCircle2,
  LocateFixed,
  AlertCircle,
  Clock,
} from "lucide-react";

import Button from "../../components/common/Button";
import {
  TextInput,
  SelectInput,
  TextArea,
} from "../../components/common/FormField";
import LocationPinMap from "../../components/orders/LocationPinMap";
import {
  createOrder,
  getLocationConfig,
  lookupCustomerByPhone,
  quoteOrder,
  reverseGeocodeLocation,
  searchLocations,
} from "../../api/orders";
import { extractApiErrors, isValidEmail } from "../../utils/formatters";

const CATEGORY_OPTIONS = [
  { value: "document", label: "Document" },
  { value: "parcel", label: "Parcel" },
  { value: "fragile", label: "Fragile" },
  { value: "food", label: "Food" },
  { value: "bulk", label: "Bulk" },
];

const INITIAL_FORM = {
  customer_name: "",
  customer_phone: "",
  customer_email: "",
  pickup_address: "",
  pickup_lat: null,
  pickup_lng: null,
  pickup_place_id: null,
  pickup_confirmed: false,
  pickup_manual_fallback: false,
  drop_address: "",
  drop_lat: null,
  drop_lng: null,
  drop_place_id: null,
  drop_confirmed: false,
  drop_manual_fallback: false,
  category: "parcel",
  description: "",
  weight_kg: "1.0",
  instructions: "",
};

const EMPTY_SEARCH_STATE = {
  loading: false,
  configured: null,
  searched: false,
  suggestions: [],
  message: "",
};

function formatMoney(amount, currencyCode = "INR") {
  if (amount == null) return "—";
  const numeric = Number(amount);
  if (Number.isNaN(numeric)) return "—";
  const symbol = currencyCode === "INR" ? "₹" : `${currencyCode} `;
  return `${symbol}${numeric.toFixed(2)}`;
}

function formatDuration(seconds) {
  if (seconds == null || Number.isNaN(Number(seconds))) return null;
  const totalMins = Math.max(1, Math.round(Number(seconds) / 60));
  if (totalMins < 60) {
    return `${totalMins} min${totalMins === 1 ? "" : "s"}`;
  }
  const hrs = Math.floor(totalMins / 60);
  const mins = totalMins % 60;
  return mins > 0 ? `${hrs} hr ${mins} mins` : `${hrs} hr${hrs === 1 ? "" : "s"}`;
}

function formatAccuracy(meters) {
  if (meters == null || !Number.isFinite(Number(meters)) || Number(meters) <= 0) {
    return null;
  }
  const rounded = Math.round(Number(meters));
  if (rounded < 1000) {
    return `±${rounded} m`;
  }
  return `±${(rounded / 1000).toFixed(1)} km`;
}

function SectionHeader({ icon: Icon, title, description }) {
  return (
    <div className="mb-4 flex items-start gap-3 border-b border-slate-100 pb-3">
      <div
        aria-hidden="true"
        className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-[#EEF1FF] text-[#3144D3]"
      >
        <Icon size={18} />
      </div>
      <div className="min-w-0">
        <h2 className="text-sm font-bold text-[#111A33] sm:text-base">
          {title}
        </h2>
        <p className="mt-0.5 text-xs text-slate-500">{description}</p>
      </div>
    </div>
  );
}

function validateOrderForm(form) {
  const errors = {};
  const trimmedName = form.customer_name.trim();

  if (!trimmedName) {
    errors.customer_name = "Customer name is required.";
  } else if (trimmedName.length < 2 || trimmedName.length > 120) {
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
      "Confirm pickup coordinates by selecting a suggestion, clicking the map, or using current location.";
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

function NewOrder() {
  const navigate = useNavigate();

  const [form, setForm] = useState(INITIAL_FORM);
  const [fieldErrors, setFieldErrors] = useState({});
  const [submitError, setSubmitError] = useState("");
  const [saving, setSaving] = useState(false);

  const [activePinTarget, setActivePinTarget] = useState("pickup");
  const [locationConfig, setLocationConfig] = useState({
    country_code: "+91",
    region_codes: ["in"],
  });

  // OR-2 Customer lookup state
  const [lookupStatus, setLookupStatus] = useState({
    loading: false,
    found: null,
    message: "",
  });

  // Autocomplete suggestion states
  const [pickupSearch, setPickupSearch] = useState(EMPTY_SEARCH_STATE);
  const [dropSearch, setDropSearch] = useState(EMPTY_SEARCH_STATE);

  // Reverse geocoding and geolocation states
  const [reverseGeoState, setReverseGeoState] = useState({
    pickupLoading: false,
    dropLoading: false,
    pickupMessage: "",
    dropMessage: "",
  });
  const [geolocationState, setGeolocationState] = useState({
    loading: false,
    statusText: "",
    error: "",
    message: "",
    accuracyMeters: null,
    canRetry: false,
  });

  // Live backend Quote Preview state
  const [quoteState, setQuoteState] = useState({
    loading: false,
    data: null,
    error: "",
  });

  // Guards against stale async responses and prevents search re-trigger on auto-fill
  const geocodeSeqRef = useRef({ pickup: 0, drop: 0 });
  const searchSeqRef = useRef({ pickup: 0, drop: 0 });
  const geolocationSeqRef = useRef(0);
  const skipSearchNextRef = useRef({ pickup: false, drop: false });

  // Fetch Settings-driven regional country code
  useEffect(() => {
    let active = true;
    getLocationConfig()
      .then((cfg) => {
        if (!active || !cfg) return;
        setLocationConfig({
          country_code: cfg.country_code || "+91",
          region_codes: Array.isArray(cfg.region_codes)
            ? cfg.region_codes
            : [],
        });
      })
      .catch(() => {
        // Keep default settings without blocking order creation.
      });
    return () => {
      active = false;
    };
  }, []);

  // Single reusable location synchronization handler
  const applySelectedLocation = useCallback(
    (
      target,
      {
        address,
        lat,
        lng,
        placeId = null,
        confirmed = true,
        manualFallback = false,
      },
    ) => {
      const isPickup = target === "pickup";
      skipSearchNextRef.current[target] = true;

      setForm((prev) => ({
        ...prev,
        ...(isPickup
          ? {
              pickup_address: address,
              pickup_lat: lat != null ? String(lat) : null,
              pickup_lng: lng != null ? String(lng) : null,
              pickup_place_id: placeId,
              pickup_confirmed: confirmed,
              pickup_manual_fallback: manualFallback,
            }
          : {
              drop_address: address,
              drop_lat: lat != null ? String(lat) : null,
              drop_lng: lng != null ? String(lng) : null,
              drop_place_id: placeId,
              drop_confirmed: confirmed,
              drop_manual_fallback: manualFallback,
            }),
      }));

      setFieldErrors((prev) => ({
        ...prev,
        ...(isPickup
          ? { pickup_address: "", pickup_pin: "" }
          : { drop_address: "", drop_pin: "" }),
      }));

      if (isPickup) {
        setPickupSearch(EMPTY_SEARCH_STATE);
      } else {
        setDropSearch(EMPTY_SEARCH_STATE);
      }
      setSubmitError("");
    },
    [],
  );

  const numericWeight = Number(form.weight_kg);
  const hasValidQuoteInputs =
    form.pickup_lat != null &&
    form.pickup_lng != null &&
    form.drop_lat != null &&
    form.drop_lng != null &&
    form.pickup_confirmed &&
    form.drop_confirmed &&
    String(form.weight_kg).trim() !== "" &&
    !Number.isNaN(numericWeight) &&
    numericWeight >= 0.1 &&
    numericWeight <= 1000;
  const hasEnoughPhoneDigits =
    form.customer_phone.replace(/\D/g, "").length >= 7;

  // Live backend pricing & Geoapify routing quote whenever both confirmed locations & weight are valid
  useEffect(() => {
    if (!hasValidQuoteInputs) {
      return undefined;
    }

    let isCurrent = true;
    const timer = window.setTimeout(async () => {
      try {
        setQuoteState((prev) => ({ ...prev, loading: true, error: "" }));
        const data = await quoteOrder({
          pickup_lat: form.pickup_lat,
          pickup_lng: form.pickup_lng,
          drop_lat: form.drop_lat,
          drop_lng: form.drop_lng,
          weight_kg: form.weight_kg,
        });
        if (!isCurrent) return;
        setQuoteState({ loading: false, data, error: "" });
      } catch (err) {
        if (!isCurrent) return;
        const parsed = extractApiErrors(err, "Unable to calculate quote.");
        setQuoteState({ loading: false, data: null, error: parsed.message });
      }
    }, 350);

    return () => {
      isCurrent = false;
      window.clearTimeout(timer);
    };
  }, [
    hasValidQuoteInputs,
    form.pickup_lat,
    form.pickup_lng,
    form.drop_lat,
    form.drop_lng,
    form.weight_kg,
  ]);

  // OR-2 Debounced customer phone lookup when >= 7 digits are typed
  useEffect(() => {
    if (!hasEnoughPhoneDigits) {
      return undefined;
    }

    let isCurrent = true;
    const timer = window.setTimeout(async () => {
      try {
        setLookupStatus({ loading: true, found: null, message: "" });
        const result = await lookupCustomerByPhone(form.customer_phone.trim());
        if (!isCurrent) return;

        if (result.found) {
          geocodeSeqRef.current.pickup += 1;
          geocodeSeqRef.current.drop += 1;
          skipSearchNextRef.current.pickup = true;
          skipSearchNextRef.current.drop = true;

          setForm((prev) => ({
            ...prev,
            customer_name: result.customer_name || prev.customer_name,
            customer_email: result.customer_email || "",
            pickup_address: result.pickup_address || prev.pickup_address,
            pickup_lat:
              result.pickup_lat != null
                ? String(result.pickup_lat)
                : prev.pickup_lat,
            pickup_lng:
              result.pickup_lng != null
                ? String(result.pickup_lng)
                : prev.pickup_lng,
            pickup_place_id: null,
            pickup_confirmed:
              result.pickup_lat != null && result.pickup_lng != null,
            pickup_manual_fallback: false,
            drop_address: result.drop_address || prev.drop_address,
            drop_lat:
              result.drop_lat != null ? String(result.drop_lat) : prev.drop_lat,
            drop_lng:
              result.drop_lng != null ? String(result.drop_lng) : prev.drop_lng,
            drop_place_id: null,
            drop_confirmed: result.drop_lat != null && result.drop_lng != null,
            drop_manual_fallback: false,
          }));
          setFieldErrors((prev) => ({
            ...prev,
            customer_name: "",
            pickup_address: "",
            pickup_pin: "",
            drop_address: "",
            drop_pin: "",
          }));
          setReverseGeoState({
            pickupLoading: false,
            dropLoading: false,
            pickupMessage: "",
            dropMessage: "",
          });
          setLookupStatus({
            loading: false,
            found: true,
            message: `Existing customer details loaded for ${result.customer_phone}. You may edit before saving.`,
          });
        } else {
          setLookupStatus({
            loading: false,
            found: false,
            message: "New customer phone number.",
          });
        }
      } catch {
        if (!isCurrent) return;
        setLookupStatus({ loading: false, found: null, message: "" });
      }
    }, 450);

    return () => {
      isCurrent = false;
      window.clearTimeout(timer);
    };
  }, [hasEnoughPhoneDigits, form.customer_phone]);

  // Debounced backend Geoapify Autocomplete helper
  const runAddressSuggestions = useCallback(
    async (target, query, setStateFn) => {
      const seq = ++searchSeqRef.current[target];
      const trimmed = query.trim();

      if (trimmed.length < 2) {
        setStateFn(EMPTY_SEARCH_STATE);
        return;
      }

      try {
        setStateFn((prev) => ({ ...prev, loading: true, message: "" }));
        const data = await searchLocations(trimmed, 5, "autocomplete");
        if (searchSeqRef.current[target] !== seq) return;

        setStateFn({
          loading: false,
          configured: Boolean(data.configured),
          searched: true,
          suggestions: (data.suggestions || []).map((item, index) => ({
            key: item.place_id || `${item.address}-${index}`,
            placeId: item.place_id || null,
            primaryText: item.primary_text || item.address,
            secondaryText: item.secondary_text || "",
            address: item.address,
            lat: item.lat,
            lng: item.lng,
          })),
          message: data.message || "",
        });
      } catch (err) {
        if (searchSeqRef.current[target] !== seq) return;
        const parsed = extractApiErrors(
          err,
          "Address search unavailable. Please enter the address manually and drop a pin.",
        );
        setStateFn({
          loading: false,
          configured: false,
          searched: true,
          suggestions: [],
          message: parsed.message,
        });
      }
    },
    [],
  );

  useEffect(() => {
    if (skipSearchNextRef.current.pickup) {
      skipSearchNextRef.current.pickup = false;
      return undefined;
    }
    const timer = window.setTimeout(() => {
      runAddressSuggestions("pickup", form.pickup_address, setPickupSearch);
    }, 300);
    return () => window.clearTimeout(timer);
  }, [form.pickup_address, runAddressSuggestions]);

  useEffect(() => {
    if (skipSearchNextRef.current.drop) {
      skipSearchNextRef.current.drop = false;
      return undefined;
    }
    const timer = window.setTimeout(() => {
      runAddressSuggestions("drop", form.drop_address, setDropSearch);
    }, 300);
    return () => window.clearTimeout(timer);
  }, [form.drop_address, runAddressSuggestions]);

  const handleFieldChange = (event) => {
    const { name, value } = event.target;
    setForm((prev) => ({ ...prev, [name]: value }));
    setFieldErrors((prev) => ({ ...prev, [name]: "" }));
    setSubmitError("");
  };

  // Manual address edit clears stale coordinates unless in explicit manual fallback mode
  const handleAddressChange = (target, value) => {
    const isPickup = target === "pickup";
    setActivePinTarget(target);
    geocodeSeqRef.current[target] += 1;

    setForm((prev) => {
      const hadConfirmedCoords = isPickup
        ? prev.pickup_lat != null && !prev.pickup_manual_fallback
        : prev.drop_lat != null && !prev.drop_manual_fallback;

      if (isPickup) {
        return {
          ...prev,
          pickup_address: value,
          ...(hadConfirmedCoords
            ? {
                pickup_lat: null,
                pickup_lng: null,
                pickup_place_id: null,
                pickup_confirmed: false,
              }
            : {}),
        };
      }

      return {
        ...prev,
        drop_address: value,
        ...(hadConfirmedCoords
          ? {
              drop_lat: null,
              drop_lng: null,
              drop_place_id: null,
              drop_confirmed: false,
            }
          : {}),
      };
    });

    setFieldErrors((prev) => ({
      ...prev,
      ...(isPickup
        ? { pickup_address: "", pickup_pin: "" }
        : { drop_address: "", drop_pin: "" }),
    }));
    setReverseGeoState((prev) => ({
      ...prev,
      ...(isPickup ? { pickupMessage: "" } : { dropMessage: "" }),
    }));
    if (isPickup) {
      setGeolocationState((prev) => ({
        ...prev,
        message: "",
        accuracyMeters: null,
      }));
    }
    setSubmitError("");
  };

  // Reverse geocode coordinates captured from map click, marker drag, or geolocation
  const handleSelectPin = useCallback(
    async (target, coords) => {
      const isPickup = target === "pickup";
      const reqId = ++geocodeSeqRef.current[target];
      const latStr = String(coords.lat);
      const lngStr = String(coords.lng);

      // Record coordinates immediately without reusing an old unverified address
      skipSearchNextRef.current[target] = true;
      setForm((prev) => ({
        ...prev,
        ...(isPickup
          ? {
              pickup_lat: latStr,
              pickup_lng: lngStr,
              pickup_place_id: null,
              pickup_confirmed: true,
              pickup_manual_fallback: false,
            }
          : {
              drop_lat: latStr,
              drop_lng: lngStr,
              drop_place_id: null,
              drop_confirmed: true,
              drop_manual_fallback: false,
            }),
      }));
      setFieldErrors((prev) => ({
        ...prev,
        ...(isPickup
          ? { pickup_pin: "", pickup_address: "" }
          : { drop_pin: "", drop_address: "" }),
      }));
      setReverseGeoState((prev) => ({
        ...prev,
        ...(isPickup
          ? { pickupLoading: true, pickupMessage: "" }
          : { dropLoading: true, dropMessage: "" }),
      }));

      try {
        const res = await reverseGeocodeLocation(latStr, lngStr);
        if (geocodeSeqRef.current[target] !== reqId) return;

        if (res?.found && res?.address) {
          applySelectedLocation(target, {
            address: res.address,
            lat: latStr,
            lng: lngStr,
            placeId: res.place_id || null,
            confirmed: true,
            manualFallback: false,
          });
          setReverseGeoState((prev) => ({
            ...prev,
            ...(isPickup
              ? { pickupLoading: false, pickupMessage: "" }
              : { dropLoading: false, dropMessage: "" }),
          }));
        } else {
          // Reverse geocoding returned no address -> keep coords, clear stale address, allow manual fallback
          skipSearchNextRef.current[target] = true;
          setForm((prev) => ({
            ...prev,
            ...(isPickup
              ? {
                  pickup_address: "",
                  pickup_lat: latStr,
                  pickup_lng: lngStr,
                  pickup_place_id: null,
                  pickup_confirmed: true,
                  pickup_manual_fallback: true,
                }
              : {
                  drop_address: "",
                  drop_lat: latStr,
                  drop_lng: lngStr,
                  drop_place_id: null,
                  drop_confirmed: true,
                  drop_manual_fallback: true,
                }),
          }));
          setReverseGeoState((prev) => ({
            ...prev,
            ...(isPickup
              ? {
                  pickupLoading: false,
                  pickupMessage:
                    res?.message ||
                    "Could not resolve a street address for this pin. Enter the pickup address manually.",
                }
              : {
                  dropLoading: false,
                  dropMessage:
                    res?.message ||
                    "Could not resolve a street address for this pin. Enter the drop address manually.",
                }),
          }));
        }
      } catch (err) {
        if (geocodeSeqRef.current[target] !== reqId) return;

        const parsed = extractApiErrors(
          err,
          "Could not resolve street address for this pin. Enter the address manually.",
        );
        skipSearchNextRef.current[target] = true;
        setForm((prev) => ({
          ...prev,
          ...(isPickup
            ? {
                pickup_address: "",
                pickup_lat: latStr,
                pickup_lng: lngStr,
                pickup_place_id: null,
                pickup_confirmed: true,
                pickup_manual_fallback: true,
              }
            : {
                drop_address: "",
                drop_lat: latStr,
                drop_lng: lngStr,
                drop_place_id: null,
                drop_confirmed: true,
                drop_manual_fallback: true,
              }),
        }));
        setReverseGeoState((prev) => ({
          ...prev,
          ...(isPickup
            ? { pickupLoading: false, pickupMessage: parsed.message }
            : { dropLoading: false, dropMessage: parsed.message }),
        }));
      }
    },
    [applySelectedLocation],
  );

  const handleSelectSuggestion = (target, item) => {
    geocodeSeqRef.current[target] += 1;
    applySelectedLocation(target, {
      address: item.address,
      lat: String(item.lat),
      lng: String(item.lng),
      placeId: item.placeId || null,
      confirmed: true,
      manualFallback: false,
    });
    setReverseGeoState((prev) => ({
      ...prev,
      ...(target === "pickup"
        ? { pickupLoading: false, pickupMessage: "" }
        : { dropLoading: false, dropMessage: "" }),
    }));
  };

  // Browser Geolocation ("Use My Current Location" / "Locate Me") with permission detection & single safe retry
  const handleUseCurrentLocation = async () => {
    if (
      typeof navigator === "undefined" ||
      !navigator.geolocation ||
      typeof navigator.geolocation.getCurrentPosition !== "function"
    ) {
      setGeolocationState({
        loading: false,
        statusText: "",
        error:
          "Geolocation is not supported by this browser. Search an address or click the map instead.",
        message: "",
        accuracyMeters: null,
        canRetry: false,
      });
      return;
    }

    const reqSeq = ++geolocationSeqRef.current;
    setActivePinTarget("pickup");

    // Detect explicit browser permission denial before requesting coordinates
    try {
      if (typeof navigator.permissions?.query === "function") {
        const perm = await navigator.permissions.query({
          name: "geolocation",
        });
        if (geolocationSeqRef.current !== reqSeq) return;
        if (perm?.state === "denied") {
          setGeolocationState({
            loading: false,
            statusText: "",
            error:
              "Browser location permission is denied. Allow location access in browser site settings, or search an address / click the map.",
            message: "",
            accuracyMeters: null,
            canRetry: false,
          });
          return;
        }
      }
    } catch {
      // Permissions API may be unavailable or unsupported for geolocation; continue safely.
    }

    setGeolocationState({
      loading: true,
      statusText: "Locating...",
      error: "",
      message: "",
      accuracyMeters: null,
      canRetry: false,
    });

    const attemptPosition = (options, allowRetry) => {
      navigator.geolocation.getCurrentPosition(
        async (position) => {
          if (geolocationSeqRef.current !== reqSeq) return;

          const lat = Number(position?.coords?.latitude);
          const lng = Number(position?.coords?.longitude);
          const rawAccuracy = Number(position?.coords?.accuracy);
          const accuracyMeters =
            Number.isFinite(rawAccuracy) && rawAccuracy > 0
              ? Math.round(rawAccuracy)
              : null;

          if (
            !Number.isFinite(lat) ||
            !Number.isFinite(lng) ||
            lat < -90 ||
            lat > 90 ||
            lng < -180 ||
            lng > 180 ||
            (Math.abs(lat) < 0.0001 && Math.abs(lng) < 0.0001)
          ) {
            setGeolocationState({
              loading: false,
              statusText: "",
              error:
                "Device returned invalid coordinates. Any previously confirmed pickup pin was preserved.",
              message: "",
              accuracyMeters: null,
              canRetry: true,
            });
            return;
          }

          const accText = formatAccuracy(accuracyMeters);
          const coarseNote =
            accuracyMeters != null && accuracyMeters > 500
              ? " Accuracy is coarse — verify the pin on the map."
              : "";

          setGeolocationState({
            loading: false,
            statusText: "",
            error: "",
            message: accText
              ? `Current device coordinates captured (${accText} accuracy).${coarseNote}`
              : "Current device coordinates captured for pickup.",
            accuracyMeters,
            canRetry: false,
          });

          await handleSelectPin("pickup", {
            lat: lat.toFixed(6),
            lng: lng.toFixed(6),
          });
        },
        (geoError) => {
          if (geolocationSeqRef.current !== reqSeq) return;

          const code = geoError?.code;
          if (code === 1) {
            setGeolocationState({
              loading: false,
              statusText: "",
              error:
                "Location permission denied by browser. Enable location access in site settings or select pickup on the map.",
              message: "",
              accuracyMeters: null,
              canRetry: false,
            });
            return;
          }

          if ((code === 2 || code === 3) && allowRetry) {
            setGeolocationState({
              loading: true,
              statusText:
                code === 3
                  ? "Retrying location..."
                  : "Retrying standard location...",
              error: "",
              message: "",
              accuracyMeters: null,
              canRetry: false,
            });
            attemptPosition(
              {
                enableHighAccuracy: false,
                timeout: 10000,
                maximumAge: 60000,
              },
              false,
            );
            return;
          }

          let errorMessage =
            "Unable to read current location. Previously confirmed pickup coordinates were preserved — select pickup on the map.";
          if (code === 2) {
            errorMessage =
              "Device location is unavailable (Windows/OS location services did not return a position; device GPS availability is unverified). Previously confirmed pickup coordinates were preserved.";
          } else if (code === 3) {
            errorMessage =
              "Current location request timed out. Previously confirmed pickup coordinates were preserved — try again or select pickup on the map.";
          }

          setGeolocationState({
            loading: false,
            statusText: "",
            error: errorMessage,
            message: "",
            accuracyMeters: null,
            canRetry: true,
          });
        },
        options,
      );
    };

    attemptPosition(
      {
        enableHighAccuracy: true,
        timeout: 8000,
        maximumAge: 30000,
      },
      true,
    );
  };

  const handleSubmit = async (event) => {
    event.preventDefault();
    if (
      saving ||
      reverseGeoState.pickupLoading ||
      reverseGeoState.dropLoading
    ) {
      return;
    }

    const validationErrors = validateOrderForm(form);
    if (Object.keys(validationErrors).length > 0) {
      setFieldErrors(validationErrors);
      setSubmitError("Please fix the highlighted fields before saving.");
      return;
    }

    try {
      setSaving(true);
      setSubmitError("");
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
      };

      const created = await createOrder(payload);
      navigate("/orders", {
        replace: true,
        state: { createdOrder: created },
      });
    } catch (err) {
      const parsed = extractApiErrors(err, "Unable to create order.");
      setSubmitError(parsed.message);
      if (Object.keys(parsed.fieldErrors).length > 0) {
        setFieldErrors((prev) => ({ ...prev, ...parsed.fieldErrors }));
      }
    } finally {
      setSaving(false);
    }
  };

  const activeQuote = hasValidQuoteInputs
    ? quoteState
    : { loading: false, data: null, error: "" };
  const activeLookup = hasEnoughPhoneDigits
    ? lookupStatus
    : { loading: false, found: null, message: "" };
  const quote = activeQuote.data;
  const currency = quote?.currency_code || "INR";
  const formattedDuration = formatDuration(quote?.duration_seconds);

  return (
    <div className="w-full space-y-4 px-4 py-3.5 lg:px-7 lg:py-4">
      {/* TOP BAR */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="min-w-0 flex-1">
          <p className="text-[13px] text-slate-500 sm:text-sm">
            Enter customer details, search or drop pickup and drop pins on the
            map, and preview live calculated pricing before saving.
          </p>
        </div>

        <Button
          variant="secondary"
          size="small"
          onClick={() => navigate("/orders")}
          disabled={saving}
        >
          <ArrowLeft size={14} aria-hidden="true" />
          Back to Orders
        </Button>
      </div>

      {submitError && (
        <div
          role="alert"
          className="rounded-lg border border-red-200 bg-red-50 px-3.5 py-2.5 text-xs font-medium text-red-700"
        >
          {submitError}
        </div>
      )}

      <form
        onSubmit={handleSubmit}
        noValidate
        className="grid grid-cols-1 gap-4 xl:grid-cols-[1fr_360px]"
      >
        {/* LEFT COLUMN: FORM SECTIONS */}
        <div className="space-y-4">
          {/* SECTION 1: CUSTOMER DETAILS */}
          <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-2xs sm:p-5">
            <SectionHeader
              icon={User}
              title="Customer Details"
              description="Enter phone number to look up an existing customer's saved name and addresses."
            />

            {activeLookup.found === true && (
              <div
                role="status"
                className="mb-3.5 flex items-center gap-2 rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs font-medium text-emerald-700"
              >
                <CheckCircle2 size={15} className="shrink-0" aria-hidden="true" />
                <span>{activeLookup.message}</span>
              </div>
            )}

            <div className="grid grid-cols-1 gap-x-4 md:grid-cols-2">
              <TextInput
                name="customer_phone"
                label="Phone Number"
                type="tel"
                value={form.customer_phone}
                onChange={handleFieldChange}
                placeholder="+919876543210 or 9876543210"
                hint={
                  activeLookup.loading
                    ? "Looking up customer history..."
                    : activeLookup.found === false
                      ? activeLookup.message
                      : "Stored in E.164 format; local numbers use default country code."
                }
                error={fieldErrors.customer_phone}
                required
                disabled={saving}
              />

              <TextInput
                name="customer_name"
                label="Customer Name"
                value={form.customer_name}
                onChange={handleFieldChange}
                placeholder="Enter full name"
                error={fieldErrors.customer_name}
                required
                maxLength={120}
                disabled={saving}
              />

              <div className="md:col-span-2">
                <TextInput
                  name="customer_email"
                  label="Customer Email (Optional)"
                  type="email"
                  value={form.customer_email}
                  onChange={handleFieldChange}
                  placeholder="customer@example.com"
                  error={fieldErrors.customer_email}
                  maxLength={255}
                  disabled={saving}
                />
              </div>
            </div>
          </section>

          {/* SECTION 2 & 3: PICKUP / DROP ADDRESSES & LEAFLET MAP */}
          <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-2xs sm:p-5">
            <SectionHeader
              icon={MapPin}
              title="Pickup & Drop Locations"
              description="Search addresses, use your current device location, or click and drag markers on the map."
            />

            <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
              {/* Pickup Address */}
              <div className="space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-[11px] font-semibold uppercase tracking-wide text-[#3144D3]">
                    Pickup Location
                  </span>
                  <Button
                    type="button"
                    variant="secondary"
                    size="small"
                    onClick={handleUseCurrentLocation}
                    disabled={saving || geolocationState.loading}
                  >
                    <LocateFixed size={13} aria-hidden="true" />
                    {geolocationState.loading
                      ? geolocationState.statusText || "Locating..."
                      : "Use My Current Location"}
                  </Button>
                </div>

                <div className="relative">
                  <TextInput
                    name="pickup_address"
                    label="Pickup Address"
                    value={form.pickup_address}
                    onChange={(event) =>
                      handleAddressChange("pickup", event.target.value)
                    }
                    placeholder="Search building, street, landmark, or city"
                    hint={
                      reverseGeoState.pickupLoading
                        ? "Resolving address from map coordinates..."
                        : pickupSearch.loading
                          ? "Searching addresses..."
                          : undefined
                    }
                    error={fieldErrors.pickup_address}
                    required
                    disabled={saving}
                  />

                  {pickupSearch.suggestions.length > 0 && (
                    <ul
                      role="listbox"
                      aria-label="Pickup address suggestions"
                      className="absolute z-[500] -mt-3 max-h-48 w-full overflow-y-auto rounded-lg border border-slate-200 bg-white py-1 shadow-md"
                    >
                      {pickupSearch.suggestions.map((item) => (
                        <li key={item.key} role="option" aria-selected={false}>
                          <button
                            type="button"
                            onClick={() =>
                              handleSelectSuggestion("pickup", item)
                            }
                            className="flex w-full items-start gap-2 px-3 py-2 text-left text-xs text-[#111A33] hover:bg-slate-50"
                          >
                            <Search
                              size={13}
                              className="mt-0.5 shrink-0 text-[#3144D3]"
                              aria-hidden="true"
                            />
                            <span className="min-w-0">
                              <span className="block truncate font-semibold">
                                {item.primaryText}
                              </span>
                              {item.secondaryText && (
                                <span className="block truncate text-[11px] text-slate-500">
                                  {item.secondaryText}
                                </span>
                              )}
                            </span>
                          </button>
                        </li>
                      ))}
                    </ul>
                  )}

                  {pickupSearch.searched &&
                    !pickupSearch.loading &&
                    pickupSearch.configured === true &&
                    pickupSearch.suggestions.length === 0 &&
                    !pickupSearch.message && (
                      <p className="mt-1 text-[11px] text-slate-500">
                        No matching pickup addresses found. Refine your query or
                        drop a pin on the map.
                      </p>
                    )}
                </div>

                {form.pickup_lat != null && form.pickup_confirmed && (
                  <p className="flex items-center gap-1.5 text-[11px] font-medium text-emerald-700">
                    <CheckCircle2 size={13} className="shrink-0" aria-hidden="true" />
                    <span>Pickup location coordinates confirmed.</span>
                  </p>
                )}

                {form.pickup_address.trim().length > 0 &&
                  !form.pickup_confirmed && (
                    <p className="flex items-start gap-1.5 text-[11px] text-amber-700">
                      <AlertCircle
                        size={13}
                        className="mt-0.5 shrink-0"
                        aria-hidden="true"
                      />
                      <span>
                        Coordinates unconfirmed — select a suggestion, click a
                        pin on the map, or use current location.
                      </span>
                    </p>
                  )}

                {geolocationState.error && (
                  <div
                    role="alert"
                    className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-red-200 bg-red-50 px-2.5 py-1.5 text-xs font-medium text-red-700"
                  >
                    <span className="min-w-0 flex-1">
                      {geolocationState.error}
                    </span>
                    {geolocationState.canRetry && !geolocationState.loading && (
                      <button
                        type="button"
                        onClick={handleUseCurrentLocation}
                        className="shrink-0 rounded border border-red-300 bg-white px-2 py-0.5 text-[11px] font-semibold text-red-700 hover:bg-red-50"
                      >
                        Retry Location
                      </button>
                    )}
                  </div>
                )}

                {geolocationState.message && !geolocationState.error && (
                  <p className="text-[11px] text-slate-600">
                    {geolocationState.message}
                  </p>
                )}

                {reverseGeoState.pickupMessage && (
                  <p
                    role="status"
                    className="flex items-start gap-1.5 text-[11px] font-medium text-amber-700"
                  >
                    <AlertCircle
                      size={13}
                      className="mt-0.5 shrink-0"
                      aria-hidden="true"
                    />
                    <span>{reverseGeoState.pickupMessage}</span>
                  </p>
                )}

                {pickupSearch.message && (
                  <p className="flex items-start gap-1.5 text-[11px] text-slate-500">
                    <Info size={13} className="mt-0.5 shrink-0 text-[#3144D3]" />
                    <span>{pickupSearch.message}</span>
                  </p>
                )}

                {fieldErrors.pickup_pin && (
                  <p role="alert" className="text-xs font-medium text-red-600">
                    {fieldErrors.pickup_pin}
                  </p>
                )}
              </div>

              {/* Drop Address */}
              <div className="space-y-2">
                <div className="flex h-8 items-center">
                  <span className="text-[11px] font-semibold uppercase tracking-wide text-amber-700">
                    Drop Location
                  </span>
                </div>

                <div className="relative">
                  <TextInput
                    name="drop_address"
                    label="Drop Address"
                    value={form.drop_address}
                    onChange={(event) =>
                      handleAddressChange("drop", event.target.value)
                    }
                    placeholder="Search building, street, landmark, or city"
                    hint={
                      reverseGeoState.dropLoading
                        ? "Resolving address from map coordinates..."
                        : dropSearch.loading
                          ? "Searching addresses..."
                          : undefined
                    }
                    error={fieldErrors.drop_address}
                    required
                    disabled={saving}
                  />

                  {dropSearch.suggestions.length > 0 && (
                    <ul
                      role="listbox"
                      aria-label="Drop address suggestions"
                      className="absolute z-[500] -mt-3 max-h-48 w-full overflow-y-auto rounded-lg border border-slate-200 bg-white py-1 shadow-md"
                    >
                      {dropSearch.suggestions.map((item) => (
                        <li key={item.key} role="option" aria-selected={false}>
                          <button
                            type="button"
                            onClick={() => handleSelectSuggestion("drop", item)}
                            className="flex w-full items-start gap-2 px-3 py-2 text-left text-xs text-[#111A33] hover:bg-slate-50"
                          >
                            <Search
                              size={13}
                              className="mt-0.5 shrink-0 text-amber-600"
                              aria-hidden="true"
                            />
                            <span className="min-w-0">
                              <span className="block truncate font-semibold">
                                {item.primaryText}
                              </span>
                              {item.secondaryText && (
                                <span className="block truncate text-[11px] text-slate-500">
                                  {item.secondaryText}
                                </span>
                              )}
                            </span>
                          </button>
                        </li>
                      ))}
                    </ul>
                  )}

                  {dropSearch.searched &&
                    !dropSearch.loading &&
                    dropSearch.configured === true &&
                    dropSearch.suggestions.length === 0 &&
                    !dropSearch.message && (
                      <p className="mt-1 text-[11px] text-slate-500">
                        No matching drop addresses found. Refine your query or
                        drop a pin on the map.
                      </p>
                    )}
                </div>

                {form.drop_lat != null && form.drop_confirmed && (
                  <p className="flex items-center gap-1.5 text-[11px] font-medium text-emerald-700">
                    <CheckCircle2 size={13} className="shrink-0" aria-hidden="true" />
                    <span>Drop location coordinates confirmed.</span>
                  </p>
                )}

                {form.drop_address.trim().length > 0 &&
                  !form.drop_confirmed && (
                    <p className="flex items-start gap-1.5 text-[11px] text-amber-700">
                      <AlertCircle
                        size={13}
                        className="mt-0.5 shrink-0"
                        aria-hidden="true"
                      />
                      <span>
                        Coordinates unconfirmed — select a suggestion or click a
                        drop pin on the map.
                      </span>
                    </p>
                  )}

                {reverseGeoState.dropMessage && (
                  <p
                    role="status"
                    className="flex items-start gap-1.5 text-[11px] font-medium text-amber-700"
                  >
                    <AlertCircle
                      size={13}
                      className="mt-0.5 shrink-0"
                      aria-hidden="true"
                    />
                    <span>{reverseGeoState.dropMessage}</span>
                  </p>
                )}

                {dropSearch.message && (
                  <p className="flex items-start gap-1.5 text-[11px] text-slate-500">
                    <Info size={13} className="mt-0.5 shrink-0 text-amber-600" />
                    <span>{dropSearch.message}</span>
                  </p>
                )}

                {fieldErrors.drop_pin && (
                  <p role="alert" className="text-xs font-medium text-red-600">
                    {fieldErrors.drop_pin}
                  </p>
                )}
              </div>
            </div>

            <div className="mt-4">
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
                routeGeometry={quote?.route_geometry || null}
                onSelectPin={handleSelectPin}
                onRequestCurrentLocation={handleUseCurrentLocation}
                locatingCurrent={geolocationState.loading}
                locatingLabel={geolocationState.statusText || "Locating..."}
                countryCode={locationConfig.country_code}
                reverseGeocodingTarget={
                  reverseGeoState.pickupLoading
                    ? "pickup"
                    : reverseGeoState.dropLoading
                      ? "drop"
                      : null
                }
              />
            </div>
          </section>

          {/* SECTION 4: PARCEL DETAILS */}
          <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-2xs sm:p-5">
            <SectionHeader
              icon={Package}
              title="Parcel Details"
              description="Specify parcel category, billable weight (0.1 to 1000 kg), and handling instructions."
            />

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
                hint="Allowed range: 0.1 kg to 1000 kg."
                error={fieldErrors.weight_kg}
                required
                disabled={saving}
              />
            </div>

            <TextArea
              name="description"
              label="Parcel Description"
              rows={2}
              value={form.description}
              onChange={handleFieldChange}
              placeholder="Describe parcel contents (e.g. Printed contract folder)"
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
              placeholder="Gate code, fragile handling notes, or preferred contact instructions"
              error={fieldErrors.instructions}
              disabled={saving}
            />
          </section>
        </div>

        {/* RIGHT COLUMN: LIVE PRICE PREVIEW & ACTIONS */}
        <aside className="space-y-4 xl:sticky xl:top-24 xl:self-start">
          <section
            aria-labelledby="quote-heading"
            className="rounded-xl border border-slate-200 bg-white p-4 shadow-2xs sm:p-5"
          >
            <div className="mb-3.5 flex items-start gap-3 border-b border-slate-100 pb-3">
              <div
                aria-hidden="true"
                className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-[#FFF4DC] text-amber-700"
              >
                <Calculator size={18} />
              </div>
              <div>
                <h2
                  id="quote-heading"
                  className="text-sm font-bold text-[#111A33] sm:text-base"
                >
                  Live Price Preview
                </h2>
                <p className="mt-0.5 text-xs text-slate-500">
                  Calculated server-side from current Settings.
                </p>
              </div>
            </div>

            {activeQuote.loading ? (
              <div
                role="status"
                aria-live="polite"
                className="flex items-center gap-2.5 rounded-lg border border-slate-200 bg-slate-50 p-4 text-xs font-medium text-slate-600"
              >
                <span className="data-table__spinner" aria-hidden="true" />
                <span>Calculating route distance and price quote...</span>
              </div>
            ) : activeQuote.error ? (
              <div
                role="alert"
                className="rounded-lg border border-red-200 bg-red-50 p-3.5 text-xs font-medium text-red-700"
              >
                {activeQuote.error}
              </div>
            ) : !quote ? (
              <div className="rounded-lg border border-dashed border-slate-300 bg-slate-50/60 p-4 text-center text-xs text-slate-500">
                Confirm both <strong>Pickup</strong> and <strong>Drop</strong>{" "}
                locations with valid weight to preview the quote.
              </div>
            ) : (
              <div className="space-y-2.5 text-xs">
                <div className="flex items-center justify-between rounded-lg bg-[#F5F7FC] px-3 py-2">
                  <div>
                    <span className="block font-medium text-slate-600">
                      {quote.fallback_used ? "Estimated Distance" : "Road Distance"}
                    </span>
                    {formattedDuration && (
                      <div className="mt-0.5 space-y-0.5">
                        <span className="inline-flex items-center gap-1 text-[11px] text-slate-500">
                          <Clock size={11} aria-hidden="true" />
                          {quote.travel_time_label ||
                            "Estimated car travel time"}
                          : {formattedDuration}
                        </span>
                        {!quote.fallback_used && quote.traffic_model && (
                          <span className="block text-[10px] text-slate-500">
                            {quote.traffic_model === "approximated"
                              ? "Approximated traffic model (not live traffic)"
                              : "Free-flow speed model"}
                          </span>
                        )}
                      </div>
                    )}
                  </div>
                  <div className="text-right">
                    <span className="font-bold text-[#111A33]">
                      {Number(quote.distance_km).toFixed(2)} km
                    </span>
                    <span
                      className={`block text-[10px] font-semibold ${
                        quote.fallback_used
                          ? "text-amber-700"
                          : "text-[#3144D3]"
                      }`}
                    >
                      {quote.fallback_used
                        ? "Haversine Fallback (×1.3)"
                        : quote.provider_name === "geoapify"
                          ? "Geoapify Routing"
                          : `Road Provider (${quote.provider_name})`}
                    </span>
                  </div>
                </div>

                <dl className="space-y-2 border-b border-slate-100 pb-3 pt-1">
                  <div className="flex items-center justify-between">
                    <dt className="text-slate-600">Base Amount</dt>
                    <dd className="font-semibold text-[#111A33]">
                      {formatMoney(quote.base_amount, currency)}
                    </dd>
                  </div>

                  <div className="flex items-center justify-between">
                    <dt className="text-slate-600">
                      Distance ({Number(quote.distance_km).toFixed(2)} ×{" "}
                      {formatMoney(quote.rate_per_km, currency)})
                    </dt>
                    <dd className="font-semibold text-[#111A33]">
                      {formatMoney(quote.distance_amount, currency)}
                    </dd>
                  </div>

                  <div className="flex items-center justify-between">
                    <dt className="text-slate-600">
                      Extra Weight (&gt; {Number(quote.free_weight_kg)} kg)
                    </dt>
                    <dd className="font-semibold text-[#111A33]">
                      {formatMoney(quote.weight_amount, currency)}
                    </dd>
                  </div>
                </dl>

                <dl className="space-y-2 pt-0.5">
                  <div className="flex items-center justify-between text-sm font-bold text-[#111A33]">
                    <dt>Order Subtotal</dt>
                    <dd>{formatMoney(quote.subtotal, currency)}</dd>
                  </div>

                  <div className="flex items-center justify-between text-slate-500">
                    <dt>
                      Estimated Tax (
                      {(Number(quote.tax_rate) * 100).toFixed(0)}%)
                    </dt>
                    <dd className="font-medium text-slate-700">
                      {formatMoney(quote.tax, currency)}
                    </dd>
                  </div>

                  <div className="flex items-center justify-between rounded-lg bg-[#EEF1FF] px-3 py-2 text-sm font-bold text-[#3144D3]">
                    <dt>Estimated Invoice Total</dt>
                    <dd>{formatMoney(quote.final_total, currency)}</dd>
                  </div>
                </dl>
              </div>
            )}

            {/* SAVE / CANCEL ACTIONS */}
            <div className="mt-5 flex flex-col-reverse gap-2.5 sm:flex-row xl:flex-col-reverse">
              <Button
                type="button"
                variant="secondary"
                onClick={() => navigate("/orders")}
                disabled={saving}
                className="w-full"
              >
                Cancel
              </Button>
              <Button
                type="submit"
                loading={saving}
                disabled={
                  saving ||
                  reverseGeoState.pickupLoading ||
                  reverseGeoState.dropLoading
                }
                className="w-full"
              >
                <Save size={15} aria-hidden="true" />
                Save Order
              </Button>
            </div>
          </section>
        </aside>
      </form>
    </div>
  );
}

export default NewOrder;
