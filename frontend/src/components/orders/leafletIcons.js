import L from "leaflet";
import markerIcon2x from "leaflet/dist/images/marker-icon-2x.png";
import markerIcon from "leaflet/dist/images/marker-icon.png";
import markerShadow from "leaflet/dist/images/marker-shadow.png";

// Resolve default Leaflet marker icon URLs cleanly for Vite production bundles
L.Icon.Default.mergeOptions({
  iconRetinaUrl: markerIcon2x,
  iconUrl: markerIcon,
  shadowUrl: markerShadow,
});

function buildPinHtml(label, bgColor, textColor) {
  return `
    <div style="display:flex;flex-direction:column;align-items:center;transform:translate(-50%,-100%);pointer-events:auto;">
      <span style="padding:2px 8px;border-radius:9999px;background:${bgColor};color:${textColor};border:2px solid #ffffff;font-size:11px;font-weight:700;line-height:1.25;white-space:nowrap;box-shadow:0 2px 6px rgba(17,26,51,0.28);">
        ${label}
      </span>
      <span style="width:12px;height:12px;margin-top:2px;border-radius:9999px;background:${bgColor};border:2px solid #ffffff;box-shadow:0 2px 4px rgba(17,26,51,0.32);"></span>
    </div>
  `;
}

export function createPickupMarkerIcon() {
  return L.divIcon({
    className: "swift-leaflet-pin swift-leaflet-pin--pickup",
    html: buildPinHtml("Pickup", "#3144D3", "#FFFFFF"),
    iconSize: [0, 0],
    iconAnchor: [0, 0],
    popupAnchor: [0, -34],
  });
}

export function createDropMarkerIcon() {
  return L.divIcon({
    className: "swift-leaflet-pin swift-leaflet-pin--drop",
    html: buildPinHtml("Drop", "#FFB238", "#111A33"),
    iconSize: [0, 0],
    iconAnchor: [0, 0],
    popupAnchor: [0, -34],
  });
}

function escapeHtml(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

export function createDriverMarkerIcon({
  label = "Driver",
  freshness = "fresh",
  selected = false,
} = {}) {
  const colors = {
    fresh: { bg: "#10B981", text: "#FFFFFF", ring: "rgba(16,185,129,0.28)" },
    delayed: { bg: "#F59E0B", text: "#111A33", ring: "rgba(245,158,11,0.28)" },
    stale: { bg: "#64748B", text: "#FFFFFF", ring: "rgba(100,116,139,0.24)" },
    no_location: { bg: "#94A3B8", text: "#FFFFFF", ring: "rgba(148,163,184,0.2)" },
  };
  const palette = colors[freshness] || colors.fresh;
  const borderColor = selected ? "#3144D3" : "#FFFFFF";
  const ringStyle = selected ? `box-shadow:0 0 0 4px rgba(49,68,211,0.28),0 2px 6px rgba(17,26,51,0.32);` : `box-shadow:0 0 0 4px ${palette.ring},0 2px 6px rgba(17,26,51,0.28);`;
  const safeLabel = escapeHtml(label);

  return L.divIcon({
    className: `swift-leaflet-pin swift-leaflet-pin--driver swift-leaflet-pin--${freshness}`,
    html: `
      <div style="display:flex;flex-direction:column;align-items:center;transform:translate(-50%,-100%);pointer-events:auto;">
        <span style="padding:2px 8px;border-radius:9999px;background:${palette.bg};color:${palette.text};border:2px solid ${borderColor};font-size:11px;font-weight:700;line-height:1.25;white-space:nowrap;${ringStyle}">
          ${safeLabel}
        </span>
        <span style="width:12px;height:12px;margin-top:2px;border-radius:9999px;background:${palette.bg};border:2px solid ${borderColor};box-shadow:0 2px 4px rgba(17,26,51,0.32);"></span>
      </div>
    `,
    iconSize: [0, 0],
    iconAnchor: [0, 0],
    popupAnchor: [0, -34],
  });
}
