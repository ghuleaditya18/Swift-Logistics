export const MAX_PROOF_FILE_BYTES = 5 * 1024 * 1024;

const ALLOWED_PROOF_MIME_TYPES = new Set(["image/jpeg", "image/png"]);
const ALLOWED_PROOF_EXT_RE = /\.(jpe?g|png)$/i;

export function buildTelHref(phone) {
  const raw = String(phone || "").trim();
  if (!raw) return null;
  const cleaned = raw.replace(/[\s().-]+/g, "");
  if (!/^\+?[0-9]{7,15}$/.test(cleaned)) {
    return null;
  }
  return `tel:${encodeURIComponent(cleaned)}`;
}

export function buildMapNavigationUrl({ lat, lng, address } = {}) {
  const hasCoords =
    lat !== null &&
    lat !== undefined &&
    lng !== null &&
    lng !== undefined &&
    Number.isFinite(Number(lat)) &&
    Number.isFinite(Number(lng));

  const destination = hasCoords
    ? `${Number(lat)},${Number(lng)}`
    : String(address || "").trim();

  if (!destination) return null;
  return `https://www.google.com/maps/dir/?api=1&destination=${encodeURIComponent(destination)}`;
}

export function validateProofFileMetadata(file) {
  if (!file) {
    return "Please select a JPEG or PNG photo.";
  }

  if (file.size <= 0) {
    return "Selected file is empty.";
  }

  if (file.size > MAX_PROOF_FILE_BYTES) {
    return "Photo size must be 5 MB or smaller.";
  }

  const name = String(file.name || "");
  const type = String(file.type || "").toLowerCase();

  const hasValidExt = name ? ALLOWED_PROOF_EXT_RE.test(name) : false;
  const hasValidMime = type ? ALLOWED_PROOF_MIME_TYPES.has(type) : false;

  if (!hasValidMime && !hasValidExt) {
    return "Only JPEG, JPG, and PNG images are supported.";
  }

  if (type && !ALLOWED_PROOF_MIME_TYPES.has(type)) {
    return "Only JPEG, JPG, and PNG images are supported.";
  }

  if (name && !hasValidExt) {
    return "Only JPEG, JPG, and PNG images are supported.";
  }

  return "";
}

export async function validateProofImageSignature(file) {
  if (!file || typeof file.slice !== "function" || typeof file.slice(0, 16).arrayBuffer !== "function") {
    return "";
  }

  try {
    const buffer = await file.slice(0, 16).arrayBuffer();
    const bytes = new Uint8Array(buffer);
    if (bytes.length < 4) {
      return "Selected file is not a valid JPEG or PNG image.";
    }

    const isPng =
      bytes.length >= 8 &&
      bytes[0] === 0x89 &&
      bytes[1] === 0x50 &&
      bytes[2] === 0x4e &&
      bytes[3] === 0x47 &&
      bytes[4] === 0x0d &&
      bytes[5] === 0x0a &&
      bytes[6] === 0x1a &&
      bytes[7] === 0x0a;

    const isJpeg =
      bytes[0] === 0xff && bytes[1] === 0xd8 && bytes[2] === 0xff;

    if (!isPng && !isJpeg) {
      return "File content must be a valid JPEG or PNG image.";
    }

    return "";
  } catch {
    return "";
  }
}

export function getDriverStatusBadgeClasses(status) {
  if (status === "available") {
    return "border-emerald-200 bg-emerald-50 text-emerald-800";
  }
  if (status === "busy") {
    return "border-amber-200 bg-amber-50 text-amber-800";
  }
  return "border-slate-200 bg-slate-100 text-slate-700";
}
