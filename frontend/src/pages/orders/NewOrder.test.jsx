import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import {
  render,
  screen,
  fireEvent,
  waitFor,
  act,
} from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";

let capturedMapEvents = {};

const mockMap = {
  fitBounds: vi.fn(),
  setView: vi.fn(),
  getZoom: vi.fn(() => 12),
  zoomIn: vi.fn(),
  zoomOut: vi.fn(),
};

vi.mock("react-leaflet", () => ({
  MapContainer: ({ children }) => (
    <div data-testid="mock-leaflet-map">{children}</div>
  ),
  TileLayer: ({ url, attribution }) => (
    <div
      data-testid="mock-tile-layer"
      data-url={url}
      dangerouslySetInnerHTML={{ __html: attribution }}
    />
  ),
  Marker: ({ position, eventHandlers, children }) => (
    <div
      data-testid="mock-marker"
      data-lat={position[0]}
      data-lng={position[1]}
      onClick={() =>
        eventHandlers?.dragend?.({
          target: {
            getLatLng: () => ({ lat: 13.0827, lng: 80.2707 }),
          },
        })
      }
    >
      {children}
    </div>
  ),
  Popup: ({ children }) => <div>{children}</div>,
  Polyline: ({ positions }) => (
    <div
      data-testid="mock-polyline"
      data-points={JSON.stringify(positions)}
    />
  ),
  useMap: () => mockMap,
  useMapEvents: (handlers) => {
    capturedMapEvents = handlers;
    return null;
  },
}));

const mockNavigate = vi.fn();

vi.mock("react-router-dom", async () => {
  const actual = await vi.importActual("react-router-dom");
  return {
    ...actual,
    useNavigate: () => mockNavigate,
  };
});

import NewOrder from "./NewOrder";
import * as ordersApi from "../../api/orders";

function renderNewOrder() {
  return render(
    <MemoryRouter>
      <NewOrder />
    </MemoryRouter>,
  );
}

