import { useEffect, useState } from "react";
import { AlertCircle, CheckCircle2, RotateCcw, X } from "lucide-react";

/**
 * Floating viewport-pinned toast notification scoped to the Orders page.
 * Remains visible regardless of vertical scroll position and auto-dismisses
 * after at least 3 seconds (paused on hover or focus).
 */
function OrdersToast({ toast, onDismiss, onUndo, undoBusy = false }) {
  const [paused, setPaused] = useState(false);

  const durationMs = Math.max(3000, toast?.durationMs || 4000);
  const isError = toast?.tone === "error";
  const hasUndo = Boolean(toast?.undoOrderIds?.length && onUndo);

  useEffect(() => {
    if (!toast || paused || undoBusy) return undefined;
    const timer = window.setTimeout(() => {
      onDismiss();
    }, durationMs);
    return () => window.clearTimeout(timer);
  }, [toast, durationMs, paused, undoBusy, onDismiss]);

  if (!toast) return null;

  return (
    <div
      className="orders-toast-region"
      aria-live={isError ? "assertive" : "polite"}
    >
      <div
        role={isError ? "alert" : "status"}
        className={`orders-toast ${isError ? "orders-toast--error" : "orders-toast--success"}`}
        onMouseEnter={() => setPaused(true)}
        onMouseLeave={() => setPaused(false)}
        onFocus={() => setPaused(true)}
        onBlur={(event) => {
          if (!event.currentTarget.contains(event.relatedTarget)) {
            setPaused(false);
          }
        }}
      >
        <span className="orders-toast__icon" aria-hidden="true">
          {isError ? <AlertCircle size={17} /> : <CheckCircle2 size={17} />}
        </span>

        <div className="orders-toast__body">
          <p className="orders-toast__message">{toast.message}</p>
        </div>

        <div className="orders-toast__actions">
          {hasUndo && (
            <button
              type="button"
              disabled={undoBusy}
              onClick={() => onUndo(toast)}
              className="orders-toast__undo"
            >
              <RotateCcw size={13} aria-hidden="true" />
              <span>{undoBusy ? "Restoring..." : "Undo"}</span>
            </button>
          )}
          <button
            type="button"
            onClick={onDismiss}
            className="orders-toast__close"
            aria-label={toast.dismissLabel || "Dismiss notification"}
          >
            <X size={15} aria-hidden="true" />
          </button>
        </div>

        {!paused && !undoBusy && (
          <span
            className="orders-toast__progress"
            style={{ animationDuration: `${durationMs}ms` }}
            aria-hidden="true"
          />
        )}
      </div>
    </div>
  );
}

export default OrdersToast;
