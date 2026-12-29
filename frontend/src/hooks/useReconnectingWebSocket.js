import { useCallback, useEffect, useRef, useState } from "react";

const DEFAULT_BASE_DELAY_MS = 1000;
const DEFAULT_MAX_DELAY_MS = 30000;
const DEFAULT_MAX_ATTEMPTS = 15;
const PING_INTERVAL_MS = 25000;

// Close codes where automatic reconnection MUST NOT be attempted.
// 4401 = unauthorized / expired / invalid auth
// 4403 = forbidden role
// 4404 = tracking link not found
// 4410 = tracking link expired
const TERMINAL_CLOSE_CODES = new Set([4401, 4403, 4404, 4410]);

export function computeBackoffDelayMs(
  attempt,
  {
    baseDelayMs = DEFAULT_BASE_DELAY_MS,
    maxDelayMs = DEFAULT_MAX_DELAY_MS,
    randomFn = Math.random,
  } = {},
) {
  const exponential = Math.min(maxDelayMs, baseDelayMs * 2 ** Math.max(0, attempt));
  const jitterFactor = 0.75 + randomFn() * 0.5;
  return Math.min(maxDelayMs, Math.round(exponential * jitterFactor));
}

export function useReconnectingWebSocket({
  url,
  enabled = true,
  getAuthToken = null,
  onMessage,
  onReconnected,
  onTerminalClose,
  maxAttempts = DEFAULT_MAX_ATTEMPTS,
  baseDelayMs = DEFAULT_BASE_DELAY_MS,
  maxDelayMs = DEFAULT_MAX_DELAY_MS,
}) {
  const [status, setStatus] = useState(enabled && url ? "connecting" : "idle");
  const [attemptCount, setAttemptCount] = useState(0);
  const [lastError, setLastError] = useState("");
  const [reconnectTick, setReconnectTick] = useState(0);

  const onMessageRef = useRef(onMessage);
  const onReconnectedRef = useRef(onReconnected);
  const onTerminalCloseRef = useRef(onTerminalClose);
  const getAuthTokenRef = useRef(getAuthToken);

  useEffect(() => {
    onMessageRef.current = onMessage;
  }, [onMessage]);

  useEffect(() => {
    onReconnectedRef.current = onReconnected;
  }, [onReconnected]);

  useEffect(() => {
    onTerminalCloseRef.current = onTerminalClose;
  }, [onTerminalClose]);

  useEffect(() => {
    getAuthTokenRef.current = getAuthToken;
  }, [getAuthToken]);

  const reconnectNow = useCallback(() => {
    setAttemptCount(0);
    setLastError("");
    setReconnectTick((prev) => prev + 1);
  }, []);

  useEffect(() => {
    if (!enabled || !url || typeof WebSocket === "undefined") {
      return undefined;
    }

    let disposed = false;
    let socket = null;
    let reconnectTimer = null;
    let pingTimer = null;
    let attempt = 0;
    let hasAuthenticatedOnce = false;
    let authenticatedThisSocket = false;
    let stoppedByTerminalCode = false;

    const requiresAuth = typeof getAuthTokenRef.current === "function";

    const clearTimers = () => {
      if (reconnectTimer) {
        clearTimeout(reconnectTimer);
        reconnectTimer = null;
      }
      if (pingTimer) {
        clearInterval(pingTimer);
        pingTimer = null;
      }
    };

    const startPingLoop = () => {
      if (pingTimer) clearInterval(pingTimer);
      pingTimer = setInterval(() => {
        if (socket && socket.readyState === WebSocket.OPEN) {
          try {
            socket.send(JSON.stringify({ type: "ping" }));
          } catch {
            // Ignore send error; onclose will manage reconnect.
          }
        }
      }, PING_INTERVAL_MS);
    };

    const markReady = () => {
      const wasReconnect = hasAuthenticatedOnce;
      hasAuthenticatedOnce = true;
      authenticatedThisSocket = true;
      attempt = 0;
      setAttemptCount(0);
      setLastError("");
      setStatus("connected");
      startPingLoop();

      if (wasReconnect) {
        onReconnectedRef.current?.();
      }
    };

    const connect = () => {
      if (disposed || stoppedByTerminalCode) return;

      authenticatedThisSocket = false;
      setStatus(hasAuthenticatedOnce ? "reconnecting" : "connecting");

      try {
        socket = new WebSocket(url);
      } catch {
        setStatus("disconnected");
        setLastError("Unable to open live connection.");
        return;
      }

      socket.onopen = () => {
        if (disposed) {
          socket.close();
          return;
        }

        if (requiresAuth) {
          const token = getAuthTokenRef.current?.();
          if (!token) {
            stoppedByTerminalCode = true;
            setStatus("closed");
            setLastError("Authentication required for live updates.");
            socket.close();
            return;
          }
          try {
            // Authenticate immediately via first message; never put JWT in URL.
            socket.send(JSON.stringify({ type: "auth", token }));
          } catch {
            // Close handler will manage reconnection if socket dropped.
          }
          // Wait for server "connection.ready" before marking connected.
          return;
        }

        markReady();
      };

      socket.onmessage = (event) => {
        if (disposed) return;
        let parsed;
        try {
          parsed = JSON.parse(event.data);
        } catch {
          return;
        }

        if (requiresAuth && parsed?.type === "connection.ready") {
          markReady();
          onMessageRef.current?.(parsed);
          return;
        }

        if (
          requiresAuth &&
          parsed?.type === "error" &&
          TERMINAL_CLOSE_CODES.has(parsed?.data?.code)
        ) {
          stoppedByTerminalCode = true;
          const safeMsg =
            typeof parsed?.data?.message === "string"
              ? parsed.data.message
              : "Authentication failed for live updates.";
          setLastError(safeMsg);
          setStatus("closed");
          onTerminalCloseRef.current?.(parsed.data.code, safeMsg);
          return;
        }

        // Do not deliver staff events before authentication completes.
        if (requiresAuth && !authenticatedThisSocket) {
          return;
        }

        onMessageRef.current?.(parsed);
      };

      socket.onerror = () => {
        if (disposed || stoppedByTerminalCode) return;
        setLastError("Live connection interrupted.");
      };

      socket.onclose = (event) => {
        if (pingTimer) {
          clearInterval(pingTimer);
          pingTimer = null;
        }
        if (disposed || stoppedByTerminalCode) return;

        const closeCode = event?.code;
        if (TERMINAL_CLOSE_CODES.has(closeCode)) {
          stoppedByTerminalCode = true;
          const safeReason =
            typeof event?.reason === "string" && event.reason
              ? event.reason
              : closeCode === 4401
                ? "Authentication failed. Please sign in again."
                : "Connection closed.";
          setLastError(safeReason);
          setStatus("closed");
          onTerminalCloseRef.current?.(closeCode, safeReason);
          return;
        }

        if (attempt >= maxAttempts) {
          setStatus("failed");
          setLastError("Unable to reconnect automatically. Try refreshing.");
          return;
        }

        const delayMs = computeBackoffDelayMs(attempt, {
          baseDelayMs,
          maxDelayMs,
        });
        attempt += 1;
        setAttemptCount(attempt);
        setStatus("reconnecting");

        reconnectTimer = setTimeout(() => {
          connect();
        }, delayMs);
      };
    };

    connect();

    return () => {
      disposed = true;
      clearTimers();
      if (socket) {
        socket.onopen = null;
        socket.onmessage = null;
        socket.onerror = null;
        socket.onclose = null;
        try {
          socket.close();
        } catch {
          // Ignore close errors during cleanup.
        }
      }
    };
  }, [url, enabled, maxAttempts, baseDelayMs, maxDelayMs, reconnectTick]);

  return {
    status: !enabled || !url || typeof WebSocket === "undefined" ? "idle" : status,
    attemptCount,
    lastError,
    reconnectNow,
  };
}

export default useReconnectingWebSocket;
