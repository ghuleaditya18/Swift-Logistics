import { useEffect, useState } from "react";
import {
  Search,
  Eye,
  RotateCcw,
  RefreshCw,
  ChevronLeft,
  ChevronRight,
  ListChecks,
  UserCheck,
  Settings as SettingsIcon,
  ShieldCheck,
  Users as UsersIcon,
  Package,
  Truck,
} from "lucide-react";

import DataTable from "../../components/common/DataTable";
import Dialog from "../../components/common/Dialog";
import Button from "../../components/common/Button";
import { getAuditLogs } from "../../api/auditLog";
import {
  formatDateTime,
  formatFieldLabel,
  getErrorMessage,
  getPageNumbers,
} from "../../utils/formatters";

// --------------------------------------------------
// CONSTANTS
// --------------------------------------------------

const PAGE_SIZE = 20;

const MODULE_OPTIONS = [
  { value: "Settings", label: "Settings" },
  { value: "Users", label: "Users" },
  { value: "Orders", label: "Orders" },
  { value: "Drivers", label: "Drivers" },
];

const ACTION_OPTIONS = [
  { value: "CREATE", label: "Create" },
  { value: "UPDATE", label: "Update" },
  { value: "ACTIVATE", label: "Activate" },
  { value: "DEACTIVATE", label: "Deactivate" },
  { value: "DELETE", label: "Delete" },
  { value: "PASSWORD_CHANGE", label: "Password Change" },
];

const DATE_RANGE_OPTIONS = [
  { value: "", label: "All Time" },
  { value: "7", label: "Last 7 Days" },
  { value: "30", label: "Last 30 Days" },
  { value: "90", label: "Last 90 Days" },
  { value: "custom", label: "Custom Range" },
];

// --------------------------------------------------
// HELPERS
// --------------------------------------------------

function formatValue(value) {
  if (value === null || value === undefined || value === "") {
    return "—";
  }

  if (typeof value === "boolean") {
    return value ? "Enabled" : "Disabled";
  }

  if (typeof value === "object") {
    return JSON.stringify(value);
  }

  return String(value);
}

function buildActivityDetails(log) {
  if (log?.description) {
    return log.description;
  }

  const keys = Object.keys(log?.new_values || {});
  if (keys.length === 0) {
    return "No field changes recorded";
  }

  if (log.entity_type === "auth") {
    return "Security event recorded";
  }

  if (keys.length === 1) {
    const key = keys[0];
    const oldVal = formatValue(log.old_values?.[key]);
    const newVal = formatValue(log.new_values?.[key]);
    if (log.old_values) {
      return `${formatFieldLabel(key)}: ${oldVal} → ${newVal}`;
    }
    return `Set ${formatFieldLabel(key)} to ${newVal}`;
  }

  const labels = keys.slice(0, 3).map((key) => formatFieldLabel(key));
  const suffix = keys.length > 3 ? ` (+${keys.length - 3} more)` : "";
  const verb =
    log.action === "CREATE"
      ? "Created with"
      : log.action === "DELETE"
        ? "Removed"
        : "Updated";

  return `${verb} ${labels.join(", ")}${suffix}`;
}

function getUserInitials(email) {
  if (!email) return "SY";
  return email.slice(0, 2).toUpperCase();
}

// --------------------------------------------------
// UI BADGES & SUMMARY CARDS
// --------------------------------------------------

