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
    description: "Monitor operational delivery metrics and SLA performance.",
    path: "/reports",
    icon: BarChart3,
    accentClass: "bg-purple-50 text-purple-700",
  },
];

const ADMIN_SHORTCUTS = [
  {
    title: "Users Management",
    description: "Create, update, and manage staff and driver accounts.",
    path: "/users",
    icon: UsersIcon,
    accentClass: "bg-blue-50 text-[#3144D3]",
  },
  {
    title: "System Settings",
    description: "Configure company profile, regional rules, pricing, and switches.",
    path: "/settings",
    icon: SettingsIcon,
    accentClass: "bg-amber-50 text-amber-700",
  },
  {
    title: "Audit Log",
    description: "Review tracked changes across Settings, Users, and Drivers.",
    path: "/audit-log",
    icon: ClipboardList,
    accentClass: "bg-purple-50 text-purple-700",
  },
];

function KpiCard({ title, value, icon: Icon, cardClass, iconClass, loading }) {
  return (
    <article
      className={`flex items-center justify-between gap-2.5 rounded-xl border px-3.5 py-3 shadow-2xs transition-shadow hover:shadow-xs sm:px-4 sm:py-3.5 ${cardClass}`}
    >
      <div className="min-w-0">
        <p className="truncate text-[11px] font-medium text-slate-600 sm:text-xs">
          {title}
        </p>
        <p className="mt-0.5 text-lg font-bold leading-tight tracking-tight text-[#111A33] sm:text-2xl">
          {loading ? "—" : (value ?? 0)}
        </p>
      </div>

      <div
        aria-hidden="true"
        className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-xl sm:h-10 sm:w-10 ${iconClass}`}
      >
        <Icon size={19} strokeWidth={2} />
      </div>
    </article>
  );
}

function Dashboard() {
  const navigate = useNavigate();
  const { user, role } = useAuth();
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

  const roleLabel = formatFieldLabel(role || "staff");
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
      className="w-full space-y-5 px-4 py-4 lg:px-7 lg:py-5"
    >
      {/* HEADER INTRO */}
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="min-w-0">
          <p className="text-xs font-semibold uppercase tracking-wider text-[#3144D3]">
            {roleLabel} Workspace
          </p>
          <h2
            id="dashboard-heading"
            className="mt-0.5 text-xl font-bold tracking-tight text-[#111A33] sm:text-2xl"
          >
            Welcome to Swift Logistics
          </h2>
          <p className="mt-1 text-xs text-slate-500 sm:text-sm">
            Signed in as{" "}
            <span className="font-medium text-[#111A33]">
              {user?.email || roleLabel}
            </span>
            . Manage operations, accounts, and system configuration.
          </p>
        </div>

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
            aria-label="Refresh dashboard summary"
            className="w-full shrink-0 sm:w-auto"
          >
            <RefreshCw size={14} className={loading ? "animate-spin" : ""} />
            Refresh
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
        <div className="grid grid-cols-2 gap-2.5 sm:gap-3 lg:grid-cols-4">
          <KpiCard
            title="Total Users"
            value={userSummary.total_users}
            icon={UsersIcon}
            loading={loading}
            cardClass="border-[#E2E8FF] bg-[#F5F7FF]"
            iconClass="bg-[#E5EBFF] text-[#3144D3]"
          />

          <KpiCard
            title="Drivers"
            value={userSummary.drivers}
            icon={Truck}
            loading={loading}
            cardClass="border-[#D8F5E1] bg-[#F0FDF4]"
            iconClass="bg-[#DCFCE7] text-[#16A34A]"
          />

          <KpiCard
            title="Dispatchers"
            value={userSummary.dispatchers}
            icon={Headset}
            loading={loading}
            cardClass="border-[#EAE4FF] bg-[#F6F4FF]"
            iconClass="bg-[#EDE9FE] text-[#7C3AED]"
          />

          <KpiCard
            title="Audit Logs"
            value={auditSummary.total_activities}
            icon={ClipboardList}
            loading={loading}
            cardClass="border-[#FDEFC7] bg-[#FFFBEB]"
            iconClass="bg-[#FEF3C7] text-[#D97706]"
          />
        </div>
      )}

      {/* WORKSPACE MODULES */}
      <div
        className={`grid grid-cols-1 gap-3.5 sm:grid-cols-2 ${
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
              className="group flex flex-col justify-between rounded-xl border border-slate-200 bg-white p-4 text-left shadow-2xs transition hover:border-[#3144D3]/40 hover:shadow-sm focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#3144D3] sm:p-5"
            >
              <div>
                <div
                  aria-hidden="true"
                  className={`mb-3.5 inline-flex rounded-lg p-2.5 ${module.accentClass}`}
                >
                  <Icon size={20} />
                </div>

                <h3 className="text-sm font-bold text-[#111A33] sm:text-base">
                  {module.title}
                </h3>

                <p className="mt-1 text-xs leading-5 text-slate-500 sm:text-sm">
                  {module.description}
                </p>
              </div>

              <span className="mt-4 inline-flex items-center gap-1 text-xs font-semibold text-[#3144D3] transition-transform group-hover:translate-x-0.5">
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
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 px-4 py-3">
            <div>
              <h3
                id="recent-activity-heading"
                className="text-sm font-bold text-[#111A33]"
              >
                Recent System Activity
              </h3>
              <p className="text-xs text-slate-500">
                Latest persisted actions from the PostgreSQL audit log.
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
        <section className="rounded-xl border border-dashed border-slate-300 bg-white p-6 text-center sm:p-8">
          <h3 className="text-base font-semibold text-[#111A33]">
            Dispatch Operations Queue
          </h3>
          <p className="mx-auto mt-1.5 max-w-lg text-xs leading-5 text-slate-500 sm:text-sm">
            Live order metrics and dispatch assignments will populate here as
            the Orders and Tracking APIs are connected.
          </p>
        </section>
      )}
    </section>
  );
}

export default Dashboard;
