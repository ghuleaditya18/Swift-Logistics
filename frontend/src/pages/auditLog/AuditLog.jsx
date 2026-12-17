import { useEffect, useState } from "react";
import {
  Search,
  Eye,
  RotateCcw,
  RefreshCw,
  ChevronLeft,
  ChevronRight,
} from "lucide-react";

import DataTable from "../../components/common/DataTable";
import Dialog from "../../components/common/Dialog";
import Button from "../../components/common/Button";
import { getAuditLogs } from "../../api/auditLog";

// --------------------------------------------------
// CONSTANTS
// --------------------------------------------------

const PAGE_SIZE = 20;

const ACTION_OPTIONS = [
  { value: "CREATE", label: "CREATE" },
  { value: "UPDATE", label: "UPDATE" },
  { value: "DELETE", label: "DELETE" },
];

const ENTITY_OPTIONS = [
  { value: "settings", label: "Settings" },
  { value: "users", label: "Users" },
  { value: "orders", label: "Orders" },
  { value: "drivers", label: "Drivers" },
];

// --------------------------------------------------
// HELPERS
// --------------------------------------------------

function getErrorMessage(error) {
  const data = error.response?.data;

  if (data?.error?.message) {
    return data.error.message;
  }

  if (typeof data?.detail === "string") {
    return data.detail;
  }

  return error.message || "Unable to load audit log records.";
}

function formatDateTime(value) {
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
    second: "2-digit",
    hour12: false,
  }).format(date);

  return `${datePart} ${timePart}`;
}

function formatFieldLabel(key) {
  return String(key)
    .replace(/_/g, " ")
    .replace(/\b\w/g, (char) => char.toUpperCase());
}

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

function summarizeValues(values) {
  if (!values || typeof values !== "object") {
    return "—";
  }

  const entries = Object.entries(values);
  if (entries.length === 0) {
    return "—";
  }

  const preview = entries
    .slice(0, 2)
    .map(([key, val]) => `${formatFieldLabel(key)}: ${formatValue(val)}`)
    .join(", ");

  if (entries.length > 2) {
    return `${preview} (+${entries.length - 2} more)`;
  }

  return preview;
}

function getPageNumbers(currentPage, totalPages) {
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
}

// --------------------------------------------------
// BADGES
// --------------------------------------------------

