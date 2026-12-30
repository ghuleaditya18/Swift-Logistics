import { createContext, useContext } from "react";

export const AuthContext = createContext(null);

export function getDefaultRouteForRole(role) {
  if (role === "driver") {
    return "/jobs";
  }
  return "/dashboard";
}

const ROLE_ROUTE_ALLOWLIST = {
  admin: [
    "/dashboard",
    "/orders",
    "/orders/new",
    "/live-map",
    "/invoices",
    "/reports",
    "/drivers",
    "/notifications",
    "/users",
    "/settings",
    "/audit-log",
    "/dialog-test",
  ],
  dispatcher: [
    "/dashboard",
    "/orders",
    "/orders/new",
    "/live-map",
    "/drivers",
    "/invoices",
    "/notifications",
    "/reports",
  ],
  driver: ["/jobs", "/job-history", "/location"],
};

export function canRoleAccessPath(role, pathname) {
  const allowed = ROLE_ROUTE_ALLOWLIST[role];
  if (!allowed) return false;
  if (role === "driver" && pathname.startsWith("/jobs/")) {
    return true;
  }
  return allowed.includes(pathname);
}

export function useAuth() {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error("useAuth must be used inside an AuthProvider.");
  }
  return context;
}
