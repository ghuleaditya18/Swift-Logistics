import { useEffect, useState } from "react";
import { Outlet, useLocation, useNavigate } from "react-router-dom";

import Sidebar from "./Sidebar";
import Header from "./Header";
import { useAuth } from "../../context/useAuth";

import "./layout.css";

const pageTitles = {
  "/dashboard": "Dashboard",
  "/orders": "",
  "/orders/new": "New Order",
  "/live-map": "Live Map",
  "/drivers": "Drivers",
  "/invoices": "Invoices",
  "/notifications": "Notifications",
  "/reports": "Reports",
  "/users": "Users",
  "/settings": "Settings",
  "/audit-log": "Audit Log",
  "/jobs": "My Jobs",
  "/job-history": "Job History",
  "/location": "Location Sharing",
};

const DEFAULT_SIDEBAR_WIDTH = 260;
const MIN_SIDEBAR_WIDTH = 220;
const MAX_SIDEBAR_WIDTH = 360;
const SIDEBAR_WIDTH_KEY = "swift-sidebar-width";

function parseSavedSidebarWidth() {
  try {
    const raw = localStorage.getItem(SIDEBAR_WIDTH_KEY);
    if (raw === null || raw.trim() === "") return DEFAULT_SIDEBAR_WIDTH;
    const parsed = Number(raw);
    if (!Number.isFinite(parsed)) return DEFAULT_SIDEBAR_WIDTH;
    return Math.min(
      MAX_SIDEBAR_WIDTH,
      Math.max(MIN_SIDEBAR_WIDTH, Math.round(parsed)),
    );
  } catch {
    return DEFAULT_SIDEBAR_WIDTH;
  }
}

function AppLayout() {
  const location = useLocation();
  const navigate = useNavigate();
  const { user, logout } = useAuth();

  // Restore the user's previous sidebar preference.
  const [collapsed, setCollapsed] = useState(() => {
    return localStorage.getItem("swift-sidebar-collapsed") === "true";
  });

  const [sidebarWidth, setSidebarWidth] = useState(parseSavedSidebarWidth);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [loggingOut, setLoggingOut] = useState(false);

  // Save sidebar preferences.
  useEffect(() => {
    localStorage.setItem(
      "swift-sidebar-collapsed",
      String(collapsed),
    );
  }, [collapsed]);

  useEffect(() => {
    localStorage.setItem(SIDEBAR_WIDTH_KEY, String(sidebarWidth));
  }, [sidebarWidth]);

  // Close mobile drawer automatically when resizing to desktop viewport.
  useEffect(() => {
    const mediaQuery = window.matchMedia("(min-width: 1024px)");
    const handleViewportChange = (event) => {
      if (event.matches) {
        setMobileOpen(false);
      }
    };

    mediaQuery.addEventListener("change", handleViewportChange);
    return () => mediaQuery.removeEventListener("change", handleViewportChange);
  }, []);

  // Prevent background scrolling and allow Escape to close the mobile drawer.
  useEffect(() => {
    if (!mobileOpen) return;

    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";

    const handleKeyDown = (event) => {
      if (event.key === "Escape") {
        setMobileOpen(false);
      }
    };

    document.addEventListener("keydown", handleKeyDown);

    return () => {
      document.removeEventListener("keydown", handleKeyDown);
      document.body.style.overflow = previousOverflow;
    };
  }, [mobileOpen]);

  const isOrderDetailRoute =
    location.pathname.startsWith("/orders/") &&
    location.pathname !== "/orders/new";

  const pageTitle = isOrderDetailRoute
    ? "Order Details"
    : pageTitles[location.pathname] ?? "Swift Logistics";

  const pageBreadcrumb = isOrderDetailRoute
    ? user?.role === "driver"
      ? "My Jobs / Order Details"
      : "Orders / Order Details"
    : pageTitles[location.pathname] ?? "Swift Logistics";

  const toggleSidebar = () => {
    setCollapsed((previous) => !previous);
  };

  const handleLogout = async () => {
    if (loggingOut) return;
    setLoggingOut(true);
    try {
      await logout();
      navigate("/login", { replace: true });
    } finally {
      setLoggingOut(false);
    }
  };

  return (
    <div
      className="app-layout"
      style={{ "--sidebar-width": `${sidebarWidth}px` }}
    >
      {/* Mobile backdrop */}
      {mobileOpen && (
        <button
          type="button"
          className="sidebar-backdrop"
          onClick={() => setMobileOpen(false)}
          aria-label="Close navigation"
        />
      )}

      <Sidebar
        role={user?.role || ""}
        collapsed={collapsed}
        onToggleCollapse={toggleSidebar}
        mobileOpen={mobileOpen}
        onClose={() => setMobileOpen(false)}
        onLogout={handleLogout}
        loggingOut={loggingOut}
        width={sidebarWidth}
        minWidth={MIN_SIDEBAR_WIDTH}
        maxWidth={MAX_SIDEBAR_WIDTH}
        onWidthChange={setSidebarWidth}
      />

      <div className="app-main">
        <Header
          title={pageTitle}
          breadcrumb={pageBreadcrumb}
          userFullName={user?.full_name || ""}
          userEmail={user?.email || ""}
          role={user?.role || ""}
          onMenuClick={() => setMobileOpen(true)}
          onLogout={handleLogout}
          loggingOut={loggingOut}
        />

        <main className="app-main__content">
          <Outlet />
        </main>
      </div>
    </div>
  );
}

export default AppLayout;
