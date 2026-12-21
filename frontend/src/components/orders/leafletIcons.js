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