function SummaryCard({
  title,
  value,
  icon: Icon,
  cardClass,
  iconClass,
}) {
  return (
    <div
      className={`flex items-center gap-2.5 rounded-xl border px-2.5 py-2.5 shadow-2xs transition-shadow hover:shadow-xs sm:gap-3.5 sm:px-4 sm:py-3.5 ${cardClass}`}
    >
      <div
        aria-hidden="true"
        className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-full text-white sm:h-11 sm:w-11 ${iconClass}`}
      >
        <Icon size={17} strokeWidth={2} className="sm:h-5 sm:w-5" />
      </div>

      <div className="min-w-0">
        <h3 className="text-lg font-bold leading-tight tracking-tight text-[#111A33] sm:text-2xl">
          {value ?? 0}
        </h3>
        <p className="text-[11px] font-medium leading-tight text-slate-600 sm:truncate sm:text-xs">
          {title}
        </p>
      </div>
    </div>
  );
}

function ModuleBadge({ moduleName, entityType }) {
  const rawKey = (moduleName || entityType || "").toLowerCase();
  const normalizedKey =
    rawKey === "setting"
      ? "settings"
      : rawKey === "user"
        ? "users"
        : rawKey === "driver"
          ? "drivers"
          : rawKey === "order"
            ? "orders"
            : rawKey;

  const config = {
    settings: {
      label: "Settings",
      className: "bg-purple-50 text-purple-700 border-purple-200/70",
      Icon: SettingsIcon,
    },
    users: {
      label: "Users",
      className: "bg-blue-50 text-[#3144D3] border-blue-200/70",
      Icon: UsersIcon,
    },
    orders: {
      label: "Orders",
      className: "bg-amber-50 text-amber-700 border-amber-200/70",
      Icon: Package,
    },
    drivers: {
      label: "Drivers",
      className: "bg-emerald-50 text-emerald-700 border-emerald-200/70",
      Icon: Truck,
    },
  };

  const entry = config[normalizedKey] || {
    label: formatFieldLabel(rawKey || "system"),
    className: "bg-slate-100 text-slate-700 border-slate-200",
    Icon: ListChecks,
  };
  const Icon = entry.Icon;

  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-semibold ${entry.className}`}
    >
      <Icon size={12} />
      {entry.label}
    </span>
  );
}

function ActionBadge({ action }) {
  const normalized = (action || "").toUpperCase();
  const label = normalized ? formatFieldLabel(normalized.toLowerCase()) : "Action";

  const styles = {
    CREATE: "border-emerald-200/70 bg-emerald-50 text-emerald-700",
    ACTIVATE: "border-emerald-200/70 bg-emerald-50 text-emerald-700",
    LOGIN: "border-emerald-200/70 bg-emerald-50 text-emerald-700",
    UPDATE: "border-blue-200/70 bg-blue-50 text-[#3144D3]",
    LOGOUT: "border-slate-200 bg-slate-100 text-slate-700",
    PASSWORD_CHANGE: "border-indigo-200/70 bg-indigo-50 text-indigo-700",
    DEACTIVATE: "border-amber-200/70 bg-amber-50 text-amber-700",
    LOGIN_FAILED: "border-amber-200/70 bg-amber-50 text-amber-700",
    DELETE: "border-red-200/70 bg-red-50 text-red-700",
    LOCKOUT: "border-red-200/70 bg-red-50 text-red-700",
    ACCESS_DENIED: "border-red-200/70 bg-red-50 text-red-700",
  };

  return (
    <span
      className={`inline-flex whitespace-nowrap rounded-full border px-2.5 py-0.5 text-xs font-semibold ${
        styles[normalized] || "border-slate-200 bg-slate-100 text-slate-700"
      }`}
    >
      {label}
    </span>
  );
}

// --------------------------------------------------
// AUDIT LOG PAGE
// --------------------------------------------------

