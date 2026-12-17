import { useEffect, useState } from "react";
import { Outlet, useLocation } from "react-router-dom";

import Sidebar from "./Sidebar";
import Header from "./Header";

import "./layout.css";

const pageTitles = {
  "/dashboard": "Dashboard",
  "/orders": "Orders",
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

function AppLayout({
  role = "admin",
  userName = "Admin Preview",
}) {
  const location = useLocation();

  // Restore the user's previous sidebar preference.
  const [collapsed, setCollapsed] = useState(() => {
    return localStorage.getItem("swift-sidebar-collapsed") === "true";
  });

  const [mobileOpen, setMobileOpen] = useState(false);

  // Save sidebar preference.
  useEffect(() => {
    localStorage.setItem(
      "swift-sidebar-collapsed",
      String(collapsed)
    );
  }, [collapsed]);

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
        role={role}
        collapsed={collapsed}
        onToggleCollapse={toggleSidebar}
        mobileOpen={mobileOpen}
        onClose={() => setMobileOpen(false)}
      />

      <div className="app-main">

        <Header
          title={pageTitle}
          breadcrumb={pageBreadcrumb}
          userName={userName}
          role={role}
          onMenuClick={() => setMobileOpen(true)}
        />

        <main className="app-main__content">
          <Outlet />
        </main>

      </div>

    </div>
  );
}

export default AppLayout;