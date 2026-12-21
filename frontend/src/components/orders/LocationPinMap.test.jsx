import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";

const mockMap = {
  fitBounds: vi.fn(),
  setView: vi.fn(),
  getZoom: vi.fn(() => 12),
  zoomIn: vi.fn(),
  zoomOut: vi.fn(),
};

let capturedMapEvents = {};

vi.mock("react-leaflet", () => ({
  MapContainer: ({ children, maxZoom }) => (
    <div data-testid="mock-leaflet-map" data-max-zoom={maxZoom}>
      {children}
    </div>
  ),
  TileLayer: ({ url, attribution, maxZoom }) => (
    <div
      data-testid="mock-tile-layer"
      data-url={url}
      data-max-zoom={maxZoom}
      dangerouslySetInnerHTML={{ __html: attribution }}
    />
  ),
  Marker: ({ position, draggable, eventHandlers, children }) => (
    <div
      data-testid="mock-marker"
      data-lat={position[0]}
      data-lng={position[1]}
      data-draggable={String(Boolean(draggable))}
      onClick={() =>
        eventHandlers?.dragend?.({
          target: {
            getLatLng: () => ({
              lat: position[0] + 0.01,
              lng: position[1] + 0.01,
            }),
          },
        })
      }
    >
      {children}
    </div>
  ),
  Popup: ({ children }) => <div data-testid="mock-popup">{children}</div>,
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

import LocationPinMap from "./LocationPinMap";

describe("LocationPinMap (Leaflet + Geoapify Tiles)", () => {
  beforeEach(() => {
    capturedMapEvents = {};
    vi.clearAllMocks();
  });

  it("displays an honest configuration message when VITE_GEOAPIFY_API_KEY is missing", () => {
    vi.stubEnv("VITE_GEOAPIFY_API_KEY", "");
    render(
      <LocationPinMap
        activeTarget="pickup"
        onChangeTarget={vi.fn()}
        onSelectPin={vi.fn()}
      />,
    );

    expect(
      screen.getByText(/Geoapify map tile key is not configured/i),
    ).toBeInTheDocument();
    expect(screen.queryByTestId("mock-tile-layer")).not.toBeInTheDocument();
  });

  it("renders Geoapify OSM Bright tile layer, required attribution, markers, polyline, click & drag", () => {
    vi.stubEnv("VITE_GEOAPIFY_API_KEY", "test-tile-key");
    const onSelectPin = vi.fn();

    render(
      <LocationPinMap
        activeTarget="drop"
        onChangeTarget={vi.fn()}
        pickupPin={{ lat: "18.520400", lng: "73.856700" }}
        dropPin={{ lat: "18.591300", lng: "73.738900" }}
        pickupAddress="Shivajinagar, Pune"
        dropAddress="Hinjewadi, Pune"
        routeGeometry={[
          [18.5204, 73.8567],
          [18.5913, 73.7389],
        ]}
        onSelectPin={onSelectPin}
      />,
    );

    const tileLayer = screen.getByTestId("mock-tile-layer");
    expect(tileLayer.dataset.url).toBe(
      "https://maps.geoapify.com/v1/tile/osm-bright/{z}/{x}/{y}.png?apiKey=test-tile-key",
    );
    expect(tileLayer.dataset.maxZoom).toBe("20");
    expect(tileLayer).toHaveTextContent(/Powered by Geoapify/i);
    expect(tileLayer).toHaveTextContent(/OpenMapTiles/i);
    expect(tileLayer).toHaveTextContent(/OpenStreetMap/i);

    const markers = screen.getAllByTestId("mock-marker");
    expect(markers).toHaveLength(2);
    expect(markers[0].dataset.draggable).toBe("true");
    expect(markers[1].dataset.draggable).toBe("true");

    expect(screen.getByTestId("mock-polyline")).toBeInTheDocument();

    // Map click triggers drop pin selection
    capturedMapEvents.click({
      latlng: { lat: 18.55, lng: 73.8 },
    });
    expect(onSelectPin).toHaveBeenCalledWith("drop", {
      lat: "18.550000",
      lng: "73.800000",
    });

    // Dragend on Pickup marker updates pickup coordinates
    fireEvent.click(markers[0]);
    expect(onSelectPin).toHaveBeenCalledWith("pickup", {
      lat: "18.530400",
      lng: "73.866700",
    });
  });
});
