import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  Users as UsersIcon,
  Truck,
  Headset,
  ClipboardList,
  Package,
  MapPin,
  Receipt,
  BarChart3,
  ArrowRight,
  RefreshCw,
} from "lucide-react";

import DataTable from "../../components/common/DataTable";
import Button from "../../components/common/Button";
import SummaryCard from "../../components/common/SummaryCard";
import { useAuth } from "../../context/useAuth";
import { getUsers } from "../../api/users";
import { getAuditLogs } from "../../api/auditLog";
import {
  formatDateTime,
  formatFieldLabel,
  getErrorMessage,
} from "../../utils/formatters";

const DISPATCHER_MODULES = [
  {
    title: "Orders",
    path: "/orders",
    icon: Package,
    accentClass: "bg-blue-50 text-[#3144D3]",
  },
  {
    title: "Live Map",
    path: "/live-map",
    icon: MapPin,
    accentClass: "bg-emerald-50 text-emerald-700",
  },
  {
    title: "Invoices",
    path: "/invoices",
    icon: Receipt,
    accentClass: "bg-amber-50 text-amber-700",
  },
  {
    title: "Reports",
    path: "/reports",
    icon: BarChart3,
    accentClass: "bg-purple-50 text-purple-700",
  },
];

const READABLE_STATUS_LABELS = {
  pending: "Pending",
  assigned: "Assigned",
  in_transit: "In transit",
  delivered: "Delivered",
  failed: "Failed",
  cancelled: "Cancelled",
  available: "Available",
  busy: "Busy",
  offline: "Offline",
};

function formatStatusToken(token = "") {
  const lower = String(token).toLowerCase();
  if (READABLE_STATUS_LABELS[lower]) {
    return READABLE_STATUS_LABELS[lower];
  }
  const spaced = lower.replace(/_/g, " ");
  return spaced.charAt(0).toUpperCase() + spaced.slice(1);
}

function formatActivitySummary(description) {
  if (!description) return "Activity recorded";

  return String(description).replace(
    /\b(in_transit|pending|assigned|delivered|failed|cancelled|available|busy|offline)\b/g,
    (match) => formatStatusToken(match),
  );
}

function ActionBadge({ action }) {
  return (
    <span className="inline-flex whitespace-nowrap rounded-full border border-blue-200/70 bg-blue-50 px-2.5 py-0.5 text-xs font-semibold text-[#3144D3]">
      {formatFieldLabel((action || "").toLowerCase())}
    </span>
  );
}

