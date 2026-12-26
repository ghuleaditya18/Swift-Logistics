import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import {
  Plus,
  RefreshCw,
  Search,
  RotateCcw,
  ArrowUpDown,
  SlidersHorizontal,
  Archive,
  Upload,
} from "lucide-react";

import DataTable from "../../components/common/DataTable";
import Button from "../../components/common/Button";
import PaginationBar from "../../components/common/PaginationBar";
import OrderStatusDialog from "../../components/orders/OrderStatusDialog";
import OrderHistoryDialog from "../../components/orders/OrderHistoryDialog";
import OrderEditDialog from "../../components/orders/OrderEditDialog";
import OrderArchiveDialog from "../../components/orders/OrderArchiveDialog";
import OrderCsvImportDialog from "../../components/orders/OrderCsvImportDialog";
import OrderRowActions from "../../components/orders/OrderRowActions";
import OrdersToast from "../../components/orders/OrdersToast";
import {
  CATEGORY_OPTIONS,
  SORT_BY_OPTIONS,
  STATUS_BADGE_STYLES,
  STATUS_OPTIONS,
  getStatusLabel,
} from "../../components/orders/orderStatusUtils";
import { getOrderDrivers, getOrders, restoreOrder } from "../../api/orders";
import { useAuth } from "../../context/useAuth";
import {
  formatCurrency,
  formatDateTime,
  formatFieldLabel,
  getErrorMessage,
} from "../../utils/formatters";
import "./Orders.css";

const DEFAULT_PAGE_SIZE = 10;
const PAGE_SIZE_OPTIONS = [10, 20, 50, 100];

function StatusBadge({ status }) {
  const label = getStatusLabel(status);
  return (
    <span
      className={`inline-flex whitespace-nowrap rounded-full border px-2.5 py-0.5 text-[11.5px] font-semibold leading-tight ${
        STATUS_BADGE_STYLES[status] ||
        "border-slate-200 bg-slate-100 text-slate-600"
      }`}
    >
      {label}
    </span>
  );
}

function RouteDisplay({ pickup, drop }) {
  const fullRoute = `${pickup} → ${drop}`;
  return (
    <div className="orders-cell-route" title={fullRoute}>
      <div className="orders-cell-route__line">
        <span
          aria-hidden="true"
          className="orders-cell-route__dot orders-cell-route__dot--pickup"
        />
        <span className="orders-cell-route__text">{pickup}</span>
      </div>
      <div className="orders-cell-route__line">
        <span
          aria-hidden="true"
          className="orders-cell-route__dot orders-cell-route__dot--drop"
        />
        <span className="orders-cell-route__text">{drop}</span>
      </div>
    </div>
  );
}

