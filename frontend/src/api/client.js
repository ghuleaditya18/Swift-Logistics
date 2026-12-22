import axios from "axios";

// --------------------------------------------------
// API BASE CONFIGURATION
// --------------------------------------------------
// Development connects directly to FastAPI at http://localhost:8000/api/v1.
// Production Docker Nginx proxies relative /api/v1 to the backend container.

const apiOrigin =
  import.meta.env.VITE_API_BASE_URL ??
  (import.meta.env.DEV ? "http://localhost:8000" : "");

export const API_BASE_URL = `${apiOrigin.replace(/\/+$/, "")}/api/v1`;

// --------------------------------------------------
// SESSION-BASED TOKEN STORAGE (DEVELOPMENT)
// --------------------------------------------------
// Security note: sessionStorage isolates tokens to the browser tab session
// and clears them when the tab closes, avoiding long-lived localStorage persistence.
// However, any browser storage accessible to JavaScript remains vulnerable to XSS
// and is NOT a production-grade substitute for HttpOnly, Secure, SameSite cookies.

const ACCESS_TOKEN_KEY = "swift_oms_access_token";
const REFRESH_TOKEN_KEY = "swift_oms_refresh_token";
const LEGACY_ACCESS_TOKEN_KEY = "access_token";

export const getAccessToken = () =>
  sessionStorage.getItem(ACCESS_TOKEN_KEY);

export const getRefreshToken = () =>
  sessionStorage.getItem(REFRESH_TOKEN_KEY);

export const setTokens = (accessToken, refreshToken) => {
  if (accessToken) {
    sessionStorage.setItem(ACCESS_TOKEN_KEY, accessToken);
  }
  if (refreshToken) {
    sessionStorage.setItem(REFRESH_TOKEN_KEY, refreshToken);
  }
};

export const clearTokens = () => {
  sessionStorage.removeItem(ACCESS_TOKEN_KEY);
  sessionStorage.removeItem(REFRESH_TOKEN_KEY);
  localStorage.removeItem(LEGACY_ACCESS_TOKEN_KEY);
};

// Registered by AuthContext so failed token refresh clears React session state.
let authFailureHandler = null;

export const registerAuthFailureHandler = (handler) => {
  authFailureHandler = handler;
  return () => {
    if (authFailureHandler === handler) {
      authFailureHandler = null;
    }
  };
};

// --------------------------------------------------
// AXIOS INSTANCE & INTERCEPTORS
// --------------------------------------------------

export const api = axios.create({
  baseURL: API_BASE_URL,
  timeout: 15000,
  headers: {
    "Content-Type": "application/json",
  },
});

const PUBLIC_AUTH_PATHS = ["/auth/login", "/auth/refresh"];

const isAuthEndpoint = (url = "", paths = PUBLIC_AUTH_PATHS) =>
  paths.some((path) => url.includes(path));

// Attach Bearer access token automatically to protected API requests.
api.interceptors.request.use(
  (config) => {
    if (typeof FormData !== "undefined" && config.data instanceof FormData) {
      if (typeof config.headers?.delete === "function") {
        config.headers.delete("Content-Type");
      } else if (config.headers) {
        delete config.headers["Content-Type"];
      }
    }
    if (!isAuthEndpoint(config.url)) {
      const token = getAccessToken();
      if (token) {
        config.headers = config.headers || {};
        config.headers.Authorization = `Bearer ${token}`;
      }
    }
    return config;
  },
  (error) => Promise.reject(error),
);

let refreshPromise = null;

const performTokenRefresh = async () => {
  const currentRefreshToken = getRefreshToken();
  if (!currentRefreshToken) {
    throw new Error("No refresh token available.");
  }

  // Use bare axios so refresh failures never re-enter this interceptor.
  const response = await axios.post(
    `${API_BASE_URL}/auth/refresh`,
    { refresh_token: currentRefreshToken },
    {
      timeout: 15000,
      headers: { "Content-Type": "application/json" },
    },
  );

  const { access_token: newAccessToken, refresh_token: newRefreshToken } =
    response.data;

  setTokens(newAccessToken, newRefreshToken);
  return newAccessToken;
};

api.interceptors.response.use(
  (response) => response,
  async (error) => {
    const originalRequest = error.config;
    const status = error.response?.status;

    const shouldAttemptRefresh =
      status === 401 &&
      originalRequest &&
      !originalRequest._retry &&
      !isAuthEndpoint(originalRequest.url, [
        "/auth/login",
        "/auth/refresh",
        "/auth/logout",
      ]) &&
      Boolean(getRefreshToken());

    if (!shouldAttemptRefresh) {
      return Promise.reject(error);
    }

    originalRequest._retry = true;

    try {
      if (!refreshPromise) {
        refreshPromise = performTokenRefresh().finally(() => {
          refreshPromise = null;
        });
      }

      const newAccessToken = await refreshPromise;

      originalRequest.headers = originalRequest.headers || {};
      originalRequest.headers.Authorization = `Bearer ${newAccessToken}`;

      return api(originalRequest);
    } catch (refreshError) {
      clearTokens();
      if (typeof authFailureHandler === "function") {
        authFailureHandler();
      }
      return Promise.reject(refreshError);
    }
  },
);

export default api;