function Dashboard() {
  const navigate = useNavigate();
  const { role } = useAuth();
  const isAdmin = role === "admin";

  const [loading, setLoading] = useState(isAdmin);
  const [error, setError] = useState("");
  const [reloadKey, setReloadKey] = useState(0);
  const [userSummary, setUserSummary] = useState({
    total_users: 0,
    admins: 0,
    dispatchers: 0,
    drivers: 0,
  });
  const [auditSummary, setAuditSummary] = useState({
    total_activities: 0,
    user_actions: 0,
  });
  const [recentLogs, setRecentLogs] = useState([]);

  useEffect(() => {
    if (!isAdmin) {
      return;
    }

    let isCurrent = true;

    const loadDashboardData = async () => {
      try {
        const [usersData, auditData] = await Promise.all([
          getUsers({ page: 1, page_size: 1 }),
          getAuditLogs({ page: 1, page_size: 5 }),
        ]);

        if (!isCurrent) return;

        setUserSummary({
          total_users: usersData?.summary?.total_users ?? 0,
          admins: usersData?.summary?.admins ?? 0,
          dispatchers: usersData?.summary?.dispatchers ?? 0,
          drivers: usersData?.summary?.drivers ?? 0,
        });

        setAuditSummary({
          total_activities: auditData?.summary?.total_activities ?? 0,
          user_actions: auditData?.summary?.user_actions ?? 0,
        });

        setRecentLogs((auditData?.items || []).slice(0, 5));
      } catch (err) {
        if (!isCurrent) return;
        setError(getErrorMessage(err, "Unable to load dashboard summary."));
      } finally {
        if (isCurrent) {
          setLoading(false);
        }
      }
    };

    loadDashboardData();

    return () => {
      isCurrent = false;
    };
  }, [isAdmin, reloadKey]);

  const recentColumns = [
    {
      key: "created_at",
      label: "Date & Time",
      width: "1%",
      headerClassName: "whitespace-nowrap",
      cellClassName: "whitespace-nowrap",
      render: (value) => (
        <span className="whitespace-nowrap text-slate-600">
          {formatDateTime(value)}
        </span>
      ),
    },
    {
      key: "actor_email",
      label: "User",
      width: "1%",
      headerClassName: "whitespace-nowrap",
      cellClassName: "whitespace-nowrap",
      render: (value, row) => (
        <span className="block max-w-[240px] truncate whitespace-nowrap font-medium text-[#111A33]">
          {value || row.user_email || "System"}
        </span>
      ),
    },
    {
      key: "action",
      label: "Action",
      width: "1%",
      headerClassName: "whitespace-nowrap",
      cellClassName: "whitespace-nowrap",
      render: (value) => <ActionBadge action={value} />,
    },
    {
      key: "description",
      label: "Summary",
      render: (value) => (
        <span className="block whitespace-normal break-words leading-5 text-slate-600">
          {formatActivitySummary(value)}
        </span>
      ),
    },
  ];

  return (
    <section
      aria-labelledby="dashboard-heading"
      className="page-shell"
    >
      <div className="mx-auto w-full max-w-[1100px] space-y-4">
        {/* HEADER / DESCRIPTION ROW */}
        <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1">
          <h1
            id="dashboard-heading"
            className="text-lg font-bold tracking-tight text-[#111A33] sm:text-xl lg:sr-only"
          >
            Dashboard
          </h1>

          <p className="page-toolbar__subtitle order-3 w-full lg:order-1 lg:w-auto lg:flex-1">
            {isAdmin
              ? "Monitor user accounts, system configuration, and recent operational activity."
              : "Coordinate active shipments, fleet routes, invoices, and operational reports."}
          </p>

          {isAdmin && (
            <Button
              size="small"
              variant="secondary"
              disabled={loading}
              onClick={() => {
                setLoading(true);
                setError("");
                setReloadKey((prev) => prev + 1);
              }}
              aria-label="Refresh dashboard"
              className="order-2 shrink-0 max-sm:min-w-[38px]! max-sm:px-2.5! lg:order-2"
            >
              <RefreshCw
                size={14}
                aria-hidden="true"
                className={loading ? "animate-spin" : ""}
              />
              <span className="hidden sm:inline">Refresh</span>
            </Button>
          )}
        </div>

        {error && (
          <div
            role="alert"
            className="rounded-lg border border-red-200 bg-red-50 px-3.5 py-2.5 text-xs font-medium text-red-700"
          >
            {error}
          </div>
        )}

        {/* ADMIN LIVE KPI CARDS */}
        {isAdmin && (
          <div className="grid grid-cols-2 gap-3 sm:flex sm:flex-wrap sm:items-stretch sm:gap-3">
            <SummaryCard
              title="Total Users"
              value={userSummary.total_users}
              icon={UsersIcon}
              loading={loading}
              tone="blue"
              className="w-full sm:w-[174px] sm:flex-none lg:w-[180px]"
            />

            <SummaryCard
              title="Drivers"
              value={userSummary.drivers}
              icon={Truck}
              loading={loading}
              tone="emerald"
              className="w-full sm:w-[174px] sm:flex-none lg:w-[180px]"
            />

            <SummaryCard
              title="Dispatchers"
              value={userSummary.dispatchers}
              icon={Headset}
              loading={loading}
              tone="indigo"
              className="w-full sm:w-[174px] sm:flex-none lg:w-[180px]"
            />

            <SummaryCard
              title="Audit Logs"
              value={auditSummary.total_activities}
              icon={ClipboardList}
              loading={loading}
              tone="amber"
              className="w-full sm:w-[174px] sm:flex-none lg:w-[180px]"
            />
          </div>
        )}

        {/* ADMIN RECENT AUDIT ACTIVITY / DISPATCHER WORKSPACE */}
        {isAdmin ? (
          <section
            aria-labelledby="recent-activity-heading"
            className="w-full overflow-hidden rounded-xl border border-slate-200 bg-white shadow-2xs"
          >
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 px-4 py-3">
              <div className="min-w-0">
                <h2
                  id="recent-activity-heading"
                  className="text-sm font-bold text-[#111A33]"
                >
                  Recent System Activity
                </h2>
                <p className="mt-0.5 text-xs text-slate-600">
                  Recent activities recorded in the system.
                </p>
              </div>

              <Button
                size="small"
                variant="secondary"
                onClick={() => navigate("/audit-log")}
                className="hidden! sm:inline-flex!"
              >
                View All Logs
              </Button>
            </div>

            {/* Mobile Stacked Cards (< 640px) */}
            <div className="sm:hidden" aria-busy={loading}>
              {loading ? (
                <div
                  className="data-table__state"
                  role="status"
                  aria-live="polite"
                >
                  <span className="data-table__spinner" aria-hidden="true" />
                  <span>Loading data...</span>
                </div>
              ) : recentLogs.length === 0 ? (
                <div className="data-table__state px-4 text-center">
                  <span className="data-table__empty-title">
                    No audit activities recorded yet.
                  </span>
                </div>
              ) : (
                <div className="divide-y divide-slate-200">
                  {recentLogs.map((log, index) => (
                    <article
                      key={log.id || index}
                      className="space-y-1.5 px-4 py-3"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <ActionBadge action={log.action} />
                        <span className="text-xs text-slate-600">
                          {formatDateTime(log.created_at)}
                        </span>
                      </div>
                      <p className="break-words text-[13px] font-semibold text-[#111A33]">
                        {log.actor_email || log.user_email || "System"}
                      </p>
                      <p className="break-words text-[13px] leading-5 text-slate-600">
                        {formatActivitySummary(log.description)}
                      </p>
                    </article>
                  ))}
                </div>
              )}

              <div className="border-t border-slate-200 px-4 py-3">
                <Button
                  size="small"
                  variant="secondary"
                  onClick={() => navigate("/audit-log")}
                  className="w-full"
                >
                  View All Logs
                </Button>
              </div>
            </div>

            {/* Tablet & Desktop Table (>= 640px) */}
            <div className="hidden sm:block">
              <DataTable
                columns={recentColumns}
                data={recentLogs}
                loading={loading}
                compact
                emptyMessage="No audit activities recorded yet."
                className="rounded-none! border-0! [&_.data-table]:min-w-0!"
              />
            </div>
          </section>
        ) : (
          <div className="space-y-4">
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
              {DISPATCHER_MODULES.map((module) => {
                const Icon = module.icon;

                return (
                  <button
                    key={module.path}
                    type="button"
                    onClick={() => navigate(module.path)}
                    className="group flex flex-col items-start gap-2 rounded-xl border border-slate-200 bg-white px-4 py-3 text-left shadow-2xs transition hover:border-[#3144D3]/40 hover:shadow-sm focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#3144D3]"
                  >
                    <div className="flex items-center gap-2.5">
                      <span
                        aria-hidden="true"
                        className={`inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg ${module.accentClass}`}
                      >
                        <Icon size={16} />
                      </span>

                      <h2 className="text-sm font-bold text-[#111A33]">
                        {module.title}
                      </h2>
                    </div>

                    <span className="inline-flex items-center gap-1 text-xs font-semibold text-[#3144D3] transition-transform group-hover:translate-x-0.5">
                      Open {module.title}
                      <ArrowRight size={13} aria-hidden="true" />
                    </span>
                  </button>
                );
              })}
            </div>

            <section className="rounded-xl border border-dashed border-slate-300 bg-white p-5 text-center sm:p-6">
              <h2 className="text-sm font-semibold text-[#111A33]">
                Dispatch Operations Queue
              </h2>
              <p className="mx-auto mt-1 max-w-lg text-xs leading-5 text-slate-600">
                Use the shortcuts above to review active orders, monitor live
                fleet routes, inspect invoices, and view operational reports.
              </p>
            </section>
          </div>
        )}
      </div>
    </section>
  );
}

export default Dashboard;
