const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

export const isValidEmail = (value = "") =>
  EMAIL_PATTERN.test(String(value).trim());

export const validateEmailInput = (
  value = "",
  requiredMessage = "Email address is required.",
) => {
  const trimmed = String(value).trim();
  if (!trimmed) return requiredMessage;
  if (!isValidEmail(trimmed)) return "Enter a valid email address.";
  return "";
};

export const extractApiErrors = (
  error,
  fallback = "Unable to process request.",
) => {
  if (!error?.response) {
    return {
      message:
        "Unable to reach the server. Please verify the backend service is running.",
      fieldErrors: {},
    };
  }

  const { data } = error.response;
  const errorBody = data?.error;
  const fieldErrors = {};

  if (errorBody?.fields && typeof errorBody.fields === "object") {
    for (const [key, msg] of Object.entries(errorBody.fields)) {
      fieldErrors[key] = String(msg);
    }
  }

  const detailMessage = Array.isArray(data?.detail)
    ? data.detail.map((item) => item?.msg || "Validation error").join(", ")
    : typeof data?.detail === "string"
      ? data.detail
      : null;

  const message =
    errorBody?.message || detailMessage || error.message || fallback;

  return { message, fieldErrors };
};

export const getErrorMessage = (error, fallback = "Something went wrong.") =>
  extractApiErrors(error, fallback).message;

export const formatDateTime = (value, { includeSeconds = false } = {}) => {
  if (!value) return "—";

  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";

  const datePart = new Intl.DateTimeFormat("en-US", {
    month: "short",
    day: "2-digit",
    year: "numeric",
  }).format(date);

  const timePart = new Intl.DateTimeFormat("en-GB", {
    hour: "2-digit",
    minute: "2-digit",
    ...(includeSeconds ? { second: "2-digit" } : {}),
    hour12: false,
  }).format(date);

  return `${datePart} ${timePart}`;
};

export const formatFieldLabel = (key = "") =>
  String(key)
    .replace(/_/g, " ")
    .replace(/\b\w/g, (char) => char.toUpperCase());

export const formatCurrency = (amount, currencyCode = "INR") => {
  if (amount == null || amount === "") return "—";
  const numeric = Number(amount);
  if (Number.isNaN(numeric)) return "—";
  const symbol = currencyCode === "INR" ? "₹" : `${currencyCode} `;
  return `${symbol}${numeric.toFixed(2)}`;
};

export const getPageNumbers = (currentPage, totalPages) => {
  if (totalPages <= 5) {
    return Array.from({ length: totalPages }, (_, index) => index + 1);
  }

  if (currentPage <= 3) {
    return [1, 2, 3, 4, 5];
  }

  if (currentPage >= totalPages - 2) {
    return [
      totalPages - 4,
      totalPages - 3,
      totalPages - 2,
      totalPages - 1,
      totalPages,
    ];
  }

  return [
    currentPage - 2,
    currentPage - 1,
    currentPage,
    currentPage + 1,
    currentPage + 2,
  ];
};
