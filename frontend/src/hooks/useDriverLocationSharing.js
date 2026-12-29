import { useCallback, useEffect, useRef, useState } from "react";

import { submitDriverLocation } from "../api/tracking";
import { getErrorMessage } from "../utils/formatters";

export const LOCATION_SEND_INTERVAL_MS = 10000;
const ACTIVE_STATUSES = new Set(["assigned", "in_transit"]);

function isValidCoordinatePair(lat, lng) {
  if (!Number.isFinite(lat) || !Number.isFinite(lng)) return false;
  if (lat < -90 || lat > 90 || lng < -180 || lng > 180) return false;
  if (lat === 0 && lng === 0) return false;
  return true;
}

export function useDriverLocationSharing({
  activeOrder = null,
  enabled = true,
  intervalMs = LOCATION_SEND_INTERVAL_MS,
} = {}) {
  const orderId = activeOrder?.id || null;
  const orderStatus = activeOrder?.status || null;
  const orderNumber = activeOrder?.number || null;
  const isOrderActive = Boolean(
    enabled && orderId && ACTIVE_STATUSES.has(orderStatus),
  );

  const supported =
    typeof navigator !== "undefined" && Boolean(navigator.geolocation);

  const [permissionState, setPermissionState] = useState(() => {
    if (!supported) return "unavailable";
    return "unknown";
  });
  const [status, setStatus] = useState(() => {
    if (!supported) return "unavailable";
    return isOrderActive ? "starting" : "idle";
  });
  const [lastSentAt, setLastSentAt] = useState(null);
  const [lastCoords, setLastCoords] = useState(null);
  const [lastAccuracy, setLastAccuracy] = useState(null);
  const [lastError, setLastError] = useState("");
  const [isSending, setIsSending] = useState(false);

  const inFlightRef = useRef(false);
  const mountedRef = useRef(true);
  const activeOrderIdRef = useRef(isOrderActive ? orderId : null);

  useEffect(() => {
    activeOrderIdRef.current = isOrderActive ? orderId : null;
  }, [isOrderActive, orderId]);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  // Observe browser geolocation permission state when supported.
  useEffect(() => {
    if (!supported || typeof navigator.permissions?.query !== "function") {
      return undefined;
    }

    let permissionStatus = null;
    let cancelled = false;

    navigator.permissions
      .query({ name: "geolocation" })
      .then((result) => {
        if (cancelled) return;
        permissionStatus = result;
        setPermissionState(result.state || "unknown");
        result.onchange = () => {
          if (!cancelled) {
            setPermissionState(result.state || "unknown");
          }
        };
      })
      .catch(() => {
        // Ignore Permissions API errors (e.g., older Safari / test envs).
      });

    return () => {
      cancelled = true;
      if (permissionStatus) {
        permissionStatus.onchange = null;
      }
    };
  }, [supported]);

  const sendCurrentPosition = useCallback(() => {
    const targetOrderId = activeOrderIdRef.current;
    if (!targetOrderId || !supported || inFlightRef.current) {
      return;
    }

    inFlightRef.current = true;
    if (mountedRef.current) {
      setIsSending(true);
    }

    const finalize = () => {
      inFlightRef.current = false;
      if (mountedRef.current) {
        setIsSending(false);
      }
    };

    navigator.geolocation.getCurrentPosition(
      async (position) => {
        // Verify job is still active and matches the one we started for.
        if (
          !mountedRef.current ||
          activeOrderIdRef.current !== targetOrderId
        ) {
          finalize();
          return;
        }

        const lat = Number(position?.coords?.latitude);
        const lng = Number(position?.coords?.longitude);
        const rawAccuracy = position?.coords?.accuracy;
        const accuracy =
          rawAccuracy != null && Number.isFinite(Number(rawAccuracy)) && Number(rawAccuracy) >= 0
            ? Number(rawAccuracy)
            : null;

        if (!isValidCoordinatePair(lat, lng)) {
          setStatus("error");
          setLastError("Device returned invalid GPS coordinates.");
          finalize();
          return;
        }

        setPermissionState("granted");

        try {
          const recordedAtIso = new Date().toISOString();
          const result = await submitDriverLocation({
            order_id: targetOrderId,
            lat: Number(lat.toFixed(7)),
            lng: Number(lng.toFixed(7)),
            ...(accuracy != null ? { accuracy: Number(accuracy.toFixed(2)) } : {}),
            recorded_at: recordedAtIso,
          });

          if (
            !mountedRef.current ||
            activeOrderIdRef.current !== targetOrderId
          ) {
            return;
          }

          setStatus("active");
          setLastSentAt(result?.recorded_at || recordedAtIso);
          setLastCoords({ lat: Number(lat.toFixed(6)), lng: Number(lng.toFixed(6)) });
          setLastAccuracy(accuracy != null ? Number(accuracy.toFixed(1)) : null);
          setLastError("");
        } catch (err) {
          if (
            !mountedRef.current ||
            activeOrderIdRef.current !== targetOrderId
          ) {
            return;
          }
          setStatus("error");
          setLastError(
            getErrorMessage(
              err,
              "Temporary network issue while sending location. Will retry automatically.",
            ),
          );
        } finally {
          finalize();
        }
      },
      (geoError) => {
        if (!mountedRef.current) {
          finalize();
          return;
        }

        if (geoError?.code === 1) {
          setPermissionState("denied");
          setStatus("denied");
          setLastError(
            "Location access is denied. Enable location permissions in your browser settings for live delivery tracking.",
          );
        } else if (geoError?.code === 3) {
          setStatus("error");
          setLastError("Location request timed out. Retrying automatically.");
        } else {
          setStatus("unavailable");
          setLastError("Location signal is currently unavailable.");
        }
        finalize();
      },
      {
        enableHighAccuracy: true,
        timeout: 8000,
        maximumAge: 5000,
      },
    );
  }, [supported]);

  useEffect(() => {
    if (!supported || !isOrderActive) {
      return undefined;
    }

    sendCurrentPosition();

    const intervalId = setInterval(() => {
      sendCurrentPosition();
    }, intervalMs);

    const handleVisibilityChange = () => {
      if (document.visibilityState === "visible") {
        sendCurrentPosition();
      }
    };

    if (typeof document !== "undefined") {
      document.addEventListener("visibilitychange", handleVisibilityChange);
    }

    return () => {
      clearInterval(intervalId);
      if (typeof document !== "undefined") {
        document.removeEventListener("visibilitychange", handleVisibilityChange);
      }
    };
  }, [supported, isOrderActive, orderId, intervalMs, sendCurrentPosition]);

  const effectiveStatus = !supported
    ? "unavailable"
    : !isOrderActive
      ? "idle"
      : status === "idle"
        ? "starting"
        : status;

  return {
    supported,
    isActiveJob: isOrderActive,
    trackedOrderNumber: isOrderActive ? orderNumber : null,
    permissionState: !supported ? "unavailable" : permissionState,
    status: effectiveStatus,
    lastSentAt,
    lastCoords,
    lastAccuracy,
    lastError: isOrderActive ? lastError : "",
    isSending: isOrderActive ? isSending : false,
    sendNow: sendCurrentPosition,
  };
}

export default useDriverLocationSharing;
