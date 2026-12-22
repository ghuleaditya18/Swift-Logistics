import { useEffect, useState } from "react";
import { Outlet, useLocation, useNavigate } from "react-router-dom";

import Sidebar from "./Sidebar";
import Header from "./Header";
import { useAuth } from "../../context/useAuth";

import "./layout.css";

const pageTitles = {
  "/dashboard": "Dashboard",
  "/orders": "Orders",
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

function AppLayout() {
  const location = useLocation();
  const navigate = useNavigate();
  const { user, logout } = useAuth();

  // Restore the user's previous sidebar preference.
  const [collapsed, setCollapsed] = useState(() => {
    return localStorage.getItem("swift-sidebar-collapsed") === "true";
  });

  const [mobileOpen, setMobileOpen] = useState(false);
  const [loggingOut, setLoggingOut] = useState(false);

  // Save sidebar preference.
  useEffect(() => {
    localStorage.setItem(
      "swift-sidebar-collapsed",
      String(collapsed),
    );
  }, [collapsed]);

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

  const pageTitle =
    location.pathname === "/users"
      ? "Users Management"
      : pageTitles[location.pathname] || "Swift Logistics";

  const pageBreadcrumb =
    pageTitles[location.pathname] || "Swift Logistics";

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
    <div className="app-layout">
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