function AuditLog() {
  const [logs, setLogs] = useState([]);
  const [total, setTotal] = useState(0);
  const [pages, setPages] = useState(1);
  const [summary, setSummary] = useState({
    total_activities: 0,
    user_actions: 0,
    system_events: 0,
    security_events: 0,
  });
  const [userOptions, setUserOptions] = useState([]);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const [searchInput, setSearchInput] = useState("");
  const [search, setSearch] = useState("");
  const [moduleFilter, setModuleFilter] = useState("");
  const [userFilter, setUserFilter] = useState("");
  const [actionFilter, setActionFilter] = useState("");
  const [dateRange, setDateRange] = useState("30");
  const [fromDate, setFromDate] = useState("");
  const [toDate, setToDate] = useState("");

  const [page, setPage] = useState(1);
  const [reloadKey, setReloadKey] = useState(0);
  const [selectedLog, setSelectedLog] = useState(null);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setSearch(searchInput.trim());
      setPage(1);
    }, 350);

    return () => window.clearTimeout(timer);
  }, [searchInput]);

  useEffect(() => {
    let isCurrent = true;

    const params = {
      page,
      page_size: PAGE_SIZE,
    };

    if (search) params.search = search;
    if (moduleFilter) params.module = moduleFilter;
    if (userFilter) params.user_id = userFilter;
    if (actionFilter) params.action = actionFilter;
    if (dateRange === "custom") {
      if (fromDate) params.from_date = fromDate;
      if (toDate) params.to_date = toDate;
    } else if (dateRange) {
      params.days = Number(dateRange);
    }

    const timer = window.setTimeout(() => {
      if (!isCurrent) return;

      setLoading(true);
      setError("");

      getAuditLogs(params)
        .then((response) => {
          if (!isCurrent) return;
          setLogs(response.items || []);
          setTotal(response.total || 0);
          setPages(Math.max(1, response.pages || 1));
          setSummary({
            total_activities: response.summary?.total_activities ?? 0,
            user_actions: response.summary?.user_actions ?? 0,
            system_events: response.summary?.system_events ?? 0,
            security_events: response.summary?.security_events ?? 0,
          });
          setUserOptions(response.users || []);
        })
        .catch((err) => {
          if (!isCurrent) return;
          setError(getErrorMessage(err));
        })
        .finally(() => {
          if (isCurrent) {
            setLoading(false);
          }
        });
    }, 0);

    return () => {
      isCurrent = false;
      window.clearTimeout(timer);
    };
  }, [
    page,
    search,
    moduleFilter,
    userFilter,
    actionFilter,
    dateRange,
    fromDate,
    toDate,
    reloadKey,
  ]);

  const resetFilters = () => {
    setSearchInput("");
    setSearch("");
    setModuleFilter("");
    setUserFilter("");
    setActionFilter("");
    setDateRange("");
    setFromDate("");
    setToDate("");
    setPage(1);
    setError("");
  };

  const columns = [
    {
      key: "created_at",
      label: "Date & Time",
      width: "18%",
      render: (value) => (
        <span className="whitespace-nowrap text-slate-600">
          {formatDateTime(value, { includeSeconds: true })}
        </span>
      ),
    },
    {
      key: "actor_email",
      label: "User",
      width: "24%",
      render: (value, log) => {
        const email = value || log.user_email;
        const display = email || "System";
        return (
          <div className="flex min-w-0 items-center gap-2.5">
            <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-[#3144D3] text-[11px] font-bold text-white">
              {getUserInitials(email)}
            </span>
            <span className="truncate font-medium text-[#111A33]">
              {display}
            </span>
          </div>
        );
      },
    },
    {
      key: "module",
      label: "Module",
      width: "14%",
      render: (value, log) => (
        <ModuleBadge moduleName={value} entityType={log.entity_type} />
      ),
    },
    {
      key: "action",
      label: "Action",
      width: "11%",
      render: (value) => <ActionBadge action={value} />,
    },
    {
      key: "details",
      label: "Details",
      width: "26%",
      render: (_, log) => {
        const summaryText = buildActivityDetails(log);
        return (
          <span
            title={summaryText}
            className="block max-w-[280px] truncate text-slate-600"
          >
            {summaryText}
          </span>
        );
      },
    },
    {
      key: "actions",
      label: "Actions",
      width: "8%",
      headerClassName: "text-right!",
      cellClassName: "text-right!",
      render: (_, log) => (
        <div className="group relative inline-flex justify-end">
          <button
            type="button"
            onClick={() => setSelectedLog(log)}
            aria-label="View details"
            className="inline-flex h-9 w-9 items-center justify-center rounded-md border border-transparent text-slate-500 transition hover:border-indigo-100 hover:bg-indigo-50 hover:text-[#3144D3] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#3144D3] md:h-7 md:w-7"
          >
            <Eye size={16} />
          </button>

          <span
            role="tooltip"
            className="pointer-events-none absolute right-full top-1/2 z-40 mr-2 hidden -translate-y-1/2 whitespace-nowrap rounded-md bg-[#111A33] px-2 py-1 text-[11px] font-medium text-white opacity-0 shadow-md transition-opacity duration-150 group-hover:opacity-100 group-focus-within:opacity-100 sm:block"
          >
            View Details
          </span>
        </div>
      ),
    },
  ];

  const startRecord = total === 0 ? 0 : (page - 1) * PAGE_SIZE + 1;
  const endRecord = Math.min(page * PAGE_SIZE, total);
  const pageNumbers = getPageNumbers(page, pages);

  const comparisonKeys = selectedLog
    ? Array.from(
        new Set([
          ...Object.keys(selectedLog.old_values || {}),
          ...Object.keys(selectedLog.new_values || {}),
        ]),
      )
    : [];

  return (
    <div className="w-full space-y-3 px-4 py-3 lg:px-7 lg:py-3.5">
      {/* TOP SUBTITLE & REFRESH */}

      <div className="flex items-center justify-between gap-3">
        <p className="min-w-0 flex-1 text-[13px] leading-snug text-slate-500 sm:text-sm">
          Track and monitor system activities and user actions.
        </p>

        <Button
          size="small"
          variant="secondary"
          disabled={loading}
          onClick={() => setReloadKey((previous) => previous + 1)}
          aria-label="Refresh audit log"
          title="Refresh"
          className="shrink-0"
        >
          <RefreshCw
            size={14}
            aria-hidden="true"
            className={loading ? "animate-spin" : ""}
          />
          <span>Refresh</span>
        </Button>
      </div>

      {/* SUMMARY KPI CARDS */}

      <div className="grid grid-cols-2 gap-2.5 sm:gap-3 xl:grid-cols-4">
        <SummaryCard
          title="Total Activities"
          value={summary.total_activities}
          icon={ListChecks}
          cardClass="border-[#DCE7FF] bg-[#F0F5FF]"
          iconClass="bg-[#2563EB]"
        />

        <SummaryCard
          title="User Actions"
          value={summary.user_actions}
          icon={UserCheck}
          cardClass="border-[#D1FAE5] bg-[#ECFDF5]"
          iconClass="bg-[#10B981]"
        />

        <SummaryCard
          title="System Events"
          value={summary.system_events}
          icon={SettingsIcon}
          cardClass="border-[#FFEDD5] bg-[#FFF7ED]"
          iconClass="bg-[#F59E0B]"
        />

        <SummaryCard
          title="Security Events"
          value={summary.security_events}
          icon={ShieldCheck}
          cardClass="border-[#EDE9FE] bg-[#F5F3FF]"
          iconClass="bg-[#8B5CF6]"
        />
      </div>

      {/* ERROR MESSAGE */}

      {error && (
        <div
          role="alert"
          className="rounded-lg border border-red-200 bg-red-50 px-3.5 py-2 text-xs font-medium text-red-700"
        >
          {error}
        </div>
      )}

      {/* FILTER TOOLBAR */}

      <div className="rounded-xl border border-slate-200 bg-white p-3 shadow-2xs sm:p-2.5">
        <div className="flex flex-col gap-2.5 xl:flex-row xl:items-center">
          <div className="relative flex-1">
            <Search
              size={15}
              aria-hidden="true"
              className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400"
            />

            <input
              type="search"
              value={searchInput}
              onChange={(event) => setSearchInput(event.target.value)}
              placeholder="Search logs..."
              className="h-10 w-full rounded-lg border border-slate-200 bg-white pl-9 pr-3 text-[13px] text-[#111A33] outline-none transition placeholder:text-slate-400 focus:border-[#3144D3] focus:ring-2 focus:ring-[#3144D3]/10 sm:h-9"
              aria-label="Search audit log"
            />
          </div>

          <div className="grid grid-cols-2 gap-2.5 sm:flex sm:flex-wrap sm:items-center">
            <select
              value={moduleFilter}
              onChange={(event) => {
                setModuleFilter(event.target.value);
                setPage(1);
              }}
              className="h-10 w-full min-w-0 rounded-lg border border-slate-200 bg-white px-2.5 text-[13px] text-slate-700 outline-none transition focus:border-[#3144D3] sm:h-9 sm:w-36"
              aria-label="Filter by module"
            >
              <option value="">All Modules</option>
              {MODULE_OPTIONS.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>

            <select
              value={userFilter}
              onChange={(event) => {
                setUserFilter(event.target.value);
                setPage(1);
              }}
              className="h-10 w-full min-w-0 rounded-lg border border-slate-200 bg-white px-2.5 text-[13px] text-slate-700 outline-none transition focus:border-[#3144D3] sm:h-9 sm:w-44"
              aria-label="Filter by user"
            >
              <option value="">All Users</option>
              {userOptions.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.email}
                </option>
              ))}
            </select>

            <select
              value={actionFilter}
              onChange={(event) => {
                setActionFilter(event.target.value);
                setPage(1);
              }}
              className="h-10 w-full min-w-0 rounded-lg border border-slate-200 bg-white px-2.5 text-[13px] text-slate-700 outline-none transition focus:border-[#3144D3] sm:h-9 sm:w-32"
              aria-label="Filter by action"
            >
              <option value="">All Actions</option>
              {ACTION_OPTIONS.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>

            <select
              value={dateRange}
              onChange={(event) => {
                const next = event.target.value;
                setDateRange(next);
                if (next !== "custom") {
                  setFromDate("");
                  setToDate("");
                }
                setPage(1);
              }}
              className="h-10 w-full min-w-0 rounded-lg border border-slate-200 bg-white px-2.5 text-[13px] text-slate-700 outline-none transition focus:border-[#3144D3] sm:h-9 sm:w-36"
              aria-label="Filter by date range"
            >
              {DATE_RANGE_OPTIONS.map((option) => (
                <option key={option.value || "all"} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>

            {dateRange === "custom" && (
              <>
                <input
                  type="date"
                  value={fromDate}
                  onChange={(event) => {
                    setFromDate(event.target.value);
                    setPage(1);
                  }}
                  aria-label="From date"
                  className="h-10 w-full rounded-lg border border-slate-200 bg-white px-2.5 text-[13px] text-slate-700 outline-none transition focus:border-[#3144D3] sm:h-9 sm:w-36"
                />
                <input
                  type="date"
                  value={toDate}
                  onChange={(event) => {
                    setToDate(event.target.value);
                    setPage(1);
                  }}
                  aria-label="To date"
                  className="h-10 w-full rounded-lg border border-slate-200 bg-white px-2.5 text-[13px] text-slate-700 outline-none transition focus:border-[#3144D3] sm:h-9 sm:w-36"
                />
              </>
            )}

            <div className="col-span-2 flex justify-end sm:col-span-1">
              <Button
                variant="secondary"
                size="small"
                onClick={resetFilters}
              >
                <RotateCcw size={14} aria-hidden="true" />
                Reset
              </Button>
            </div>
          </div>
        </div>
      </div>

      {/* AUDIT TABLE / MOBILE CARDS */}

      <section className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-2xs">
        {/* Mobile Audit Cards (< 768px) */}
        <div className="md:hidden" aria-busy={loading}>
          {loading ? (
            <div className="data-table__state" role="status" aria-live="polite">
              <span className="data-table__spinner" aria-hidden="true" />
              <span>Loading data...</span>
            </div>
          ) : logs.length === 0 ? (
            <div className="data-table__state px-4 text-center">
              <span className="data-table__empty-title">
                No audit log entries found.
              </span>
            </div>
          ) : (
            <div className="divide-y divide-slate-200">
              {logs.map((log) => {
                const email = log.actor_email || log.user_email;
                const displayUser = email || "System";

                return (
                  <article key={log.id} className="space-y-2.5 p-3.5">
                    <div className="flex items-start justify-between gap-2.5">
                      <div className="flex min-w-0 flex-1 items-center gap-2.5">
                        <span
                          aria-hidden="true"
                          className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-[#3144D3] text-[11px] font-bold text-white"
                        >
                          {getUserInitials(email)}
                        </span>

                        <div className="min-w-0 flex-1">
                          <p className="break-all text-[13px] font-semibold text-[#111A33]">
                            {displayUser}
                          </p>
                          <p className="mt-0.5 text-[11.5px] text-slate-500">
                            {formatDateTime(log.created_at, {
                              includeSeconds: true,
                            })}
                          </p>
                        </div>
                      </div>

                      <button
                        type="button"
                        onClick={() => setSelectedLog(log)}
                        aria-label="View details"
                        className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg border border-slate-200 bg-white text-slate-600 transition hover:border-indigo-200 hover:bg-indigo-50 hover:text-[#3144D3] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#3144D3]"
                      >
                        <Eye size={17} aria-hidden="true" />
                      </button>
                    </div>

                    <div className="flex flex-wrap items-center gap-2">
                      <ModuleBadge
                        moduleName={log.module}
                        entityType={log.entity_type}
                      />
                      <ActionBadge action={log.action} />
                    </div>

                    <p className="text-xs leading-relaxed text-slate-600">
                      {buildActivityDetails(log)}
                    </p>
                  </article>
                );
              })}
            </div>
          )}
        </div>

        {/* Desktop & Tablet Table (>= 768px) */}
        <div className="hidden md:block">
          <DataTable
            columns={columns}
            data={logs}
            loading={loading}
            compact
            emptyMessage="No audit log entries found."
            className="rounded-none! border-0!"
          />
        </div>

        {/* PAGINATION FOOTER */}

        <div className="flex flex-col items-center justify-between gap-2.5 border-t border-slate-200 px-3.5 py-3 sm:flex-row sm:px-4 sm:py-2.5">
          <p className="text-center text-xs text-slate-500 sm:text-left">
            Showing{" "}
            <span className="font-semibold text-[#111A33]">
              {startRecord}–{endRecord}
            </span>{" "}
            of <span className="font-semibold text-[#111A33]">{total}</span>{" "}
            results
          </p>

          <div className="flex flex-wrap items-center justify-center gap-1.5">
            <button
              type="button"
              disabled={page <= 1 || loading}
              onClick={() => setPage((previous) => previous - 1)}
              className="flex h-9 items-center gap-1 rounded-lg border border-slate-200 px-2.5 text-xs font-medium text-slate-600 transition hover:bg-slate-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#3144D3] disabled:cursor-not-allowed disabled:opacity-40 sm:h-7 sm:rounded-md sm:px-2"
              aria-label="Previous page"
            >
              <ChevronLeft size={14} />
              <span className="hidden sm:inline">Previous</span>
            </button>

            {pageNumbers.map((pageNumber) => {
              const isCurrent = pageNumber === page;

              return (
                <button
                  key={pageNumber}
                  type="button"
                  disabled={loading}
                  onClick={() => setPage(pageNumber)}
                  aria-current={isCurrent ? "page" : undefined}
                  className={`flex h-9 min-w-[36px] items-center justify-center rounded-lg border px-2 text-xs font-semibold transition focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#3144D3] sm:h-7 sm:min-w-[28px] sm:rounded-md ${
                    isCurrent
                      ? "border-[#3144D3] bg-[#3144D3] text-white"
                      : "border-slate-200 bg-white text-slate-600 hover:bg-slate-50"
                  }`}
                >
                  {pageNumber}
                </button>
              );
            })}

            <button
              type="button"
              disabled={page >= pages || loading}
              onClick={() => setPage((previous) => previous + 1)}
              className="flex h-9 items-center gap-1 rounded-lg border border-slate-200 px-2.5 text-xs font-medium text-slate-600 transition hover:bg-slate-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#3144D3] disabled:cursor-not-allowed disabled:opacity-40 sm:h-7 sm:rounded-md sm:px-2"
              aria-label="Next page"
            >
              <span className="hidden sm:inline">Next</span>
              <ChevronRight size={14} />
            </button>
          </div>
        </div>
      </section>

      {/* VIEW DETAILS DIALOG */}

      <Dialog
        open={Boolean(selectedLog)}
        onClose={() => setSelectedLog(null)}
        title="Audit Log Details"
        description="Inspect who performed the change and compare previous and updated values."
        size="large"
        footer={
          <div className="flex w-full justify-end sm:w-auto">
            <Button
              variant="secondary"
              onClick={() => setSelectedLog(null)}
              className="w-full sm:w-auto"
            >
              Close
            </Button>
          </div>
        }
      >
        {selectedLog && (
          <div className="space-y-4">
            <div className="grid grid-cols-1 gap-3 rounded-xl border border-slate-200 bg-slate-50/70 p-3.5 text-xs sm:grid-cols-2">
              <div>
                <span className="block font-semibold uppercase tracking-wider text-slate-400">
                  Audit ID
                </span>
                <span className="mt-0.5 block break-all font-mono text-[11px] text-[#111A33]">
                  {selectedLog.id}
                </span>
              </div>

              <div>
                <span className="block font-semibold uppercase tracking-wider text-slate-400">
                  Timestamp
                </span>
                <span className="mt-0.5 block font-medium text-[#111A33]">
                  {formatDateTime(selectedLog.created_at, {
                    includeSeconds: true,
                  })}
                </span>
              </div>

              <div>
                <span className="block font-semibold uppercase tracking-wider text-slate-400">
                  Actor Email
                </span>
                <span className="mt-0.5 block font-semibold text-[#111A33]">
                  {selectedLog.actor_email || selectedLog.user_email || "System"}
                </span>
              </div>

              <div>
                <span className="block font-semibold uppercase tracking-wider text-slate-400">
                  Actor Role
                </span>
                <span className="mt-0.5 block font-medium text-[#111A33]">
                  {selectedLog.actor_role
                    ? formatFieldLabel(selectedLog.actor_role)
                    : "System"}
                </span>
              </div>

              <div>
                <span className="block font-semibold uppercase tracking-wider text-slate-400">
                  Module
                </span>
                <div className="mt-1">
                  <ModuleBadge
                    moduleName={selectedLog.module}
                    entityType={selectedLog.entity_type}
                  />
                </div>
              </div>

              <div>
                <span className="block font-semibold uppercase tracking-wider text-slate-400">
                  Action
                </span>
                <div className="mt-1">
                  <ActionBadge action={selectedLog.action} />
                </div>
              </div>

              <div>
                <span className="block font-semibold uppercase tracking-wider text-slate-400">
                  Entity Type
                </span>
                <span className="mt-0.5 block font-medium text-[#111A33]">
                  {formatFieldLabel(selectedLog.entity_type)}
                </span>
              </div>

              <div>
                <span className="block font-semibold uppercase tracking-wider text-slate-400">
                  Entity ID
                </span>
                <span className="mt-0.5 block break-all font-mono text-[11px] text-[#111A33]">
                  {selectedLog.entity_id}
                </span>
              </div>

              <div>
                <span className="block font-semibold uppercase tracking-wider text-slate-400">
                  IP Address
                </span>
                <span className="mt-0.5 block font-mono text-[11px] text-[#111A33]">
                  {selectedLog.ip_address || "Unavailable"}
                </span>
              </div>

              <div>
                <span className="block font-semibold uppercase tracking-wider text-slate-400">
                  Description
                </span>
                <span className="mt-0.5 block font-medium text-[#111A33]">
                  {selectedLog.description || buildActivityDetails(selectedLog)}
                </span>
              </div>
            </div>

            <div>
              <h3 className="mb-2 text-xs font-bold uppercase tracking-wider text-slate-500">
                Value Comparison
              </h3>

              {comparisonKeys.length === 0 ? (
                <p className="rounded-lg border border-slate-200 p-4 text-center text-xs text-slate-500">
                  No field changes recorded.
                </p>
              ) : (
                <>
                  {/* Mobile comparison cards */}
                  <div className="space-y-2 sm:hidden">
                    {comparisonKeys.map((fieldKey) => (
                      <div
                        key={fieldKey}
                        className="rounded-lg border border-slate-200 bg-slate-50/50 p-2.5 text-xs"
                      >
                        <p className="font-semibold text-[#111A33]">
                          {formatFieldLabel(fieldKey)}
                        </p>
                        <div className="mt-1.5 grid grid-cols-2 gap-2">
                          <div className="min-w-0">
                            <span className="block text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                              Previous
                            </span>
                            <span className="mt-0.5 block break-words text-slate-500">
                              {formatValue(selectedLog.old_values?.[fieldKey])}
                            </span>
                          </div>
                          <div className="min-w-0">
                            <span className="block text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                              Updated
                            </span>
                            <span className="mt-0.5 block break-words font-medium text-[#111A33]">
                              {formatValue(selectedLog.new_values?.[fieldKey])}
                            </span>
                          </div>
                        </div>
                      </div>
                    ))}
                  </div>

                  {/* Tablet & Desktop comparison table */}
                  <div className="hidden overflow-x-auto rounded-lg border border-slate-200 sm:block">
                    <table className="w-full min-w-[460px] border-collapse text-left text-xs">
                      <thead className="bg-slate-50 text-[11px] font-bold uppercase tracking-wider text-slate-500">
                        <tr>
                          <th className="border-b border-slate-200 px-3 py-2">
                            Field
                          </th>
                          <th className="border-b border-slate-200 px-3 py-2">
                            Previous Value
                          </th>
                          <th className="border-b border-slate-200 px-3 py-2">
                            Updated Value
                          </th>
                        </tr>
                      </thead>

                      <tbody className="divide-y divide-slate-100">
                        {comparisonKeys.map((fieldKey) => (
                          <tr key={fieldKey}>
                            <td className="px-3 py-2 font-semibold text-[#111A33]">
                              {formatFieldLabel(fieldKey)}
                            </td>
                            <td className="px-3 py-2 text-slate-500">
                              {formatValue(selectedLog.old_values?.[fieldKey])}
                            </td>
                            <td className="px-3 py-2 font-medium text-[#111A33]">
                              {formatValue(selectedLog.new_values?.[fieldKey])}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </>
              )}
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div>
                <h4 className="mb-1 text-[11px] font-bold uppercase tracking-wider text-slate-400">
                  Previous JSON
                </h4>
                <pre className="max-h-36 overflow-auto rounded-lg border border-slate-200 bg-slate-50 p-2.5 text-[11px] text-slate-600">
                  {selectedLog.old_values
                    ? JSON.stringify(selectedLog.old_values, null, 2)
                    : "null"}
                </pre>
              </div>
              <div>
                <h4 className="mb-1 text-[11px] font-bold uppercase tracking-wider text-slate-400">
                  Updated JSON
                </h4>
                <pre className="max-h-36 overflow-auto rounded-lg border border-slate-200 bg-slate-50 p-2.5 text-[11px] text-[#111A33]">
                  {selectedLog.new_values
                    ? JSON.stringify(selectedLog.new_values, null, 2)
                    : "null"}
                </pre>
              </div>
            </div>
          </div>
        )}
      </Dialog>
    </div>
  );
}

export default AuditLog;
