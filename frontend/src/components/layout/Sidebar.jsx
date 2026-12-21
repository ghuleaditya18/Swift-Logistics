import { NavLink } from "react-router-dom";
import {
  LayoutDashboard,
  Package,
  MapPin,
  Truck,
  Receipt,
  Bell,
  BarChart3,
  Users,
  Settings,
  ClipboardList,
  Briefcase,
  History,
  Menu,
  X,
  LogOut,
  PlusCircle,
} from "lucide-react";

// --------------------------------------------------
// ROLE-BASED NAVIGATION
// --------------------------------------------------

const navigationByRole = {
  admin: [
    {
      title: "Overview",
      items: [
        { label: "Dashboard", path: "/dashboard", icon: LayoutDashboard },
      ],
    },
    {
      title: "Operations",
      items: [
        { label: "Orders", path: "/orders", icon: Package },
        { label: "New Order", path: "/orders/new", icon: PlusCircle },
        { label: "Live Map", path: "/live-map", icon: MapPin },
        { label: "Drivers", path: "/drivers", icon: Truck },
      ],
    },
    {
      title: "Management",
      items: [
        { label: "Invoices", path: "/invoices", icon: Receipt },
        { label: "Notifications", path: "/notifications", icon: Bell },
        { label: "Reports", path: "/reports", icon: BarChart3 },
      ],
    },
    {
      title: "Administration",
      items: [
        { label: "Users", path: "/users", icon: Users },
        { label: "Settings", path: "/settings", icon: Settings },
        { label: "Audit Log", path: "/audit-log", icon: ClipboardList },
      ],
    },
  ],

  dispatcher: [
    {
      title: "Overview",
      items: [
        { label: "Dashboard", path: "/dashboard", icon: LayoutDashboard },
      ],
    },
    {
      title: "Operations",
      items: [
        { label: "Orders", path: "/orders", icon: Package },
        { label: "New Order", path: "/orders/new", icon: PlusCircle },
        { label: "Live Map", path: "/live-map", icon: MapPin },
      ],
    },
    {
      title: "Management",
      items: [
        { label: "Invoices", path: "/invoices", icon: Receipt },
        { label: "Reports", path: "/reports", icon: BarChart3 },
      ],
    },
  ],

  driver: [
    {
      title: "My Work",
      items: [
        { label: "My Jobs", path: "/jobs", icon: Briefcase },
        { label: "Job History", path: "/job-history", icon: History },
        { label: "Location Sharing", path: "/location", icon: MapPin },
      ],
    },
  ],
};

// --------------------------------------------------
// SIDEBAR COMPONENT
// --------------------------------------------------

function Sidebar({
  role = "admin",
  collapsed,
  onToggleCollapse,
  mobileOpen,
  onClose,
  onLogout,
  loggingOut = false,
}) {
  const groups = navigationByRole[role] || [];
  // Always render the expanded drawer content when opened on mobile.
  const isCollapsedView = collapsed && !mobileOpen;

  return (
    <aside
      aria-label="Primary sidebar"
      className={`sidebar
        ${isCollapsedView ? "sidebar--collapsed" : ""}
        ${mobileOpen ? "sidebar--mobile-open" : ""}
      `}
    >
      {/* --------------------------------------------
          BRANDING
      --------------------------------------------- */}

      <div className="sidebar__top">
        <div className="sidebar__brand-area">
          <div className="sidebar__brand">
            {!isCollapsedView ? (
              // Expanded sidebar: Cropped SS4 logo mark + brand text
              <div className="flex items-center gap-2.5 min-w-0">
                <img
                  src="/swift-logistics-mark.png"
                  alt="Swift Logistics"
                  className="h-[22px] w-auto shrink-0 object-contain"
                />

                <div className="sidebar__brand-copy">
                  <span className="sidebar__brand-name">Swift Logistics</span>
                  <span className="sidebar__brand-subtitle">
                    ORDER MANAGEMENT
                  </span>
                </div>
              </div>
            ) : (
              // Collapsed sidebar: Compact logo mark
              <button
                type="button"
                className="sidebar__brand-button"
                onClick={onToggleCollapse}
                aria-label="Expand sidebar"
                title="Expand sidebar"
              >
                <img
                  src="/swift-logistics-mark.png"
                  alt="Swift Logistics"
                  className="sidebar__brand-mark h-auto w-8 object-contain"
                />

                <span className="sidebar__brand-hover-icon">
                  <Menu size={20} />
                </span>
              </button>
            )}
          </div>

          {/* Desktop collapse button / Mobile drawer close button */}
          {!isCollapsedView && (
            <>
              <button
                type="button"
                className="sidebar__toggle"
                onClick={onToggleCollapse}
                aria-label="Collapse sidebar"
                title="Collapse sidebar"
              >
                <Menu size={21} />
              </button>

              {mobileOpen && (
                <button
                  type="button"
                  className="sidebar__mobile-close"
                  onClick={onClose}
                  aria-label="Close navigation"
                >
                  <X size={20} />
                </button>
              )}
            </>
          )}
        </div>
      </div>

      {/* --------------------------------------------
          NAVIGATION
      --------------------------------------------- */}

      <nav className="sidebar__nav" aria-label="Main navigation">
        {groups.map((group) => (
          <div className="sidebar__group" key={group.title}>
            {!isCollapsedView && (
              <p className="sidebar__group-title">{group.title}</p>
            )}

            {group.items.map((item) => {
              const Icon = item.icon;

              return (
                <NavLink
                  key={item.path}
                  to={item.path}
                  end={item.path === "/dashboard" || item.path === "/orders"}
                  onClick={onClose}
                  title={isCollapsedView ? item.label : undefined}
                  aria-label={isCollapsedView ? item.label : undefined}
                  className={({ isActive }) =>
                    `sidebar__link ${isActive ? "active" : ""}`
                  }
                >
                  <span className="sidebar__link-icon">
                    <Icon size={20} strokeWidth={1.8} />
                  </span>

                  {!isCollapsedView && (
                    <span className="sidebar__link-label">{item.label}</span>
                  )}
                </NavLink>
              );
            })}
          </div>
        ))}
      </nav>

      {onLogout && (
        <div className="sidebar__footer-actions">
          <button
            type="button"
            onClick={() => {
              onClose?.();
              onLogout();
            }}
            disabled={loggingOut}
            title={isCollapsedView ? "Logout" : undefined}
            aria-label={isCollapsedView ? "Logout" : undefined}
            className="sidebar__logout"
          >
            <span className="sidebar__link-icon">
              <LogOut size={20} strokeWidth={1.8} />
            </span>

            {!isCollapsedView && (
              <span className="sidebar__link-label">
                {loggingOut ? "Logging out..." : "Logout"}
              </span>
            )}
          </button>
        </div>
      )}
    </aside>
  );
}

export default Sidebar;
