import { useEffect, useState } from "react";
import {
  AlertCircle,
  Bell,
  CheckCircle2,
  Clock,
  Eye,
  Mail,
  MessageSquare,
  RefreshCw,
  RotateCcw,
  Search,
  Send,
} from "lucide-react";

import DataTable from "../../components/common/DataTable";
import Dialog from "../../components/common/Dialog";
import Button from "../../components/common/Button";
import SummaryCard from "../../components/common/SummaryCard";
import PaginationBar from "../../components/common/PaginationBar";
import { useAuth } from "../../context/useAuth";
import {
  getNotifications,
  resendNotification,
} from "../../api/notifications";
import { formatDateTime, getErrorMessage } from "../../utils/formatters";

const PAGE_SIZE = 20;

const STATUS_OPTIONS = [
  { value: "", label: "All Statuses" },
  { value: "pending", label: "Pending" },
  { value: "sent", label: "Sent" },
  { value: "failed", label: "Failed" },
];

const CHANNEL_OPTIONS = [
  { value: "", label: "All Channels" },
  { value: "email", label: "Email" },
  { value: "sms", label: "SMS" },
];

const STATUS_META = {
  pending: {
    label: "Pending",
    className:
      "border-amber-200 bg-amber-50 text-amber-800 dark:border-amber-500/30 dark:bg-amber-500/15 dark:text-amber-300",
    Icon: Clock,
  },
  sent: {
    label: "Sent",
    className:
      "border-emerald-200 bg-emerald-50 text-emerald-800 dark:border-emerald-500/30 dark:bg-emerald-500/15 dark:text-emerald-300",
    Icon: CheckCircle2,
  },
  failed: {
    label: "Failed",
    className:
      "border-rose-200 bg-rose-50 text-rose-800 dark:border-rose-500/30 dark:bg-rose-500/15 dark:text-rose-300",
    Icon: AlertCircle,
  },
};

function StatusBadge({ status }) {
  const meta = STATUS_META[status] || STATUS_META.pending;
  const Icon = meta.Icon;
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-xs font-semibold ${meta.className}`}
    >
      <Icon size={12} aria-hidden="true" />
      <span>{meta.label}</span>
    </span>
  );
}

function ChannelBadge({ channel }) {
  const isSms = channel === "sms";
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-md border px-2 py-0.5 text-xs font-semibold uppercase tracking-wide ${
        isSms
          ? "border-indigo-200 bg-indigo-50 text-indigo-700 dark:border-indigo-500/30 dark:bg-indigo-500/15 dark:text-indigo-300"
          : "border-sky-200 bg-sky-50 text-sky-700 dark:border-sky-500/30 dark:bg-sky-500/15 dark:text-sky-300"
      }`}
    >
      {isSms ? (
        <MessageSquare size={12} aria-hidden="true" />
      ) : (
        <Mail size={12} aria-hidden="true" />
      )}
      <span>{channel}</span>
    </span>
  );
}