function Orders() {
  const navigate = useNavigate();
  const location = useLocation();
  const { role } = useAuth();
  const isStaff = role === "admin" || role === "dispatcher";
  const isDriver = role === "driver";

  const toastSeqRef = useRef(1);
  const [toast, setToast] = useState(() => {
    const initialCreated = location.state?.createdOrder;
    if (!initialCreated) return null;
    return {
      id: 1,
      tone: "success",
      durationMs: 4500,
      dismissLabel: "Dismiss order confirmation",
      message: `Order ${initialCreated.number} created cleanly (Tracking code: ${initialCreated.tracking_code}, Price: ${formatCurrency(initialCreated.total)}).`,
    };
  });
  const [undoBusy, setUndoBusy] = useState(false);

  const dismissToast = useCallback(() => {
    setToast(null);
  }, []);

  const showToast = useCallback(
    ({
      message,
      tone = "success",
      durationMs = 4000,
      undoOrderIds = null,
      undoLabel = "",
      dismissLabel = "Dismiss status update message",
    }) => {
      toastSeqRef.current += 1;
      setToast({
        id: toastSeqRef.current,
        tone,
        durationMs: Math.max(3000, durationMs),
        undoOrderIds,
        undoLabel,
        dismissLabel,
        message,
      });
    },
    [],
  );

  const [viewMode, setViewMode] = useState("active"); // "active" | "archived"
  const isArchivedView = isStaff && viewMode === "archived";

  const [orders, setOrders] = useState([]);
  const [total, setTotal] = useState(0);
  const [pages, setPages] = useState(1);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(DEFAULT_PAGE_SIZE);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [reloadKey, setReloadKey] = useState(0);

  // Filters & sorting
  const [searchInput, setSearchInput] = useState("");
  const [searchQuery, setSearchQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [driverFilter, setDriverFilter] = useState("");
  const [categoryFilter, setCategoryFilter] = useState("");
  const [fromDate, setFromDate] = useState("");
  const [toDate, setToDate] = useState("");
  const [sortBy, setSortBy] = useState("created_at");
  const [sortOrder, setSortOrder] = useState("desc");
  const [mobileFiltersOpen, setMobileFiltersOpen] = useState(false);

  // Row selection (active view for Admin/Dispatcher)
  const [selectedIds, setSelectedIds] = useState([]);
  const selectAllRef = useRef(null);
  const mobileSelectAllRef = useRef(null);

  // Driver options for staff filter dropdown
  const [driverOptions, setDriverOptions] = useState([]);

  // Dialogs
  const [transitionDialog, setTransitionDialog] = useState({
    open: false,
    order: null,
    action: null,
  });
  const [editOrderTarget, setEditOrderTarget] = useState(null);
  const [archiveDialog, setArchiveDialog] = useState({
    open: false,
    mode: "single",
    order: null,
  });
  const [historyOrder, setHistoryOrder] = useState(null);
  const [csvImportOpen, setCsvImportOpen] = useState(false);

  const dateRangeInvalid = Boolean(fromDate && toDate && fromDate > toDate);

  const loadDrivers = useCallback(async () => {
    if (!isStaff) return;
    try {
      const data = await getOrderDrivers();
      setDriverOptions(data?.items || []);
    } catch {
      // Driver filter stays optional if metadata load fails.
    }
  }, [isStaff]);

  useEffect(() => {
    if (!isStaff) return undefined;
    const timer = window.setTimeout(() => {
      loadDrivers();
    }, 0);
    return () => window.clearTimeout(timer);
  }, [isStaff, loadDrivers]);

  // Debounce search text without extra initial mount fetch
  useEffect(() => {
    const trimmed = searchInput.trim();
    if (trimmed === searchQuery) return undefined;

    const timer = window.setTimeout(() => {
      setSelectedIds([]);
      setSearchQuery(trimmed);
      setPage(1);
    }, 350);

    return () => window.clearTimeout(timer);
  }, [searchInput, searchQuery]);

  // Fetch orders whenever query parameters change
  useEffect(() => {
    if (dateRangeInvalid) return undefined;

    let isCurrent = true;
    const params = {
      page,
      page_size: pageSize,
      sort_by: sortBy,
      sort_order: sortOrder,
    };

    if (isArchivedView) params.archived = true;
    if (searchQuery) params.q = searchQuery;
    if (statusFilter) params.status = statusFilter;
    if (isStaff && driverFilter) params.driver_id = driverFilter;
    if (categoryFilter) params.category = categoryFilter;
    if (fromDate) params.from_date = fromDate;
    if (toDate) params.to_date = toDate;

    const timer = window.setTimeout(async () => {
      if (!isCurrent) return;
      try {
        setLoading(true);
        setError("");
        const data = await getOrders(params);
        if (!isCurrent) return;
        setOrders(data.items || []);
        setTotal(data.total || 0);
        setPages(Math.max(1, data.pages || 1));
      } catch (err) {
        if (!isCurrent) return;
        setError(getErrorMessage(err, "Unable to load orders."));
      } finally {
        if (isCurrent) {
          setLoading(false);
        }
      }
    }, 0);

    return () => {
      isCurrent = false;
      window.clearTimeout(timer);
    };
  }, [
    page,
    pageSize,
    searchQuery,
    statusFilter,
    driverFilter,
    categoryFilter,
    fromDate,
    toDate,
    sortBy,
    sortOrder,
    isArchivedView,
    reloadKey,
    isStaff,
    dateRangeInvalid,
  ]);

  const visibleOrderIds = useMemo(
    () => orders.map((item) => item.id),
    [orders],
  );
  const selectedIdSet = useMemo(() => new Set(selectedIds), [selectedIds]);
  const selectedOrders = useMemo(
    () => orders.filter((item) => selectedIdSet.has(item.id)),
    [orders, selectedIdSet],
  );

  const allVisibleSelected =
    orders.length > 0 && selectedOrders.length === orders.length;
  const someVisibleSelected =
    selectedOrders.length > 0 && selectedOrders.length < orders.length;

  useEffect(() => {
    if (selectAllRef.current) {
      selectAllRef.current.indeterminate = someVisibleSelected;
    }
    if (mobileSelectAllRef.current) {
      mobileSelectAllRef.current.indeterminate = someVisibleSelected;
    }
  }, [someVisibleSelected]);

  const allSelectedAreCancelled =
    selectedOrders.length > 0 &&
    selectedOrders.every(
      (item) => item.status === "cancelled" && !item.archived_at,
    );

  const activeFilterCount = [
    statusFilter,
    categoryFilter,
    isStaff ? driverFilter : "",
    fromDate,
    toDate,
    sortBy !== "created_at" || sortOrder !== "desc" ? "sort" : "",
  ].filter(Boolean).length;

  const hasActiveFilters = Boolean(
    searchInput.trim() ||
      activeFilterCount > 0 ||
      pageSize !== DEFAULT_PAGE_SIZE,
  );

  const clearSelectionAndGoPage1 = () => {
    setSelectedIds([]);
    setPage(1);
  };

  const handleToggleSelectAll = () => {
    if (allVisibleSelected) {
      setSelectedIds([]);
    } else {
      setSelectedIds(visibleOrderIds);
    }
  };

  const handleToggleSelectRow = (orderId) => {
    setSelectedIds((prev) =>
      prev.includes(orderId)
        ? prev.filter((id) => id !== orderId)
        : [...prev, orderId],
    );
  };

  const handleSwitchViewMode = (nextMode) => {
    if (nextMode === viewMode) return;
    setSelectedIds([]);
    setViewMode(nextMode);
    setStatusFilter("");
    setSortBy(nextMode === "archived" ? "archived_at" : "created_at");
    setSortOrder("desc");
    setPage(1);
    setError("");
  };

  const handleResetFilters = () => {
    setSelectedIds([]);
    setSearchInput("");
    setSearchQuery("");
    setStatusFilter("");
    setDriverFilter("");
    setCategoryFilter("");
    setFromDate("");
    setToDate("");
    setSortBy(isArchivedView ? "archived_at" : "created_at");
    setSortOrder("desc");
    setPageSize(DEFAULT_PAGE_SIZE);
    setPage(1);
    setError("");
  };

  const handleOpenAction = (order, action) => {
    setTransitionDialog({ open: true, order, action });
  };

  const handleTransitionSuccess = (updatedOrder) => {
    setTransitionDialog({ open: false, order: null, action: null });
    setSelectedIds([]);
    const driverLabel =
      updatedOrder?.driver_full_name || updatedOrder?.driver_email;
    const assignNote =
      updatedOrder?.status === "assigned" && driverLabel
        ? ` · Assigned to ${driverLabel}`
        : "";
    const invoiceNote = updatedOrder?.invoice_number
      ? ` · Invoice ${updatedOrder.invoice_number} generated`
      : "";
    showToast({
      message: `Order ${updatedOrder.number} updated to ${getStatusLabel(updatedOrder.status)}${assignNote}${invoiceNote}.`,
      durationMs: 4000,
    });
    setReloadKey((k) => k + 1);
    if (isStaff) {
      loadDrivers();
    }
  };

  const handleEditSuccess = (updatedOrder) => {
    setEditOrderTarget(null);
    setSelectedIds([]);
    showToast({
      message: `Order ${updatedOrder.number} updated cleanly (Subtotal: ${formatCurrency(updatedOrder.total)}).`,
      durationMs: 4000,
    });
    setReloadKey((k) => k + 1);
  };

  const handleArchiveSuccess = ({ mode, order, result }) => {
    setArchiveDialog({ open: false, mode: "single", order: null });
    setSelectedIds([]);

    const removedIds =
      mode === "bulk"
        ? result?.archived_ids || selectedOrders.map((item) => item.id)
        : order?.id
          ? [order.id]
          : [];

    if (removedIds.length > 0) {
      const removedSet = new Set(removedIds);
      setOrders((prev) => prev.filter((item) => !removedSet.has(item.id)));
      setTotal((prev) => Math.max(0, prev - removedIds.length));
    }

    if (mode === "restore") {
      showToast({
        message: `Order ${order.number} restored to Active Orders as Cancelled.`,
        durationMs: 4000,
      });
    } else if (mode === "bulk") {
      const count = result?.archived_count ?? removedIds.length;
      showToast({
        message: `${count} cancelled order${count === 1 ? "" : "s"} moved to Archived Orders.`,
        durationMs: 4500,
        undoOrderIds: removedIds,
        undoLabel: `${count} cancelled order${count === 1 ? "" : "s"}`,
      });
    } else {
      showToast({
        message: `Order ${order.number} moved to Archived Orders.`,
        durationMs: 4500,
        undoOrderIds: removedIds,
        undoLabel: `Order ${order.number}`,
      });
    }

    if (removedIds.length >= orders.length && page > 1) {
      setPage((p) => Math.max(1, p - 1));
    } else {
      setReloadKey((k) => k + 1);
    }
  };

  const handleUndoArchive = async (activeToast) => {
    const ids = activeToast?.undoOrderIds || [];
    if (ids.length === 0 || undoBusy) return;
    setUndoBusy(true);
    try {
      await Promise.all(ids.map((id) => restoreOrder(id)));
      showToast({
        message: `${activeToast.undoLabel || "Archived order"} restored to Active Orders as Cancelled.`,
        durationMs: 3500,
      });
      setReloadKey((k) => k + 1);
    } catch (err) {
      showToast({
        tone: "error",
        message: getErrorMessage(err, "Unable to restore archived order."),
        durationMs: 4500,
      });
    } finally {
      setUndoBusy(false);
    }
  };

  const showSelectionColumn = isStaff && !isArchivedView;

  const columns = [
    ...(showSelectionColumn
      ? [
          {
            key: "select",
            headerClassName: "orders-table__check-head",
            cellClassName: "orders-table__check-cell",
            label: (
              <input
                ref={selectAllRef}
                type="checkbox"
                checked={allVisibleSelected}
                disabled={loading || orders.length === 0}
                onChange={handleToggleSelectAll}
                aria-label="Select all orders on this page"
                className="orders-checkbox"
              />
            ),
            render: (_, row) => (
              <input
                type="checkbox"
                checked={selectedIdSet.has(row.id)}
                disabled={loading}
                onChange={() => handleToggleSelectRow(row.id)}
                aria-label={`Select order ${row.number}`}
                className="orders-checkbox"
              />
            ),
          },
        ]
      : []),
    {
      key: "number",
      label: "Order",
      render: (value, row) => (
        <button
          type="button"
          onClick={() => navigate(`/orders/${row.id}`)}
          className="orders-cell-number text-left hover:text-[#3144D3] hover:underline focus-visible:outline-2 focus-visible:outline-[#3144D3]"
        >
          {value}
        </button>
      ),
    },
    {
      key: "customer_name",
      label: "Customer",
      render: (value, row) => (
        <div className="orders-cell-customer">
          <span className="orders-cell-customer__name" title={value}>
            {value}
          </span>
          <span className="orders-cell-customer__phone">
            {row.customer_phone}
          </span>
        </div>
      ),
    },
    {
      key: "route",
      label: "Route",
      render: (_, row) => (
        <RouteDisplay
          pickup={row.pickup_address}
          drop={row.drop_address}
        />
      ),
    },
    {
      key: "category",
      label: "Parcel",
      render: (value, row) => (
        <span className="orders-cell-parcel">
          {formatFieldLabel(value)} · {Number(row.weight_kg).toFixed(1)} kg
        </span>
      ),
    },
    {
      key: "driver_email",
      label: "Assigned Driver",
      render: (value, row) => {
        const primaryName = row.driver_full_name || value;
        if (!primaryName) {
          return <span className="orders-unassigned-badge">Unassigned</span>;
        }
        const secondaryParts = [
          row.driver_vehicle_no,
          row.driver_vehicle_type
            ? formatFieldLabel(row.driver_vehicle_type)
            : "",
        ].filter(Boolean);
        const vehicleLine = secondaryParts.join(" · ");
        const fullTitle = [row.driver_full_name, value, vehicleLine]
          .filter(Boolean)
          .join(" · ");

        return (
          <div className="orders-cell-driver" title={fullTitle}>
            <span className="orders-cell-driver__email">{primaryName}</span>
            {vehicleLine && (
              <span className="orders-cell-driver__vehicle">{vehicleLine}</span>
            )}
          </div>
        );
      },
    },
    {
      key: "total",
      label: (
        <span
          className="orders-subtotal-head"
          title="Pre-tax order subtotal; tax is added on invoice"
        >
          Subtotal <span className="orders-subtotal-head__note">(Pre-tax)</span>
        </span>
      ),
      headerClassName: "orders-table__num-head",
      cellClassName: "orders-table__num-cell",
      render: (value) => (
        <span className="orders-cell-price">{formatCurrency(value)}</span>
      ),
    },
    {
      key: "status",
      label: isArchivedView ? "Archive Info" : "Status",
      render: (value, row) => (
        <div className="orders-cell-status">
          <StatusBadge status={value} />
          <span
            className="orders-cell-status__date"
            title={row.archive_reason || undefined}
          >
            {isArchivedView && row.archived_at
              ? `Archived ${formatDateTime(row.archived_at)}`
              : formatDateTime(row.created_at)}
          </span>
        </div>
      ),
    },
    {
      key: "actions",
      label: "Actions",
      headerClassName: "orders-table__actions-head",
      cellClassName: "orders-table__actions-cell",
      render: (_, row) => (
        <OrderRowActions
          order={row}
          role={role}
          disabled={loading}
          isArchivedView={isArchivedView}
          onSelectAction={handleOpenAction}
          onViewDetails={(ord) => navigate(`/orders/${ord.id}`)}
          onEditOrder={setEditOrderTarget}
          onArchiveOrder={(ord) =>
            setArchiveDialog({ open: true, mode: "single", order: ord })
          }
          onRestoreOrder={(ord) =>
            setArchiveDialog({ open: true, mode: "restore", order: ord })
          }
          onOpenHistory={setHistoryOrder}
        />
      ),
    },
  ];

  const emptyMessage = isArchivedView
    ? hasActiveFilters
      ? "No archived orders match the current filters."
      : "No archived orders found."
    : hasActiveFilters
      ? "No orders match the current filters."
      : isDriver
        ? "No orders are currently assigned to you."
        : "No orders found.";

  const sortOptions = isArchivedView
    ? [{ value: "archived_at", label: "Archive Date" }, ...SORT_BY_OPTIONS]
    : SORT_BY_OPTIONS;

  return (
    <div className="page-shell orders-page">
      {/* PAGE TOOLBAR */}
      <div className="page-toolbar">
        {isStaff ? (
          <div
            role="tablist"
            aria-label="Order list views"
            className="orders-tabs"
          >
            <button
              type="button"
              role="tab"
              aria-selected={!isArchivedView}
              onClick={() => handleSwitchViewMode("active")}
              className={`orders-tab ${!isArchivedView ? "orders-tab--active" : ""}`}
            >
              Active Orders
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={isArchivedView}
              onClick={() => handleSwitchViewMode("archived")}
              className={`orders-tab ${isArchivedView ? "orders-tab--active" : ""}`}
            >
              <Archive size={13} aria-hidden="true" />
              <span>Archived Orders</span>
            </button>
          </div>
        ) : (
          <div />
        )}

        <div className="page-toolbar__actions">
          <Button
            variant="secondary"
            size="small"
            disabled={loading}
            onClick={() => {
              setSelectedIds([]);
              setReloadKey((k) => k + 1);
            }}
            aria-label="Refresh orders"
          >
            <RefreshCw
              size={14}
              aria-hidden="true"
              className={loading ? "animate-spin" : ""}
            />
            <span>Refresh</span>
          </Button>

          {isStaff && (
            <>
              <Button
                variant="secondary"
                size="small"
                disabled={loading}
                onClick={() => setCsvImportOpen(true)}
              >
                <Upload size={14} aria-hidden="true" />
                <span>CSV Import</span>
              </Button>

              <Button
                size="small"
                onClick={() => navigate("/orders/new")}
              >
                <Plus size={15} aria-hidden="true" />
                <span>New Order</span>
              </Button>
            </>
          )}
        </div>
      </div>

      {(error || dateRangeInvalid) && (
        <div
          role="alert"
          className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-red-200 bg-red-50 px-3.5 py-2 text-xs font-medium text-red-700"
        >
          <span>
            {dateRangeInvalid
              ? "From date cannot be after To date."
              : error}
          </span>
          {!dateRangeInvalid && (
            <button
              type="button"
              onClick={() => {
                setSelectedIds([]);
                setReloadKey((k) => k + 1);
              }}
              className="rounded border border-red-300 bg-white px-2 py-0.5 text-[11px] font-semibold text-red-700 hover:bg-red-50"
            >
              Retry
            </button>
          )}
        </div>
      )}

      {/* SEARCH & FILTER TOOLBAR */}
      <section
        aria-label="Order filters"
        className={`orders-filters ${
          mobileFiltersOpen ? "orders-filters--mobile-open" : ""
        }`}
      >
        <div className="orders-filters__top">
          <div
            className={`orders-filters__row1 ${
              !isStaff ? "orders-filters__row1--no-driver" : ""
            }`}
          >
            <div className="orders-filters__search-row">
              <div className="orders-search-box">
                <Search
                  size={15}
                  aria-hidden="true"
                  className="orders-search-box__icon"
                />
                <input
                  type="search"
                  value={searchInput}
                  onChange={(event) => setSearchInput(event.target.value)}
                  placeholder="Search order, name, phone..."
                  aria-label="Search orders"
                  className="orders-control orders-control--search"
                />
              </div>

              <button
                type="button"
                aria-expanded={mobileFiltersOpen}
                aria-controls="orders-collapsible-filters"
                onClick={() => setMobileFiltersOpen((prev) => !prev)}
                className="orders-filters__mobile-toggle"
              >
                <SlidersHorizontal size={14} aria-hidden="true" />
                <span>Filters</span>
                {activeFilterCount > 0 && (
                  <span className="orders-filters__badge">
                    {activeFilterCount}
                  </span>
                )}
              </button>
            </div>

            <div className="orders-filters__collapsible">
              <select
                value={statusFilter}
                onChange={(event) => {
                  setStatusFilter(event.target.value);
                  clearSelectionAndGoPage1();
                }}
                aria-label="Filter by status"
                className="orders-control orders-control--select"
              >
                <option value="">All Statuses</option>
                {STATUS_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </div>

            <div className="orders-filters__collapsible">
              <select
                value={categoryFilter}
                onChange={(event) => {
                  setCategoryFilter(event.target.value);
                  clearSelectionAndGoPage1();
                }}
                aria-label="Filter by category"
                className="orders-control orders-control--select"
              >
                <option value="">All Categories</option>
                {CATEGORY_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </div>

            {isStaff && (
              <div className="orders-filters__collapsible orders-filters__driver-select">
                <select
                  value={driverFilter}
                  onChange={(event) => {
                    setDriverFilter(event.target.value);
                    clearSelectionAndGoPage1();
                  }}
                  aria-label="Filter by driver"
                  className="orders-control orders-control--select"
                >
                  <option value="">All Drivers</option>
                  {driverOptions.map((drv) => (
                    <option key={drv.id} value={drv.id}>
                      {drv.full_name || drv.email} ({drv.vehicle_no})
                    </option>
                  ))}
                </select>
              </div>
            )}
          </div>
        </div>

        <div
          id="orders-collapsible-filters"
          className="orders-filters__row2 orders-filters__collapsible"
        >
          <div className="orders-filters__dates">
            <div className="orders-filter-field">
              <label
                htmlFor="orders-from-date"
                className="orders-filter-field__label"
              >
                From Date
              </label>
              <input
                id="orders-from-date"
                type="date"
                value={fromDate}
                onChange={(event) => {
                  setFromDate(event.target.value);
                  clearSelectionAndGoPage1();
                }}
                aria-label="From date"
                className="orders-control orders-control--date"
              />
            </div>

            <div className="orders-filter-field">
              <label
                htmlFor="orders-to-date"
                className="orders-filter-field__label"
              >
                To Date
              </label>
              <input
                id="orders-to-date"
                type="date"
                value={toDate}
                onChange={(event) => {
                  setToDate(event.target.value);
                  clearSelectionAndGoPage1();
                }}
                aria-label="To date"
                className="orders-control orders-control--date"
              />
            </div>
          </div>

          <div className="orders-filters__sort-group">
            <div className="orders-filter-field">
              <label
                htmlFor="orders-sort-by"
                className="orders-filter-field__label"
              >
                Sort By
              </label>
              <select
                id="orders-sort-by"
                value={sortBy}
                onChange={(event) => {
                  setSortBy(event.target.value);
                  clearSelectionAndGoPage1();
                }}
                aria-label="Sort by"
                className="orders-control orders-control--sort"
              >
                {sortOptions.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </div>

            <button
              type="button"
              onClick={() => {
                setSortOrder((prev) => (prev === "desc" ? "asc" : "desc"));
                clearSelectionAndGoPage1();
              }}
              aria-label={`Sort direction: ${sortOrder === "desc" ? "Descending" : "Ascending"}`}
              className="orders-sort-dir-btn"
            >
              <ArrowUpDown size={13} aria-hidden="true" />
              <span>{sortOrder === "desc" ? "Desc" : "Asc"}</span>
            </button>

            <button
              type="button"
              disabled={!hasActiveFilters && !dateRangeInvalid}
              onClick={handleResetFilters}
              className="orders-reset-btn"
            >
              <RotateCcw size={13} aria-hidden="true" />
              <span>Reset Filters</span>
            </button>
          </div>
        </div>
      </section>

      {/* BULK ACTION TOOLBAR */}
      {showSelectionColumn && selectedOrders.length > 0 && (
        <div
          role="region"
          aria-label="Bulk order actions"
          className="orders-bulk-bar"
        >
          <div className="orders-bulk-bar__info">
            <span className="font-semibold">
              {selectedOrders.length} order
              {selectedOrders.length === 1 ? "" : "s"} selected
            </span>
            {!allSelectedAreCancelled && (
              <span className="orders-bulk-bar__hint">
                Only cancelled orders can be archived.
              </span>
            )}
          </div>

          <div className="orders-bulk-bar__actions">
            <Button
              type="button"
              size="small"
              variant="danger"
              disabled={!allSelectedAreCancelled || loading}
              onClick={() =>
                setArchiveDialog({ open: true, mode: "bulk", order: null })
              }
            >
              <Archive size={13} aria-hidden="true" />
              <span>Archive Selected</span>
            </Button>

            <Button
              type="button"
              size="small"
              variant="secondary"
              onClick={() => setSelectedIds([])}
            >
              Clear Selection
            </Button>
          </div>
        </div>
      )}

      {/* ORDERS TABLE & RESPONSIVE CARDS */}
      <section className="orders-surface">
        {/* Mobile & Portrait Tablet Cards (< 1024px) */}
        <div className="orders-cards-wrap" aria-busy={loading}>
          {showSelectionColumn && !loading && orders.length > 0 && (
            <div className="orders-cards-select-bar">
              <label className="orders-cards-select-label">
                <input
                  ref={mobileSelectAllRef}
                  type="checkbox"
                  checked={allVisibleSelected}
                  onChange={handleToggleSelectAll}
                  aria-label="Select all visible orders"
                  className="orders-checkbox"
                />
                <span>
                  {allVisibleSelected
                    ? "Deselect all on page"
                    : "Select all on page"}
                </span>
              </label>
              {selectedOrders.length > 0 && (
                <span className="orders-cards-select-count">
                  {selectedOrders.length} selected
                </span>
              )}
            </div>
          )}

          {loading ? (
            <div className="data-table__state" role="status" aria-live="polite">
              <span className="data-table__spinner" aria-hidden="true" />
              <span>Loading data...</span>
            </div>
          ) : orders.length === 0 ? (
            <div className="data-table__state px-4 text-center">
              <span className="data-table__empty-title">{emptyMessage}</span>
            </div>
          ) : (
            <div className="orders-cards-grid">
              {orders.map((order) => (
                <article key={order.id} className="orders-card">
                  <div className="orders-card__top">
                    <div className="flex min-w-0 items-start gap-2">
                      {showSelectionColumn && (
                        <input
                          type="checkbox"
                          checked={selectedIdSet.has(order.id)}
                          disabled={loading}
                          onChange={() => handleToggleSelectRow(order.id)}
                          aria-label={`Select order ${order.number}`}
                          className="orders-checkbox mt-0.5 shrink-0"
                        />
                      )}
                      <div className="min-w-0">
                        <button
                          type="button"
                          onClick={() => navigate(`/orders/${order.id}`)}
                          className="orders-cell-number text-left hover:text-[#3144D3] hover:underline focus-visible:outline-2 focus-visible:outline-[#3144D3]"
                        >
                          {order.number}
                        </button>
                        <p className="truncate text-xs font-semibold text-[#111A33]">
                          {order.customer_name}
                        </p>
                        <p className="text-[11.5px] text-slate-500">
                          {order.customer_phone}
                        </p>
                      </div>
                    </div>
                    <div className="flex flex-col items-end gap-1">
                      <StatusBadge status={order.status} />
                      <span
                        className="orders-cell-price"
                        title="Pre-tax order subtotal"
                      >
                        {formatCurrency(order.total)}
                      </span>
                    </div>
                  </div>

                  <RouteDisplay
                    pickup={order.pickup_address}
                    drop={order.drop_address}
                  />

                  <div className="orders-card__meta">
                    <span>
                      {formatFieldLabel(order.category)} ·{" "}
                      {Number(order.weight_kg).toFixed(1)} kg
                    </span>
                    {order.driver_full_name || order.driver_email ? (
                      <span className="truncate font-medium text-slate-700">
                        {order.driver_full_name || order.driver_email}
                        {order.driver_vehicle_no
                          ? ` · ${order.driver_vehicle_no}`
                          : ""}
                      </span>
                    ) : (
                      <span className="orders-unassigned-badge">Unassigned</span>
                    )}
                  </div>

                  <div className="orders-card__footer">
                    <span className="text-[11px] text-slate-500 whitespace-nowrap">
                      {isArchivedView && order.archived_at
                        ? `Archived ${formatDateTime(order.archived_at)}`
                        : formatDateTime(order.created_at)}
                    </span>
                    <OrderRowActions
                      order={order}
                      role={role}
                      disabled={loading}
                      isArchivedView={isArchivedView}
                      onSelectAction={handleOpenAction}
                      onViewDetails={(ord) => navigate(`/orders/${ord.id}`)}
                      onEditOrder={setEditOrderTarget}
                      onArchiveOrder={(ord) =>
                        setArchiveDialog({
                          open: true,
                          mode: "single",
                          order: ord,
                        })
                      }
                      onRestoreOrder={(ord) =>
                        setArchiveDialog({
                          open: true,
                          mode: "restore",
                          order: ord,
                        })
                      }
                      onOpenHistory={setHistoryOrder}
                    />
                  </div>
                </article>
              ))}
            </div>
          )}
        </div>

        {/* Desktop Table (>= 1024px) */}
        <div className="orders-table-wrap">
          <DataTable
            columns={columns}
            data={orders}
            loading={loading}
            compact
            emptyMessage={emptyMessage}
            className="orders-table"
          />
        </div>

        {/* PAGINATION */}
        <PaginationBar
          total={total}
          page={page}
          pageSize={pageSize}
          totalPages={pages}
          itemLabel={isArchivedView ? "archived orders" : "orders"}
          loading={loading}
          onPageChange={(nextPage) => {
            setSelectedIds([]);
            setPage(nextPage);
          }}
          pageSizeOptions={PAGE_SIZE_OPTIONS}
          onPageSizeChange={(nextSize) => {
            setPageSize(nextSize);
            clearSelectionAndGoPage1();
          }}
          navAriaLabel="Orders pagination"
        />
      </section>

      <OrderStatusDialog
        key={`${transitionDialog.order?.id || "none"}-${transitionDialog.action?.key || "none"}`}
        open={transitionDialog.open}
        order={transitionDialog.order}
        action={transitionDialog.action}
        onClose={() =>
          setTransitionDialog({ open: false, order: null, action: null })
        }
        onSuccess={handleTransitionSuccess}
      />

      <OrderEditDialog
        key={editOrderTarget?.id ? `edit-${editOrderTarget.id}-${editOrderTarget.version}` : "edit-none"}
        open={Boolean(editOrderTarget)}
        order={editOrderTarget}
        onClose={() => setEditOrderTarget(null)}
        onSuccess={handleEditSuccess}
        onConflictRefresh={() => {
          setEditOrderTarget(null);
          setSelectedIds([]);
          setReloadKey((k) => k + 1);
        }}
      />

      <OrderArchiveDialog
        key={`arch-${archiveDialog.mode}-${archiveDialog.order?.id || selectedOrders.length}`}
        open={archiveDialog.open}
        mode={archiveDialog.mode}
        order={archiveDialog.order}
        selectedOrders={selectedOrders}
        onClose={() =>
          setArchiveDialog({ open: false, mode: "single", order: null })
        }
        onSuccess={handleArchiveSuccess}
      />

      <OrderHistoryDialog
        key={historyOrder?.id ? `history-${historyOrder.id}` : "history-none"}
        open={Boolean(historyOrder)}
        order={historyOrder}
        onClose={() => setHistoryOrder(null)}
      />

      {isStaff && (
        <OrderCsvImportDialog
          open={csvImportOpen}
          onClose={() => setCsvImportOpen(false)}
          onImported={(result) => {
            setSelectedIds([]);
            setReloadKey((k) => k + 1);
            const importedCount = Number(result?.imported_count || 0);
            const skippedDup = Number(result?.skipped_duplicate_count || 0);
            const failedCount = Number(result?.failed_count || 0);
            showToast({
              tone: importedCount > 0 ? "success" : "error",
              durationMs: 5000,
              message:
                importedCount > 0
                  ? `CSV import complete: ${importedCount} order${importedCount === 1 ? "" : "s"} created${skippedDup > 0 ? `, ${skippedDup} duplicate skipped` : ""}${failedCount > 0 ? `, ${failedCount} failed` : ""}.`
                  : `CSV import finished with 0 orders created (${failedCount} failed, ${skippedDup} duplicate).`,
            });
          }}
        />
      )}

      {toast && (
        <OrdersToast
          key={`toast-${toast.id}`}
          toast={toast}
          onDismiss={dismissToast}
          onUndo={handleUndoArchive}
          undoBusy={undoBusy}
        />
      )}
    </div>
  );
}

export default Orders;
