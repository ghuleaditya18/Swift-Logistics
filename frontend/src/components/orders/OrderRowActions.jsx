import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { Eye, History, MoreVertical, RotateCcw } from "lucide-react";

import Button from "../common/Button";
import { getAllowedStatusActions } from "./orderStatusUtils";

function OrderRowActions({
  order,
  role,
  disabled = false,
  isArchivedView = false,
  onSelectAction,
  onViewDetails,
  onEditOrder,
  onArchiveOrder,
  onRestoreOrder,
  onOpenHistory,
}) {
  const isStaff = role === "admin" || role === "dispatcher";
  const actions = isArchivedView ? [] : getAllowedStatusActions(order, role);
  const primaryAction = actions[0] || null;

  // Build More (⋮) menu items per role and order status
  const menuItems = [];
  if (!isArchivedView) {
    if (order.status === "pending" && isStaff) {
      menuItems.push({
        key: "edit",
        label: "Edit Order",
        variant: "default",
        onSelect: () => onEditOrder?.(order),
      });
    }
    for (const sec of actions.slice(1)) {
      menuItems.push({
        key: sec.key,
        label: sec.key === "cancel" ? "Cancel Order" : sec.label,
        variant: sec.variant,
        onSelect: () => onSelectAction?.(order, sec),
      });
    }
    if (order.status === "cancelled" && isStaff) {
      menuItems.push({
        key: "archive",
        label: "Archive Order",
        variant: "danger",
        onSelect: () => onArchiveOrder?.(order),
      });
    }
  }

  const maxRetriesReached =
    !isArchivedView &&
    order.status === "failed" &&
    Number(order.retry_count || 0) >= 3;

  const [menuOpen, setMenuOpen] = useState(false);
  const [menuPos, setMenuPos] = useState({ top: 0, left: 0, openUp: false });
  const triggerRef = useRef(null);
  const menuRef = useRef(null);

  const openMenu = () => {
    const rect = triggerRef.current?.getBoundingClientRect();
    if (rect) {
      const spaceBelow = window.innerHeight - rect.bottom;
      const estimatedMenuHeight = menuItems.length * 38 + 16;
      const openUp =
        spaceBelow < estimatedMenuHeight && rect.top > estimatedMenuHeight;
      const left = Math.min(
        Math.max(8, rect.right - 176),
        window.innerWidth - 184,
      );
      setMenuPos({
        top: openUp ? rect.top - 6 : rect.bottom + 6,
        left,
        openUp,
      });
    }
    setMenuOpen(true);
  };

  useEffect(() => {
    if (!menuOpen) return undefined;

    const focusTimer = window.setTimeout(() => {
      const firstItem = menuRef.current?.querySelector('[role="menuitem"]');
      firstItem?.focus();
    }, 0);

    const handlePointerDown = (event) => {
      if (
        menuRef.current?.contains(event.target) ||
        triggerRef.current?.contains(event.target)
      ) {
        return;
      }
      setMenuOpen(false);
    };

    const handleKeyDown = (event) => {
      if (event.key === "Escape") {
        event.preventDefault();
        setMenuOpen(false);
        triggerRef.current?.focus();
        return;
      }

      if (!menuRef.current) return;
      const items = Array.from(
        menuRef.current.querySelectorAll('[role="menuitem"]'),
      );
      if (items.length === 0) return;

      const currentIndex = items.indexOf(document.activeElement);
      if (event.key === "ArrowDown") {
        event.preventDefault();
        items[(currentIndex + 1) % items.length]?.focus();
      } else if (event.key === "ArrowUp") {
        event.preventDefault();
        items[(currentIndex - 1 + items.length) % items.length]?.focus();
      } else if (event.key === "Home") {
        event.preventDefault();
        items[0]?.focus();
      } else if (event.key === "End") {
        event.preventDefault();
        items[items.length - 1]?.focus();
      } else if (event.key === "Tab") {
        setMenuOpen(false);
      }
    };

    const handleReposition = () => setMenuOpen(false);

    document.addEventListener("mousedown", handlePointerDown);
    document.addEventListener("keydown", handleKeyDown);
    window.addEventListener("scroll", handleReposition, true);
    window.addEventListener("resize", handleReposition);

    return () => {
      window.clearTimeout(focusTimer);
      document.removeEventListener("mousedown", handlePointerDown);
      document.removeEventListener("keydown", handleKeyDown);
      window.removeEventListener("scroll", handleReposition, true);
      window.removeEventListener("resize", handleReposition);
    };
  }, [menuOpen]);

  return (
    <div className="orders-row-actions">
      {isArchivedView && isStaff && (
        <Button
          type="button"
          size="small"
          variant="secondary"
          disabled={disabled}
          onClick={() => onRestoreOrder?.(order)}
          className="orders-action-primary"
        >
          <RotateCcw size={12} aria-hidden="true" />
          <span>Restore</span>
        </Button>
      )}

      {!isArchivedView && primaryAction && (
        <Button
          type="button"
          size="small"
          variant={primaryAction.variant}
          disabled={disabled}
          onClick={() => onSelectAction(order, primaryAction)}
          className="orders-action-primary"
        >
          {primaryAction.label}
        </Button>
      )}

      {maxRetriesReached && isStaff && (
        <span
          className="orders-max-retry-badge"
          title="Maximum retry limit (3/3) reached"
        >
          Max retries
        </span>
      )}

      {onViewDetails && (
        <div className="orders-icon-tooltip-wrap">
          <button
            type="button"
            onClick={() => onViewDetails(order)}
            aria-label={`View Details for ${order.number}`}
            title="View Details"
            className="orders-icon-btn"
          >
            <Eye size={15} aria-hidden="true" />
          </button>
          <span role="tooltip" className="orders-icon-tooltip">
            View Details
          </span>
        </div>
      )}

      <div className="orders-icon-tooltip-wrap">
        <button
          type="button"
          onClick={() => onOpenHistory(order)}
          aria-label={`View history for ${order.number}`}
          title="Status History"
          className="orders-icon-btn"
        >
          <History size={15} aria-hidden="true" />
        </button>
        <span role="tooltip" className="orders-icon-tooltip">
          History
        </span>
      </div>

      {menuItems.length > 0 && (
        <div className="orders-icon-tooltip-wrap">
          <button
            ref={triggerRef}
            type="button"
            disabled={disabled}
            onClick={() => (menuOpen ? setMenuOpen(false) : openMenu())}
            aria-haspopup="menu"
            aria-expanded={menuOpen}
            aria-label={`More actions for ${order.number}`}
            title="More actions"
            className="orders-icon-btn"
          >
            <MoreVertical size={15} aria-hidden="true" />
          </button>
          {!menuOpen && (
            <span role="tooltip" className="orders-icon-tooltip">
              More actions
            </span>
          )}
        </div>
      )}

      {menuOpen &&
        menuItems.length > 0 &&
        createPortal(
          <div
            ref={menuRef}
            role="menu"
            aria-label={`Actions for ${order.number}`}
            style={{
              position: "fixed",
              top: menuPos.top,
              left: menuPos.left,
              transform: menuPos.openUp ? "translateY(-100%)" : "none",
            }}
            className="orders-action-menu"
          >
            {menuItems.map((item) => (
              <button
                key={item.key}
                type="button"
                role="menuitem"
                onClick={() => {
                  setMenuOpen(false);
                  item.onSelect();
                }}
                className={`orders-action-menu__item ${
                  item.variant === "danger"
                    ? "orders-action-menu__item--danger"
                    : ""
                }`}
              >
                {item.label}
              </button>
            ))}
          </div>,
          document.body,
        )}
    </div>
  );
}

export default OrderRowActions;
