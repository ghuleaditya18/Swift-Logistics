import axios from "axios";

import { API_BASE_URL, api } from "./client";

const publicHttp = axios.create({
  baseURL: API_BASE_URL,
  timeout: 15000,
  headers: {
    "Content-Type": "application/json",
  },
});

export function buildWebSocketUrl(path) {
  const cleanPath = path.startsWith("/") ? path : `/${path}`;
  const isHttpsPage =
    typeof window !== "undefined" && window.location?.protocol === "https:";
  const configuredOrigin = String(
    import.meta.env?.VITE_API_BASE_URL ??
      (import.meta.env?.DEV ? "http://localhost:8000" : ""),
  )
    .trim()
    .replace(/\/+$/, "");

  if (configuredOrigin) {
    let wsOrigin = configuredOrigin.replace(/^http/i, "ws");
    // Never downgrade to insecure ws:// when the page is loaded over HTTPS.
    if (isHttpsPage && /^ws:\/\//i.test(wsOrigin)) {
      wsOrigin = wsOrigin.replace(/^ws:\/\//i, "wss://");
    }
    return `${wsOrigin}${cleanPath}`;
  }

  const protocol = isHttpsPage ? "wss:" : "ws:";
  return `${protocol}//${window.location.host}${cleanPath}`;
}

export const submitDriverLocation = async (payload) => {
  const response = await api.post("/driver/location", payload);
  return response.data;
};

export const getLiveMapSnapshot = async () => {
  const response = await api.get("/live-map/snapshot");
  return response.data;
};

export const getOrderLocationHistory = async (orderId, limit = 500) => {
  const response = await api.get(`/orders/${orderId}/locations`, {
    params: { limit },
  });
  return response.data;
};

export const getPublicTracking = async (code) => {
  const response = await publicHttp.get(
    `/public/track/${encodeURIComponent(code)}`,
  );
  return response.data;
};