function ActionBadge({ action }) {
  const normalized = (action || "").toUpperCase();

  const styles = {
    CREATE: "border-emerald-200 bg-emerald-50 text-emerald-700",
    UPDATE: "border-blue-200 bg-blue-50 text-[#3144D3]",
    DELETE: "border-red-200 bg-red-50 text-red-700",
  };

  return (
    <span
      className={`inline-flex rounded-full border px-2.5 py-0.5 text-xs font-semibold ${
        styles[normalized] || "border-slate-200 bg-slate-100 text-slate-700"
      }`}
    >
      {normalized || "ACTION"}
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

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const [searchInput, setSearchInput] = useState("");
  const [search, setSearch] = useState("");
  const [actionFilter, setActionFilter] = useState("");
  const [entityFilter, setEntityFilter] = useState("");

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
    if (actionFilter) params.action = actionFilter;
    if (entityFilter) params.entity_type = entityFilter;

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
  }, [page, search, actionFilter, entityFilter, reloadKey]);

  const resetFilters = () => {
    setSearchInput("");
    setSearch("");
    setActionFilter("");
    setEntityFilter("");
    setPage(1);
    setError("");
  };

  const columns = [
    {
      key: "user_email",
      label: "User",
      width: "18%",
      render: (value) => (
        <span className="block whitespace-nowrap font-medium text-[#111A33]">
          {value || "System"}
        </span>
      ),
    },
    {
      key: "action",
      label: "Action",
      width: "10%",
      render: (value) => <ActionBadge action={value} />,
    },
    {
      key: "entity_type",
      label: "Entity",
      width: "12%",
      render: (value) => (
        <span className="whitespace-nowrap font-medium capitalize text-slate-700">
          {value || "—"}
        </span>
      ),
    },
    {
      key: "old_values",
      label: "Old Values",
      width: "21%",
      render: (value) => (
        <span
          title={summarizeValues(value)}
          className="block max-w-[230px] truncate text-xs text-slate-500"
        >
          {summarizeValues(value)}
        </span>
      ),
    },
    {
      key: "new_values",
      label: "New Values",
      width: "21%",
      render: (value) => (
        <span
          title={summarizeValues(value)}
          className="block max-w-[230px] truncate text-xs text-[#111A33]"
        >
          {summarizeValues(value)}
        </span>
      ),
    },
    {
      key: "created_at",
      label: "Timestamp",
      width: "12%",
      render: (value) => (
        <span className="whitespace-nowrap text-xs text-slate-600">
          {formatDateTime(value)}
        </span>
      ),
    },
    {
      key: "actions",
      label: "Actions",
      width: "6%",
      headerClassName: "text-right!",
      cellClassName: "text-right!",
      render: (_, log) => (
        <div className="group relative inline-flex justify-end">
          <button
            type="button"
            onClick={() => setSelectedLog(log)}
            aria-label="View details"
            className="inline-flex h-8 w-8 items-center justify-center rounded-md border border-transparent text-slate-500 transition hover:border-indigo-100 hover:bg-indigo-50 hover:text-[#3144D3] md:h-7 md:w-7"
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
    <div className="w-full space-y-2.5 px-4 py-3 min-[769px]:px-7 min-[769px]:py-3.5">
      {/* TOP SUBTITLE & REFRESH */}

      <div className="flex items-center justify-between gap-3">
        <p className="min-w-0 text-[13px] text-slate-500 sm:text-sm">
          Track system configuration, account, and operational changes.
        </p>

        <Button
          size="small"
          variant="secondary"
          disabled={loading}
          onClick={() => setReloadKey((previous) => previous + 1)}
          className="shrink-0 whitespace-nowrap"
        >
          <RefreshCw size={14} className={loading ? "animate-spin" : ""} />
          Refresh
        </Button>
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

      <div className="flex flex-col gap-2 lg:flex-row lg:items-center lg:gap-2.5">
        <div className="relative flex-1">
          <Search
            size={15}
            className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400"
          />

          <input
            type="search"
            value={searchInput}
            onChange={(event) => setSearchInput(event.target.value)}
            placeholder="Search by user email, action, or entity..."
            className="h-9 w-full rounded-lg border border-slate-200 bg-white pl-9 pr-3 text-[13px] text-[#111A33] outline-none transition placeholder:text-slate-400 focus:border-[#3144D3] focus:ring-2 focus:ring-[#3144D3]/10"
            aria-label="Search audit log"
          />
        </div>

        <div className="grid grid-cols-2 items-center gap-2 min-[360px]:grid-cols-[1fr_1fr_auto] sm:flex sm:flex-wrap sm:gap-2.5">
          <select
            value={actionFilter}
            onChange={(event) => {
              setActionFilter(event.target.value);
              setPage(1);
            }}
            className="h-9 w-full min-w-0 rounded-lg border border-slate-200 bg-white px-2.5 text-[13px] text-slate-600 outline-none transition focus:border-[#3144D3] sm:w-40"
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
            value={entityFilter}
            onChange={(event) => {
              setEntityFilter(event.target.value);
              setPage(1);
            }}
            className="h-9 w-full min-w-0 rounded-lg border border-slate-200 bg-white px-2.5 text-[13px] text-slate-600 outline-none transition focus:border-[#3144D3] sm:w-40"
            aria-label="Filter by entity"
          >
            <option value="">All Entities</option>

            {ENTITY_OPTIONS.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>

          <button
            type="button"
            onClick={resetFilters}
            className="col-span-2 flex h-9 shrink-0 items-center justify-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 text-[13px] font-medium text-slate-600 transition hover:border-[#3144D3] hover:text-[#3144D3] min-[360px]:col-span-1 sm:px-3.5"
          >
            <RotateCcw size={14} />
            Reset
          </button>
        </div>
      </div>

      {/* AUDIT TABLE CARD */}

      <section className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-2xs">
        <DataTable
          columns={columns}
          data={logs}
          loading={loading}
          compact
          emptyMessage="No audit log entries found."
          className="rounded-none! border-0!"
        />

        {/* PAGINATION FOOTER */}

        <div className="flex flex-col items-center justify-between gap-2 border-t border-slate-200 px-3.5 py-2.5 sm:flex-row sm:px-4 sm:py-2">
          <p className="text-center text-xs text-slate-500 sm:text-left">
            Showing{" "}
            <span className="font-semibold text-[#111A33]">
              {startRecord} - {endRecord}
            </span>{" "}
            of <span className="font-semibold text-[#111A33]">{total}</span>{" "}
            entries{" "}
            <span className="text-slate-400">
              · Page {page} of {pages}
            </span>
          </p>

          <div className="flex flex-wrap items-center justify-center gap-1">
            <button
              type="button"
              disabled={page <= 1 || loading}
              onClick={() => setPage((previous) => previous - 1)}
              className="flex h-7 w-7 items-center justify-center rounded-md border border-slate-200 text-slate-600 transition hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-40"
              aria-label="Previous page"
            >
              <ChevronLeft size={15} />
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
                  className={`flex h-7 min-w-[28px] items-center justify-center rounded-md border px-2 text-xs font-semibold transition ${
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
              className="flex h-7 w-7 items-center justify-center rounded-md border border-slate-200 text-slate-600 transition hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-40"
              aria-label="Next page"
            >
              <ChevronRight size={15} />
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
                  User
                </span>
                <span className="mt-0.5 block font-semibold text-[#111A33]">
                  {selectedLog.user_email || "System"}
                </span>
              </div>

              <div>
                <span className="block font-semibold uppercase tracking-wider text-slate-400">
                  Timestamp
                </span>
                <span className="mt-0.5 block font-medium text-[#111A33]">
                  {formatDateTime(selectedLog.created_at)}
                </span>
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
                  Entity
                </span>
                <span className="mt-0.5 block font-medium capitalize text-[#111A33]">
                  {selectedLog.entity_type} ({selectedLog.entity_id})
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
                <div className="overflow-x-auto rounded-lg border border-slate-200">
                  <table className="w-full min-w-[460px] border-collapse text-left text-xs">
                    <thead className="bg-slate-50 text-[11px] font-bold uppercase tracking-wider text-slate-500">
                      <tr>
                        <th className="border-b border-slate-200 px-3 py-2">
                          Field
                        </th>
                        <th className="border-b border-slate-200 px-3 py-2">
                          Old Value
                        </th>
                        <th className="border-b border-slate-200 px-3 py-2">
                          New Value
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
              )}
            </div>
          </div>
        )}
      </Dialog>
    </div>
  );
}

export default AuditLog;
