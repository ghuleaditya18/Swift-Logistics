import { useEffect, useId, useRef } from "react";
import { createPortal } from "react-dom";
import { X } from "lucide-react";

function Dialog({
  open,
  onClose,
  title,
  description,
  children,
  footer,
  size = "medium",
  closeOnOverlay = true,
  showCloseButton = true,
}) {
  const titleId = useId();
  const descriptionId = useId();

  const dialogRef = useRef(null);
  const onCloseRef = useRef(onClose);

  // Keep the latest close handler available to event listeners.
  useEffect(() => {
    onCloseRef.current = onClose;
  }, [onClose]);

  // Keyboard and focus management.
  useEffect(() => {
    if (!open) return;

    const previousActiveElement = document.activeElement;
    const previousOverflow = document.body.style.overflow;

    document.body.style.overflow = "hidden";

    const focusableSelector = [
      "a[href]",
      "button:not([disabled])",
      "input:not([disabled])",
      "select:not([disabled])",
      "textarea:not([disabled])",
      '[tabindex]:not([tabindex="-1"])',
    ].join(",");

    const focusableElements = () =>
      Array.from(
        dialogRef.current?.querySelectorAll(focusableSelector) || []
      ).filter((element) => element.getClientRects().length > 0);

    const firstElement = focusableElements()[0];
    (firstElement || dialogRef.current)?.focus();

    const handleKeyDown = (event) => {
      if (event.key === "Escape") {
        onCloseRef.current?.();
        return;
      }

      if (event.key !== "Tab") return;

      const elements = focusableElements();

      if (elements.length === 0) {
        event.preventDefault();
        dialogRef.current?.focus();
        return;
      }

      const first = elements[0];
      const last = elements[elements.length - 1];

      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (
        !event.shiftKey &&
        document.activeElement === last
      ) {
        event.preventDefault();
        first.focus();
      }
    };

    document.addEventListener("keydown", handleKeyDown);

    return () => {
      document.removeEventListener("keydown", handleKeyDown);
      document.body.style.overflow = previousOverflow;

      if (previousActiveElement instanceof HTMLElement) {
        previousActiveElement.focus();
      }
    };
  }, [open]);

  if (!open) return null;

  const handleOverlayClick = (event) => {
    if (
      closeOnOverlay &&
      event.target === event.currentTarget
    ) {
      onClose?.();
    }
  };

  return createPortal(
    <div
      className="dialog-overlay"
      onMouseDown={handleOverlayClick}
    >
      <section
        ref={dialogRef}
        className={`dialog dialog--${size}`}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        aria-describedby={description ? descriptionId : undefined}
        tabIndex={-1}
      >
        {/* Header */}
        <header className="dialog__header">

          <div className="dialog__heading">
            <h2 id={titleId}>{title}</h2>

            {description && (
              <p id={descriptionId}>{description}</p>
            )}
          </div>

          {showCloseButton && (
            <button
              type="button"
              className="dialog__close"
              onClick={onClose}
              aria-label="Close dialog"
            >
              <X size={20} />
            </button>
          )}

        </header>

        {/* Body */}
        <div className="dialog__body">
          {children}
        </div>

        {/* Footer */}
        {footer && (
          <footer className="dialog__footer">
            {footer}
          </footer>
        )}

      </section>
    </div>,
    document.body
  );
}

export default Dialog;