describe("NewOrder Leaflet & Geoapify Synchronization", () => {
  beforeEach(() => {
    vi.stubEnv("VITE_GEOAPIFY_API_KEY", "test-tile-key");
    capturedMapEvents = {};
    mockNavigate.mockReset();

    vi.spyOn(ordersApi, "getLocationConfig").mockResolvedValue({
      country_code: "+91",
      region_codes: ["in"],
    });
    vi.spyOn(ordersApi, "lookupCustomerByPhone").mockResolvedValue({
      found: false,
      customer_phone: "+919876543210",
    });
    vi.spyOn(ordersApi, "quoteOrder").mockResolvedValue({
      distance_km: "12.40",
      distance_source: "geoapify_routing",
      provider_name: "geoapify",
      fallback_used: false,
      duration_seconds: 1440,
      routing_mode: "drive",
      traffic_model: "approximated",
      travel_time_label: "Estimated car travel time",
      route_geometry: [
        [18.5204, 73.8567],
        [18.5913, 73.7389],
      ],
      currency_code: "INR",
      base_amount: "5.00",
      rate_per_km: "1.50",
      distance_amount: "18.60",
      free_weight_kg: "5.00",
      weight_kg: "8.00",
      rate_per_kg: "0.50",
      weight_amount: "1.50",
      subtotal: "25.10",
      tax_rate: "0.1800",
      tax: "4.52",
      final_total: "29.62",
    });
    vi.spyOn(ordersApi, "createOrder").mockResolvedValue({
      id: "ord-1",
      number: "ORD-20261221-0001",
      tracking_code: "trk-123",
      total: "25.10",
    });
  });

  afterEach(() => {
    vi.restoreAllMocks();
    delete navigator.geolocation;
  });

  it("updates Pickup & Drop from Geoapify autocomplete, refreshes quote & polyline, and rejects stale edits", async () => {
    const searchSpy = vi
      .spyOn(ordersApi, "searchLocations")
      .mockImplementation(async (query) => {
        if (query.includes("Pickup")) {
          return {
            configured: true,
            provider: "geoapify",
            suggestions: [
              {
                address: "Pickup Hub, Shivajinagar, Pune, India",
                primary_text: "Pickup Hub",
                secondary_text: "Shivajinagar, Pune, India",
                lat: "18.530800",
                lng: "73.847500",
                place_id: "geo-p1",
              },
            ],
          };
        }
        return {
          configured: true,
          provider: "geoapify",
          suggestions: [
            {
              address: "Drop Hub, Hinjewadi, Pune, India",
              primary_text: "Drop Hub",
              secondary_text: "Hinjewadi, Pune, India",
              lat: "18.591300",
              lng: "73.738900",
              place_id: "geo-d1",
            },
          ],
        };
      });

    renderNewOrder();

    const pickupInput = screen.getByLabelText(/Pickup Address/i);
    fireEvent.change(pickupInput, { target: { value: "Pickup Hub" } });

    await waitFor(() => {
      expect(searchSpy).toHaveBeenCalledWith("Pickup Hub", 5, "autocomplete");
      expect(screen.getByText("Pickup Hub")).toBeInTheDocument();
    });
    fireEvent.click(screen.getByText("Pickup Hub"));

    expect(pickupInput).toHaveValue("Pickup Hub, Shivajinagar, Pune, India");
    expect(
      screen.getByText(/Pickup location coordinates confirmed/i),
    ).toBeInTheDocument();

    const dropInput = screen.getByLabelText(/Drop Address/i);
    fireEvent.change(dropInput, { target: { value: "Drop Hub" } });

    await waitFor(() => expect(screen.getByText("Drop Hub")).toBeInTheDocument());
    fireEvent.click(screen.getByText("Drop Hub"));

    await waitFor(() => {
      expect(dropInput).toHaveValue("Drop Hub, Hinjewadi, Pune, India");
      expect(ordersApi.quoteOrder).toHaveBeenCalledWith({
        pickup_lat: "18.530800",
        pickup_lng: "73.847500",
        drop_lat: "18.591300",
        drop_lng: "73.738900",
        weight_kg: "1.0",
      });
    });

    expect(await screen.findByText(/Geoapify Routing/i)).toBeInTheDocument();
    expect(
      screen.getByText(/Estimated car travel time: 24 mins/i),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/Approximated traffic model \(not live traffic\)/i),
    ).toBeInTheDocument();
    expect(screen.getByText("₹25.10")).toBeInTheDocument();
    expect(screen.getByTestId("mock-polyline")).toBeInTheDocument();

    // Editing an already-confirmed address clears stale coordinates and blocks Save Order
    fireEvent.change(pickupInput, { target: { value: "Modified Street" } });
    expect(screen.getByText(/Coordinates unconfirmed/i)).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText(/Phone Number/i), {
      target: { value: "+919876543210" },
    });
    fireEvent.change(screen.getByLabelText(/Customer Name/i), {
      target: { value: "Asha Rao" },
    });
    fireEvent.change(screen.getByLabelText(/Parcel Description/i), {
      target: { value: "Electronics box" },
    });

    fireEvent.click(screen.getByRole("button", { name: /Save Order/i }));
    expect(
      await screen.findByText(
        /Confirm pickup coordinates by selecting a suggestion/i,
      ),
    ).toBeInTheDocument();
    expect(ordersApi.createOrder).not.toHaveBeenCalled();
  });

  it("handles map clicks, marker dragging, and protects against stale reverse geocoding responses", async () => {
    let resolveFirst;
    let resolveSecond;

    vi.spyOn(ordersApi, "reverseGeocodeLocation")
      .mockImplementationOnce(
        () =>
          new Promise((res) => {
            resolveFirst = res;
          }),
      )
      .mockImplementationOnce(
        () =>
          new Promise((res) => {
            resolveSecond = res;
          }),
      )
      .mockResolvedValueOnce({
        found: true,
        address: "Dragged Pickup Address, Chennai",
        place_id: "rev-drag",
      });

    renderNewOrder();
    await waitFor(() =>
      expect(screen.getByTestId("mock-leaflet-map")).toBeInTheDocument(),
    );

    act(() => {
      capturedMapEvents.click({ latlng: { lat: 12.9, lng: 77.5 } });
      capturedMapEvents.click({ latlng: { lat: 13.0, lng: 80.2 } });
    });

    await act(async () => {
      resolveSecond({
        found: true,
        address: "Newer Pickup Street, Chennai",
        place_id: "rev-new",
      });
    });

    await waitFor(() => {
      expect(screen.getByLabelText(/Pickup Address/i)).toHaveValue(
        "Newer Pickup Street, Chennai",
      );
    });

    // Out-of-order older reverse geocode resolves later and must be ignored
    await act(async () => {
      resolveFirst({
        found: true,
        address: "Stale Old Street",
        place_id: "rev-stale",
      });
    });

    expect(screen.getByLabelText(/Pickup Address/i)).toHaveValue(
      "Newer Pickup Street, Chennai",
    );

    // Dragging the pickup marker invokes reverse geocode and updates Pickup Address
    const markers = screen.getAllByTestId("mock-marker");
    await act(async () => {
      fireEvent.click(markers[0]);
    });

    await waitFor(() => {
      expect(screen.getByLabelText(/Pickup Address/i)).toHaveValue(
        "Dragged Pickup Address, Chennai",
      );
    });
  });

  it("handles Use My Current Location permission detection, single retry, position unavailable, accuracy display, and coordinate preservation", async () => {
    const mockGetCurrentPosition = vi.fn();
    Object.defineProperty(navigator, "geolocation", {
      configurable: true,
      value: { getCurrentPosition: mockGetCurrentPosition },
    });

    vi.spyOn(ordersApi, "reverseGeocodeLocation")
      .mockResolvedValueOnce({
        found: true,
        address: "Live GPS Street, Hyderabad",
        place_id: "rev-gps",
      })
      .mockResolvedValueOnce({
        found: false,
        address: null,
        message: "No street address was found at these coordinates.",
      });

    renderNewOrder();

    // Browser Permissions API reports denied -> surfaces clear message without calling getCurrentPosition
    Object.defineProperty(navigator, "permissions", {
      configurable: true,
      value: {
        query: vi.fn().mockResolvedValueOnce({ state: "denied" }),
      },
    });
    fireEvent.click(
      screen.getByRole("button", { name: /Use My Current Location/i }),
    );
    expect(
      await screen.findByText(/Browser location permission is denied/i),
    ).toBeInTheDocument();
    expect(mockGetCurrentPosition).not.toHaveBeenCalled();

    // Reset permissions to prompt
    Object.defineProperty(navigator, "permissions", {
      configurable: true,
      value: {
        query: vi.fn().mockResolvedValue({ state: "prompt" }),
      },
    });

    // Permission denied callback (code 1) does not retry
    mockGetCurrentPosition.mockImplementationOnce((_, errCb) =>
      errCb({ code: 1 }),
    );
    fireEvent.click(
      screen.getByRole("button", { name: /Use My Current Location/i }),
    );
    expect(
      await screen.findByText(/Location permission denied by browser/i),
    ).toBeInTheDocument();
    expect(mockGetCurrentPosition).toHaveBeenCalledTimes(1);

    // Timeout (code 3) triggers single retry -> if retry also times out, shows timeout error
    mockGetCurrentPosition
      .mockImplementationOnce((_, errCb) => errCb({ code: 3 }))
      .mockImplementationOnce((_, errCb) => errCb({ code: 3 }));
    fireEvent.click(
      screen.getByRole("button", { name: /Use My Current Location/i }),
    );
    expect(
      await screen.findByText(/Current location request timed out/i),
    ).toBeInTheDocument();
    expect(mockGetCurrentPosition).toHaveBeenCalledTimes(3);

    // Position unavailable (code 2) first attempt, then single safe retry succeeds with accuracy
    mockGetCurrentPosition
      .mockImplementationOnce((_, errCb) => errCb({ code: 2 }))
      .mockImplementationOnce((okCb) =>
        okCb({ coords: { latitude: 17.385, longitude: 78.4867, accuracy: 28 } }),
      );
    fireEvent.click(
      screen.getByRole("button", { name: /Use My Current Location/i }),
    );
    await waitFor(() => {
      expect(screen.getByLabelText(/Pickup Address/i)).toHaveValue(
        "Live GPS Street, Hyderabad",
      );
      expect(screen.getByText(/±28 m accuracy/i)).toBeInTheDocument();
      expect(screen.getByText(/17\.38500° N, 78\.48670° E/)).toBeInTheDocument();
    });

    // Failed subsequent geolocation (code 2 twice) preserves previously confirmed pickup coordinates
    mockGetCurrentPosition
      .mockImplementationOnce((_, errCb) => errCb({ code: 2 }))
      .mockImplementationOnce((_, errCb) => errCb({ code: 2 }));
    fireEvent.click(
      screen.getByRole("button", { name: /Use My Current Location/i }),
    );
    expect(
      await screen.findByText(/Device location is unavailable/i),
    ).toBeInTheDocument();
    expect(screen.getByLabelText(/Pickup Address/i)).toHaveValue(
      "Live GPS Street, Hyderabad",
    );
    expect(screen.getByText(/17\.38500° N, 78\.48670° E/)).toBeInTheDocument();

    // Reverse geocoding failure keeps new coordinates, clears old address, allows manual fallback
    mockGetCurrentPosition.mockImplementationOnce((okCb) =>
      okCb({ coords: { latitude: 19.076, longitude: 72.8777, accuracy: 15 } }),
    );
    fireEvent.click(
      screen.getByRole("button", { name: /Use My Current Location/i }),
    );
    await waitFor(() => {
      expect(screen.getByLabelText(/Pickup Address/i)).toHaveValue("");
      expect(
        screen.getAllByText(/19\.07600° N, 72\.87770° E/).length,
      ).toBeGreaterThan(0);
      expect(
        screen.getByText(/No street address was found/i),
      ).toBeInTheDocument();
    });

    fireEvent.change(screen.getByLabelText(/Pickup Address/i), {
      target: { value: "Manual Fallback Hub, Mumbai" },
    });
    expect(
      screen.getByText(/Pickup location coordinates confirmed/i),
    ).toBeInTheDocument();

    delete navigator.permissions;
  });
});
