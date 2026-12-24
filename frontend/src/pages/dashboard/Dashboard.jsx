import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  Users as UsersIcon,
  Truck,
  Headset,
  ClipboardList,
  Settings as SettingsIcon,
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
    description: "Review and coordinate active customer shipments.",
    path: "/orders",
    icon: Package,
    accentClass: "bg-blue-50 text-[#3144D3]",
  },
  {
    title: "Live Map",
    description: "Track active fleet routes and delivery progress.",
    path: "/live-map",
    icon: MapPin,
    accentClass: "bg-emerald-50 text-emerald-700",
  },
  {
    title: "Invoices",
    description: "Inspect billing records and payment statuses.",
    path: "/invoices",
    icon: Receipt,
    accentClass: "bg-amber-50 text-amber-700",
  },
  {
    title: "Reports",
    description: "Monitor delivery performance and operational trends.",
    path: "/reports",
    icon: BarChart3,
    accentClass: "bg-purple-50 text-purple-700",
  },
];

const ADMIN_SHORTCUTS = [
  {
    title: "Users Management",
    description: "Manage staff, dispatcher, and driver accounts.",
    path: "/users",
    icon: UsersIcon,
    accentClass: "bg-blue-50 text-[#3144D3]",
  },
  {
    title: "System Settings",
    description: "Configure company profile, regional rules, and pricing.",
    path: "/settings",
    icon: SettingsIcon,
    accentClass: "bg-amber-50 text-amber-700",
  },
  {
    title: "Audit Log",
    description: "Review tracked changes across settings, users, and drivers.",
    path: "/audit-log",
    icon: ClipboardList,
    accentClass: "bg-purple-50 text-purple-700",
  },
];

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

        setRecentLogs(auditData?.items || []);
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

  const shortcuts = isAdmin ? ADMIN_SHORTCUTS : DISPATCHER_MODULES;

  const recentColumns = [
    {
      key: "created_at",
      label: "Date & Time",
      width: "22%",
      render: (value) => (
        <span className="whitespace-nowrap text-slate-600">
          {formatDateTime(value)}
        </span>
      ),
    },
    {
      key: "actor_email",
      label: "User",
      width: "26%",
      render: (value, row) => (
        <span className="block max-w-[200px] truncate font-medium text-[#111A33]">
          {value || row.user_email || "System"}
        </span>
      ),
    },
    {
      key: "module",
      label: "Module",
      width: "16%",
      render: (value, row) => (
        <span className="inline-flex rounded-full border border-slate-200 bg-slate-50 px-2.5 py-0.5 text-xs font-semibold text-[#111A33]">
          {formatFieldLabel(value || row.entity_type || "system")}
        </span>
      ),
    },
    {
      key: "action",
      label: "Action",
      width: "14%",
      render: (value) => (
        <span className="inline-flex rounded-full border border-blue-200/70 bg-blue-50 px-2.5 py-0.5 text-xs font-semibold text-[#3144D3]">
          {formatFieldLabel((value || "").toLowerCase())}
        </span>
      ),
    },
    {
      key: "description",
      label: "Summary",
      width: "22%",
      render: (value) => (
        <span className="block max-w-[240px] truncate text-slate-600">
          {value || "Activity recorded"}
        </span>
      ),
    },
  ];

  return (
    <section
      aria-labelledby="dashboard-heading"
      className="page-shell"
    >
      {/* HEADER INTRO */}
      <div className="page-toolbar">
        <div className="page-toolbar__copy">
          <h2
            id="dashboard-heading"
            className="text-lg font-bold tracking-tight text-[#111A33] sm:text-xl"
          >
            Welcome to Swift Logistics
          </h2>
          <p className="page-toolbar__subtitle mt-0.5">
            {isAdmin
              ? "Monitor user accounts, system configuration, and recent operational activity."
              : "Coordinate active shipments, fleet routes, invoices, and operational reports."}
          </p>
        </div>

        {isAdmin && (
          <div className="page-toolbar__actions">
            <Button
              size="small"
              variant="secondary"
              disabled={loading}
              onClick={() => {
                setLoading(true);
                setError("");
                setReloadKey((prev) => prev + 1);
              }}
              aria-label="Refresh dashboard summary"
            >
              <RefreshCw size={14} className={loading ? "animate-spin" : ""} />
              <span>Refresh</span>
            </Button>
          </div>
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
        <div className="summary-grid">
          <SummaryCard
            title="Total Users"
            value={userSummary.total_users}
            icon={UsersIcon}
            loading={loading}
            tone="blue"
          />

          <SummaryCard
            title="Drivers"
            value={userSummary.drivers}
            icon={Truck}
            loading={loading}
            tone="emerald"
          />

          <SummaryCard
            title="Dispatchers"
            value={userSummary.dispatchers}
            icon={Headset}
            loading={loading}
            tone="indigo"
          />

          <SummaryCard
            title="Audit Logs"
            value={auditSummary.total_activities}
            icon={ClipboardList}
            loading={loading}
            tone="amber"
          />
        </div>
      )}

      {/* WORKSPACE MODULES */}
      <div
        className={`grid grid-cols-1 gap-3 sm:grid-cols-2 ${
          isAdmin ? "lg:grid-cols-3" : "lg:grid-cols-4"
        }`}
      >
        {shortcuts.map((module) => {
          const Icon = module.icon;

          return (
            <button
              key={module.path}
              type="button"
              onClick={() => navigate(module.path)}
              className="group flex flex-col justify-between gap-2.5 rounded-xl border border-slate-200 bg-white p-4 text-left shadow-2xs transition hover:border-[#3144D3]/40 hover:shadow-sm focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#3144D3]"
            >
              <div className="space-y-2">
                <div className="flex items-center gap-2.5">
                  <span
                    aria-hidden="true"
                    className={`inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg ${module.accentClass}`}
                  >
                    <Icon size={17} />
                  </span>

                  <h3 className="text-sm font-bold text-[#111A33]">
                    {module.title}
                  </h3>
                </div>

                <p className="text-xs leading-5 text-slate-500">
                  {module.description}
                </p>
              </div>

              <span className="inline-flex items-center gap-1 text-xs font-semibold text-[#3144D3] transition-transform group-hover:translate-x-0.5">
                Open {module.title}
                <ArrowRight size={14} aria-hidden="true" />
              </span>
            </button>
          );
        })}
      </div>

      {/* ADMIN RECENT AUDIT ACTIVITY */}
      {isAdmin ? (
        <section
          aria-labelledby="recent-activity-heading"
          className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-2xs"
        >
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 px-4 py-2.5">
            <div>
              <h3
                id="recent-activity-heading"
                className="text-sm font-bold text-[#111A33]"
              >
                Recent System Activity
              </h3>
              <p className="text-xs text-slate-500">
                Recent activities recorded in the system.
              </p>
            </div>

            <Button
              size="small"
              variant="secondary"
              onClick={() => navigate("/audit-log")}
            >
              View All Logs
            </Button>
          </div>

          <DataTable
            columns={recentColumns}
            data={recentLogs}
            loading={loading}
            compact
            emptyMessage="No audit activities recorded yet."
            className="rounded-none! border-0!"
          />
        </section>
      ) : (
        <section className="rounded-xl border border-dashed border-slate-300 bg-white p-5 text-center sm:p-6">
          <h3 className="text-sm font-semibold text-[#111A33]">
            Dispatch Operations Queue
          </h3>
          <p className="mx-auto mt-1 max-w-lg text-xs leading-5 text-slate-500">
            Use the shortcuts above to review active orders, monitor live fleet
            routes, inspect invoices, and view operational reports.
          </p>
        </section>
      )}
    </section>
  );
}

export default Dashboard;