function Notifications() {
  const { role } = useAuth();
  const canResend = role === "admin" || role === "dispatcher";

  const [items, setItems] = useState([]);
  const [total, setTotal] = useState(0);
  const [pages, setPages] = useState(1);
  const [summary, setSummary] = useState({
    total_notifications: 0,
    pending_count: 0,
    sent_count: 0,
    failed_count: 0,
  });

  const [page, setPage] = useState(1);
  const [searchInput, setSearchInput] = useState("");
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [channelFilter, setChannelFilter] = useState("");
  const [reloadKey, setReloadKey] = useState(0);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");

  const [selectedNotification, setSelectedNotification] = useState(null);
  const [pendingResend, setPendingResend] = useState(null);
  const [resendReason, setResendReason] = useState("");
  const [resending, setResending] = useState(false);
  const [resendError, setResendError] = useState("");

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setPage(1);
      setSearch(searchInput.trim());
    }, 250);
    return () => window.clearTimeout(timer);
  }, [searchInput]);

  useEffect(() => {
    let active = true;
    const timer = window.setTimeout(() => {
      setLoading(true);
      setError("");

      const params = {
        page,
        page_size: PAGE_SIZE,
      };
      if (statusFilter) params.status = statusFilter;
      if (channelFilter) params.channel = channelFilter;
      if (search) params.search = search;

      getNotifications(params)
        .then((data) => {
          if (!active) return;
          setItems(Array.isArray(data?.items) ? data.items : []);
          setTotal(Number(data?.total || 0));
          setPages(Math.max(1, Number(data?.pages || 1)));
          setSummary(
            data?.summary || {
              total_notifications: 0,
              pending_count: 0,
              sent_count: 0,
              failed_count: 0,
            },
          );
        })
        .catch((err) => {
          if (!active) return;
          setError(getErrorMessage(err, "Unable to load notifications."));
        })
        .finally(() => {
          if (active) {
            setLoading(false);
          }
        });
    }, 0);

    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [page, search, statusFilter, channelFilter, reloadKey]);

  const handleResetFilters = () => {
    setSearchInput("");
    setSearch("");
    setStatusFilter("");
    setChannelFilter("");
    setPage(1);
    setError("");
  };

  const openResendConfirm = (item) => {
    if (!canResend || item?.status !== "failed") return;
    setPendingResend(item);
    setResendReason("");
    setResendError("");
  };

  const closeResendConfirm = () => {
    if (resending) return;
    setPendingResend(null);
    setResendReason("");
    setResendError("");
  };

  const handleConfirmResend = async () => {
    if (!pendingResend || resending) return;
    try {
      setResending(true);
      setResendError("");
      setError("");
      setSuccess("");

      const trimmedReason = resendReason.trim();
      const updated = await resendNotification(
        pendingResend.id,
        trimmedReason ? { reason: trimmedReason } : null,
      );

      setPendingResend(null);
      setResendReason("");
      if (selectedNotification?.id === updated.id) {
        setSelectedNotification(updated);
      }
      setSuccess(
        `Notification to ${updated.recipient} re-queued for delivery.`,
      );
      setReloadKey((k) => k + 1);
    } catch (err) {
      setResendError(
        getErrorMessage(err, "Unable to resend notification."),
      );
    } finally {
      setResending(false);
    }
  };

  const columns = [
    {
      key: "created_at",
      label: "Created",
      width: "16%",
      render: (value) => (
        <span className="whitespace-nowrap text-xs text-slate-600">
          {formatDateTime(value, { includeSeconds: true })}
        </span>
      ),
    },
    {
      key: "order_number",
      label: "Order",
      width: "16%",
      render: (value, row) => (
        <div className="min-w-0">
          <span className="block truncate font-semibold text-[#111A33]">
            {value || row.order_id}
          </span>
          {row.customer_name && (
            <span className="block truncate text-xs text-slate-500">
              {row.customer_name}
            </span>
          )}
        </div>
      ),
    },
    {
      key: "channel",
      label: "Channel",
      width: "10%",
      render: (value) => <ChannelBadge channel={value} />,
    },
    {
      key: "recipient",
      label: "Recipient & Subject",
      width: "26%",
      render: (value, row) => (
        <div className="min-w-0 max-w-[260px]">
          <span className="block truncate font-medium text-[#111A33]">
            {value}
          </span>
          <span
            title={row.subject || row.body}
            className="block truncate text-xs text-slate-500"
          >
            {row.subject || row.body}
          </span>
        </div>
      ),
    },
    {
      key: "status",
      label: "Status",
      width: "12%",
      render: (value) => <StatusBadge status={value} />,
    },
    {
      key: "attempts",
      label: "Attempts",
      width: "8%",
      render: (value) => (
        <span className="text-sm font-semibold text-slate-700">
          {value ?? 0}
        </span>
      ),
    },
    {
      key: "actions",
      label: "Actions",
      width: "12%",
      headerClassName: "text-right!",
      cellClassName: "text-right!",
      render: (_, row) => (
        <div className="inline-flex items-center justify-end gap-1.5">
          <Button
            size="small"
            variant="secondary"
            onClick={() => setSelectedNotification(row)}
            aria-label={`View notification for ${row.recipient}`}
          >
            <Eye size={14} aria-hidden="true" />
            <span>Details</span>
          </Button>
          {canResend && row.status === "failed" && (
            <Button
              size="small"
              variant="primary"
              onClick={() => openResendConfirm(row)}
              aria-label={`Resend notification to ${row.recipient}`}
            >
              <Send size={14} aria-hidden="true" />
              <span>Resend</span>
            </Button>
          )}
        </div>
      ),
    },
  ];

  const hasActiveFilters = Boolean(searchInput || statusFilter || channelFilter);

  return (
    <div className="page-shell">
      <div className="page-toolbar">
        <div className="page-toolbar__copy">
          
        </div>

        <div className="page-toolbar__actions">
          <Button
            size="small"
            variant="secondary"
            disabled={loading}
            onClick={() => setReloadKey((prev) => prev + 1)}
            aria-label="Refresh notifications"
          >
            <RefreshCw
              size={14}
              aria-hidden="true"
              className={loading ? "animate-spin" : ""}
            />
            <span>Refresh</span>
          </Button>
        </div>
      </div>

      <div className="summary-grid">
        <SummaryCard
          title="Total Notifications"
          value={summary.total_notifications}
          icon={Bell}
          tone="blue"
          loading={loading && items.length === 0}
        />
        <SummaryCard
          title="Pending"
          value={summary.pending_count}
          icon={Clock}
          tone="amber"
          loading={loading && items.length === 0}
        />
        <SummaryCard
          title="Sent"
          value={summary.sent_count}
          icon={CheckCircle2}
          tone="emerald"
          loading={loading && items.length === 0}
        />
        <SummaryCard
          title="Failed"
          value={summary.failed_count}
          icon={AlertCircle}
          tone="indigo"
          loading={loading && items.length === 0}
        />
      </div>

      {error && (
        <div role="alert" className="alert alert--error">
          {error}
        </div>
      )}

      {success && (
        <div role="status" className="alert alert--success">
          {success}
        </div>
      )}

      <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
        <div className="flex flex-col gap-3 md:flex-row md:items-center">
          <div className="relative w-full md:w-80">
            <Search
              size={16}
              aria-hidden="true"
              className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-slate-400"
            />
            <input
              type="search"
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              placeholder="Search"
              aria-label="Search notifications"
              className="h-10 w-full rounded-lg border border-slate-300 bg-white pl-9 pr-3 text-sm text-slate-900 placeholder:text-slate-400 focus:border-[#3144D3] focus:outline-none"
            />
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            <select
              value={statusFilter}
              onChange={(e) => {
                setStatusFilter(e.target.value);
                setPage(1);
              }}
              aria-label="Filter by delivery status"
              className="h-10 rounded-lg border border-slate-300 bg-white px-3 text-sm text-slate-800 focus:border-[#3144D3] focus:outline-none"
            >
              {STATUS_OPTIONS.map((opt) => (
                <option key={opt.value || "all"} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>

            <select
              value={channelFilter}
              onChange={(e) => {
                setChannelFilter(e.target.value);
                setPage(1);
              }}
              aria-label="Filter by channel"
              className="h-10 rounded-lg border border-slate-300 bg-white px-3 text-sm text-slate-800 focus:border-[#3144D3] focus:outline-none"
            >
              {CHANNEL_OPTIONS.map((opt) => (
                <option key={opt.value || "all"} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>

            {hasActiveFilters && (
              <Button
                size="small"
                variant="secondary"
                onClick={handleResetFilters}
              >
                <RotateCcw size={14} aria-hidden="true" />
                <span>Reset</span>
              </Button>
            )}
          </div>
        </div>

        {/* Desktop Table */}
        <div className="mt-4 hidden md:block">
          <DataTable
            columns={columns}
            data={items}
            loading={loading}
            emptyMessage="No notifications match the selected filters."
          />
        </div>

        {/* Mobile Cards */}
        <div className="mt-4 space-y-3 md:hidden">
          {loading && items.length === 0 ? (
            <div className="rounded-lg border border-slate-200 p-4 text-center text-sm text-slate-500">
              Loading notifications...
            </div>
          ) : items.length === 0 ? (
            <div className="rounded-lg border border-slate-200 p-4 text-center text-sm text-slate-500">
              No notifications match the selected filters.
            </div>
          ) : (
            items.map((row) => (
              <article
                key={row.id}
                className="rounded-lg border border-slate-200 p-3.5 shadow-2xs"
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <p className="truncate text-sm font-semibold text-[#111A33]">
                      {row.order_number || row.order_id}
                    </p>
                    <p className="truncate text-xs text-slate-500">
                      {row.recipient}
                    </p>
                  </div>
                  <StatusBadge status={row.status} />
                </div>

                <div className="mt-2 flex flex-wrap items-center gap-2 text-xs text-slate-600">
                  <ChannelBadge channel={row.channel} />
                  <span>Attempts: {row.attempts}</span>
                  <span>{formatDateTime(row.created_at)}</span>
                </div>

                {row.subject && (
                  <p className="mt-2 truncate text-xs font-medium text-slate-700">
                    {row.subject}
                  </p>
                )}

                {row.error && (
                  <p className="mt-1 line-clamp-2 text-xs text-rose-600">
                    {row.error}
                  </p>
                )}

                <div className="mt-3 flex flex-wrap justify-end gap-2">
                  <Button
                    size="small"
                    variant="secondary"
                    onClick={() => setSelectedNotification(row)}
                  >
                    <Eye size={14} aria-hidden="true" />
                    <span>Details</span>
                  </Button>
                  {canResend && row.status === "failed" && (
                    <Button
                      size="small"
                      variant="primary"
                      onClick={() => openResendConfirm(row)}
                    >
                      <Send size={14} aria-hidden="true" />
                      <span>Resend</span>
                    </Button>
                  )}
                </div>
              </article>
            ))
          )}
        </div>

        <div className="mt-4">
          <PaginationBar
            total={total}
            page={page}
            pageSize={PAGE_SIZE}
            totalPages={pages}
            itemLabel="notifications"
            loading={loading}
            onPageChange={setPage}
            showPageCount
          />
        </div>
      </div>

      {/* Notification Details Dialog */}
      <Dialog
        open={Boolean(selectedNotification)}
        onClose={() => setSelectedNotification(null)}
        title="Notification Details"
        description={
          selectedNotification
            ? `Order ${selectedNotification.order_number || selectedNotification.order_id}`
            : ""
        }
        footer={
          selectedNotification ? (
            <div className="flex justify-end gap-2">
              {canResend && selectedNotification.status === "failed" && (
                <Button
                  variant="primary"
                  onClick={() => openResendConfirm(selectedNotification)}
                >
                  <Send size={14} aria-hidden="true" />
                  <span>Resend Notification</span>
                </Button>
              )}
              <Button
                variant="secondary"
                onClick={() => setSelectedNotification(null)}
              >
                Close
              </Button>
            </div>
          ) : null
        }
      >
        {selectedNotification && (
          <div className="space-y-4 text-sm">
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div>
                <p className="text-xs font-medium text-slate-500">Status</p>
                <div className="mt-1">
                  <StatusBadge status={selectedNotification.status} />
                </div>
              </div>
              <div>
                <p className="text-xs font-medium text-slate-500">Channel</p>
                <div className="mt-1">
                  <ChannelBadge channel={selectedNotification.channel} />
                </div>
              </div>
              <div>
                <p className="text-xs font-medium text-slate-500">Recipient</p>
                <p className="mt-0.5 font-medium text-slate-900">
                  {selectedNotification.recipient}
                </p>
              </div>
              <div>
                <p className="text-xs font-medium text-slate-500">Attempts</p>
                <p className="mt-0.5 font-semibold text-slate-900">
                  {selectedNotification.attempts}
                </p>
              </div>
              <div>
                <p className="text-xs font-medium text-slate-500">Created At</p>
                <p className="mt-0.5 text-slate-700">
                  {formatDateTime(selectedNotification.created_at, {
                    includeSeconds: true,
                  })}
                </p>
              </div>
              <div>
                <p className="text-xs font-medium text-slate-500">Sent At</p>
                <p className="mt-0.5 text-slate-700">
                  {selectedNotification.sent_at
                    ? formatDateTime(selectedNotification.sent_at, {
                        includeSeconds: true,
                      })
                    : "Not sent"}
                </p>
              </div>
            </div>

            {selectedNotification.subject && (
              <div>
                <p className="text-xs font-medium text-slate-500">Subject</p>
                <p className="mt-1 font-medium text-slate-900">
                  {selectedNotification.subject}
                </p>
              </div>
            )}

            <div>
              <p className="text-xs font-medium text-slate-500">Message Body</p>
              <div className="mt-1 whitespace-pre-wrap rounded-lg border border-slate-200 bg-slate-50 p-3 text-slate-800">
                {selectedNotification.body}
              </div>
            </div>

            {selectedNotification.error && (
              <div>
                <p className="text-xs font-medium text-rose-600">Last Error</p>
                <div
                  role="alert"
                  className="mt-1 rounded-lg border border-rose-200 bg-rose-50 p-3 text-rose-800"
                >
                  {selectedNotification.error}
                </div>
              </div>
            )}
          </div>
        )}
      </Dialog>

      {/* Resend Confirmation Dialog */}
      <Dialog
        open={Boolean(pendingResend)}
        onClose={closeResendConfirm}
        title="Resend Failed Notification"
        description={
          pendingResend
            ? `Queue notification to ${pendingResend.recipient} for immediate retry?`
            : ""
        }
        footer={
          <div className="flex justify-end gap-2">
            <Button
              variant="secondary"
              disabled={resending}
              onClick={closeResendConfirm}
            >
              Cancel
            </Button>
            <Button
              variant="primary"
              disabled={resending}
              onClick={handleConfirmResend}
            >
              <Send size={14} aria-hidden="true" />
              <span>{resending ? "Queuing..." : "Confirm Resend"}</span>
            </Button>
          </div>
        }
      >
        <div className="space-y-3 text-sm">
          {resendError && (
            <div role="alert" className="alert alert--error">
              {resendError}
            </div>
          )}

          <p className="text-slate-600">
            This resets the failure counter and places the notification back in the pending delivery queue.
          </p>

          <div>
            <label
              htmlFor="resend-reason"
              className="block text-xs font-medium text-slate-700"
            >
              Optional Reason (recorded in Audit Log)
            </label>
            <input
              id="resend-reason"
              type="text"
              value={resendReason}
              onChange={(e) => setResendReason(e.target.value)}
              placeholder="e.g. Verified customer contact or transient outage resolved"
              maxLength={255}
              className="mt-1 h-10 w-full rounded-lg border border-slate-300 bg-white px-3 text-sm text-slate-900 focus:border-[#3144D3] focus:outline-none"
            />
          </div>
        </div>
      </Dialog>
    </div>
  );
}

export default Notifications;
