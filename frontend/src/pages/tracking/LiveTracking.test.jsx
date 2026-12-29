import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { act, render, renderHook, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";

import { useDriverLocationSharing } from "../../hooks/useDriverLocationSharing";
import {
  computeBackoffDelayMs,
  useReconnectingWebSocket,
} from "../../hooks/useReconnectingWebSocket";
import DriverLocationBanner from "../../components/driver/DriverLocationBanner";
import LiveMap from "../liveMap/LiveMap";
import PublicOrderTracking from "./PublicOrderTracking";
import * as trackingApi from "../../api/tracking";

vi.mock("../../components/liveMap/TrackingMapView", () => ({
  default: ({ drivers = [], pickup, drop, ariaLabel }) => (
    <div data-testid="mock-tracking-map" aria-label={ariaLabel}>
      <span data-testid="map-driver-count">{drivers.length}</span>
      {drivers.map((d) => (
        <div key={d.id} data-testid={`map-driver-${d.id}`}>
          {d.label}:{d.lat},{d.lng}:{d.freshness}
        </div>
      ))}
      {pickup && <div data-testid="map-pickup">{pickup.label}</div>}
      {drop && <div data-testid="map-drop">{drop.label}</div>}
    </div>
  ),
}));

class MockWebSocket {
  static instances = [];
  constructor(url) {
    this.url = url;
    this.readyState = 0;
    this.sent = [];
    this.onopen = null;
    this.onmessage = null;
    this.onerror = null;
    this.onclose = null;
    MockWebSocket.instances.push(this);
  }
  send(data) {
    this.sent.push(JSON.parse(data));
  }
  close(code = 1000, reason = "") {
    this.readyState = 3;
    if (this.onclose) this.onclose({ code, reason });
  }
  triggerOpen() {
    this.readyState = 1;
    if (this.onopen) this.onopen({});
  }
  triggerMessage(payload) {
    if (this.onmessage) this.onmessage({ data: JSON.stringify(payload) });
  }
}

describe("LV-1, LV-2 & LV-3 Frontend Live Tracking", () => {
  const originalGeo = navigator.geolocation;
  const originalWs = globalThis.WebSocket;

  beforeEach(() => {
    vi.restoreAllMocks();
    MockWebSocket.instances = [];
    globalThis.WebSocket = MockWebSocket;
    sessionStorage.clear();
  });

  afterEach(() => {
    vi.useRealTimers();
    Object.defineProperty(navigator, "geolocation", {
      value: originalGeo,
      configurable: true,
    });
    globalThis.WebSocket = originalWs;
  });

  it("sends driver location immediately and every 10 seconds during active job, stops when idle", async () => {
    vi.useFakeTimers();
    const getCurrentPosition = vi.fn((success) => {
      success({
        coords: { latitude: 18.55, longitude: 73.81, accuracy: 8.4 },
      });
    });
    Object.defineProperty(navigator, "geolocation", {
      value: { getCurrentPosition },
      configurable: true,
    });
    const submitSpy = vi
      .spyOn(trackingApi, "submitDriverLocation")
      .mockResolvedValue({
        recorded_at: "2026-12-29T10:00:00Z",
      });

    const { result, rerender } = renderHook(
      ({ activeOrder }) => useDriverLocationSharing({ activeOrder }),
      {
        initialProps: {
          activeOrder: { id: "ord-1", number: "ORD-001", status: "in_transit" },
        },
      },
    );

    await act(async () => {
      await Promise.resolve();
    });
    expect(submitSpy).toHaveBeenCalledTimes(1);
    expect(submitSpy).toHaveBeenCalledWith(
      expect.objectContaining({
        order_id: "ord-1",
        lat: 18.55,
        lng: 73.81,
      }),
    );
    expect(result.current.status).toBe("active");

    await act(async () => {
      vi.advanceTimersByTime(10000);
      await Promise.resolve();
    });
    expect(submitSpy).toHaveBeenCalledTimes(2);

    // Job delivered -> stops sending immediately
    rerender({
      activeOrder: { id: "ord-1", number: "ORD-001", status: "delivered" },
    });
    await act(async () => {
      vi.advanceTimersByTime(30000);
      await Promise.resolve();
    });
    expect(submitSpy).toHaveBeenCalledTimes(2);
    expect(result.current.isActiveJob).toBe(false);
  });

  it("handles geolocation permission denial gracefully in banner", async () => {
    const getCurrentPosition = vi.fn((_success, error) => {
      error({ code: 1, message: "Permission denied" });
    });
    Object.defineProperty(navigator, "geolocation", {
      value: { getCurrentPosition },
      configurable: true,
    });

    const { result } = renderHook(() =>
      useDriverLocationSharing({
        activeOrder: { id: "ord-2", number: "ORD-002", status: "assigned" },
      }),
    );

    await waitFor(() => {
      expect(result.current.status).toBe("denied");
      expect(result.current.permissionState).toBe("denied");
    });

    render(<DriverLocationBanner tracking={result.current} />);
    expect(screen.getByText(/Permission Denied/i)).toBeInTheDocument();
    expect(screen.getByText(/location access is required/i)).toBeInTheDocument();
  });

  it("computes bounded exponential backoff delay with jitter", () => {
    expect(
      computeBackoffDelayMs(0, { randomFn: () => 0.5, baseDelayMs: 1000, maxDelayMs: 30000 }),
    ).toBe(1000);
    expect(
      computeBackoffDelayMs(3, { randomFn: () => 0.5, baseDelayMs: 1000, maxDelayMs: 30000 }),
    ).toBe(8000);
    expect(
      computeBackoffDelayMs(10, { randomFn: () => 1.0, baseDelayMs: 1000, maxDelayMs: 30000 }),
    ).toBe(30000);
  });

  it("updates staff live map marker without duplicating markers and shows stale status", async () => {
    sessionStorage.setItem("swift_oms_access_token", "staff-jwt-token");
    const nowIso = new Date().toISOString();
    const staleIso = new Date(Date.now() - 5 * 60 * 1000).toISOString();

    vi.spyOn(trackingApi, "getLiveMapSnapshot").mockResolvedValue({
      generated_at: nowIso,
      stale_threshold_seconds: 120,
      items: [
        {
          driver_id: "d1",
          driver_name: "Kiran",
          vehicle_type: "van",
          vehicle_no: "MH12AA1111",
          status: "busy",
          lat: 18.55,
          lng: 73.8,
          last_seen_at: nowIso,
          active_order: { id: "o1", number: "ORD-1", status: "in_transit" },
        },
        {
          driver_id: "d2",
          driver_name: "Meera",
          vehicle_type: "car",
          vehicle_no: "MH12BB2222",
          status: "available",
          lat: 18.58,
          lng: 73.76,
          last_seen_at: staleIso,
          active_order: null,
        },
      ],
    });

    render(
      <MemoryRouter initialEntries={["/live-map"]}>
        <LiveMap />
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByTestId("map-driver-count")).toHaveTextContent("2");
    });
    expect(screen.getByTestId("map-driver-d2")).toHaveTextContent("stale");

    // Simulate WS open -> first-frame auth -> connection.ready -> live movement
    const ws = MockWebSocket.instances[0];
    act(() => {
      ws.triggerOpen();
    });
    expect(ws.sent[0]).toEqual({ type: "auth", token: "staff-jwt-token" });

    act(() => {
      ws.triggerMessage({
        type: "connection.ready",
        data: { channel: "staff", role: "admin" },
      });
      ws.triggerMessage({
        type: "driver.location_updated",
        data: {
          driver_id: "d1",
          driver_name: "Kiran",
          order_id: "o1",
          order_number: "ORD-1",
          order_status: "in_transit",
          lat: 18.5999,
          lng: 73.8888,
          recorded_at: new Date().toISOString(),
        },
      });
    });

    // Still 2 markers (updated in place, no duplicate created)
    expect(screen.getByTestId("map-driver-count")).toHaveTextContent("2");
    expect(screen.getByTestId("map-driver-d1")).toHaveTextContent("18.5999,73.8888");
  });

  it("reauthenticates on reconnect, refreshes snapshot after connection.ready, and stops on 4401", async () => {
    vi.useFakeTimers();
    let tokenValue = "initial-jwt";
    const onReconnected = vi.fn();
    const onMessage = vi.fn();
    const onTerminalClose = vi.fn();

    const { result, unmount } = renderHook(() =>
      useReconnectingWebSocket({
        url: "ws://localhost:8000/ws/staff",
        enabled: true,
        getAuthToken: () => tokenValue,
        onMessage,
        onReconnected,
        onTerminalClose,
        baseDelayMs: 500,
        maxDelayMs: 2000,
      }),
    );

    const ws1 = MockWebSocket.instances[0];
    act(() => {
      ws1.triggerOpen();
    });
    // Still connecting until server confirms connection.ready
    expect(result.current.status).toBe("connecting");
    expect(ws1.sent[0]).toEqual({ type: "auth", token: "initial-jwt" });

    // Staff event received before connection.ready is ignored
    act(() => {
      ws1.triggerMessage({ type: "driver.location_updated", data: { lat: 1 } });
    });
    expect(onMessage).not.toHaveBeenCalled();

    // Server confirms auth
    act(() => {
      ws1.triggerMessage({ type: "connection.ready", data: { role: "admin" } });
    });
    expect(result.current.status).toBe("connected");
    expect(onReconnected).not.toHaveBeenCalled();

    // Connection drops unexpectedly -> reconnects with refreshed token
    tokenValue = "refreshed-jwt";
    act(() => {
      ws1.close(1006, "network drop");
    });
    expect(result.current.status).toBe("reconnecting");

    act(() => {
      vi.advanceTimersByTime(1000);
    });
    expect(MockWebSocket.instances).toHaveLength(2);
    const ws2 = MockWebSocket.instances[1];
    act(() => {
      ws2.triggerOpen();
    });
    expect(ws2.sent[0]).toEqual({ type: "auth", token: "refreshed-jwt" });
    // Snapshot refresh waits until connection.ready
    expect(onReconnected).not.toHaveBeenCalled();

    act(() => {
      ws2.triggerMessage({ type: "connection.ready", data: { role: "admin" } });
    });
    expect(onReconnected).toHaveBeenCalledTimes(1);

    // Auth failure (4401) stops reconnect loop immediately
    act(() => {
      ws2.triggerMessage({
        type: "error",
        data: { code: 4401, message: "Access token has expired." },
      });
      ws2.close(4401, "Access token has expired.");
    });
    expect(result.current.status).toBe("closed");
    expect(onTerminalClose).toHaveBeenCalledWith(4401, "Access token has expired.");

    act(() => {
      vi.advanceTimersByTime(30000);
    });
    expect(MockWebSocket.instances).toHaveLength(2);

    unmount();
  });

  it("uses wss:// on HTTPS pages and never downgrades to insecure ws://", () => {
    const originalLocation = window.location;
    Object.defineProperty(window, "location", {
      value: { ...originalLocation, protocol: "https:", host: "oms.example.com" },
      configurable: true,
    });
    try {
      expect(trackingApi.buildWebSocketUrl("/ws/staff")).toBe(
        "wss://localhost:8000/ws/staff",
      );
    } finally {
      Object.defineProperty(window, "location", {
        value: originalLocation,
        configurable: true,
      });
    }
  });

  it("renders public tracking page in-transit, updates via WebSocket, and handles 404/410", async () => {
    vi.spyOn(trackingApi, "getPublicTracking").mockResolvedValue({
      tracking_code: "validcode12345678901234",
      order_number: "ORD-PUB-1",
      status: "in_transit",
      driver_first_name: "Kiran",
      driver_location: {
        lat: 18.55,
        lng: 73.81,
        recorded_at: "2026-12-29T10:00:00Z",
      },
      pickup: { label: "Hinjewadi, Pune", lat: 18.59, lng: 73.73 },
      drop: { label: "MG Road, Pune", lat: 18.51, lng: 73.87 },
      eta: {
        distance_km: 8.2,
        estimated_minutes: 17,
        estimated_arrival_at: "2026-12-29T10:17:00Z",
        method: "haversine_estimate",
        is_approximate: true,
        label: "Approx. 17 min",
      },
      timeline: [{ status: "in_transit", event_at: "2026-12-29T09:50:00Z" }],
      last_updated_at: "2026-12-29T10:00:00Z",
      expires_at: null,
      is_expired: false,
    });

    render(
      <MemoryRouter initialEntries={["/track/validcode12345678901234"]}>
        <Routes>
          <Route path="/track/:code" element={<PublicOrderTracking />} />
        </Routes>
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByText("ORD-PUB-1")).toBeInTheDocument();
    });
    expect(screen.getByText("Kiran")).toBeInTheDocument();
    expect(screen.getByText("Approx. 17 min")).toBeInTheDocument();
    expect(screen.getByTestId("map-driver-count")).toHaveTextContent("1");

    // Live order delivered event hides driver coordinates immediately
    const ws = MockWebSocket.instances[0];
    act(() => {
      ws.triggerOpen();
      ws.triggerMessage({
        type: "order.status_changed",
        data: {
          tracking_code: "validcode12345678901234",
          status: "delivered",
          event_at: "2026-12-29T10:15:00Z",
        },
      });
    });

    expect(screen.getByText(/Your order has been delivered/i)).toBeInTheDocument();
    expect(screen.getByTestId("map-driver-count")).toHaveTextContent("0");
  });

  it("renders friendly expired (410) and not-found (404) public tracking states", async () => {
    vi.spyOn(trackingApi, "getPublicTracking").mockRejectedValueOnce({
      response: { status: 410 },
    });

    const { unmount } = render(
      <MemoryRouter initialEntries={["/track/expiredcode1234567890"]}>
        <Routes>
          <Route path="/track/:code" element={<PublicOrderTracking />} />
        </Routes>
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByText("Tracking Link Expired")).toBeInTheDocument();
    });
    unmount();

    vi.spyOn(trackingApi, "getPublicTracking").mockRejectedValueOnce({
      response: { status: 404 },
    });

    render(
      <MemoryRouter initialEntries={["/track/missingcode1234567890"]}>
        <Routes>
          <Route path="/track/:code" element={<PublicOrderTracking />} />
        </Routes>
      </MemoryRouter>,
    );

    await waitFor(() => {
      expect(screen.getByText("Tracking Link Not Found")).toBeInTheDocument();
    });
  });
});
