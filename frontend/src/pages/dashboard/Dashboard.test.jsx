import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";

import Dashboard from "./Dashboard";
import { AuthContext } from "../../context/useAuth";
import * as usersApi from "../../api/users";
import * as auditApi from "../../api/auditLog";

function renderDashboard(role = "admin") {
  return render(
    <AuthContext.Provider
      value={{
        user: { id: "u-1", email: `${role}@swiftlogistics.com`, role },
        role,
        isAuthenticated: true,
        loading: false,
      }}
    >
      <MemoryRouter initialEntries={["/dashboard"]}>
        <Dashboard />
      </MemoryRouter>
    </AuthContext.Provider>,
  );
}

describe("Dashboard Content & Compact Card Layout", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(usersApi, "getUsers").mockResolvedValue({
      items: [],
      summary: { total_users: 56, admins: 1, dispatchers: 2, drivers: 53 },
    });
    vi.spyOn(auditApi, "getAuditLogs").mockResolvedValue({
      items: [
        {
          id: "log-1",
          created_at: "2026-12-22T12:41:00Z",
          actor_email: "admin@swiftlogistics.com",
          module: "orders",
          action: "status_change",
          description: "Order ORD-20261213-7349 status changed.",
        },
      ],
      summary: { total_activities: 26, user_actions: 26 },
    });
  });

  afterEach(() => {
    vi.clearAllMocks();
  });

  it("displays clean operational copy, removes technical/eyebrow labels, and renders backend KPIs", async () => {
    renderDashboard("admin");

    expect(
      await screen.findByText("Welcome to Swift Logistics"),
    ).toBeInTheDocument();

    // Backend KPI counts
    expect(screen.getByText("56")).toBeInTheDocument();
    expect(screen.getByText("53")).toBeInTheDocument();
    expect(screen.getByText("2")).toBeInTheDocument();
    expect(screen.getByText("26")).toBeInTheDocument();

    // Redundant / overly technical wording removed
    expect(screen.queryByText(/Admin Workspace/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/PostgreSQL/i)).not.toBeInTheDocument();
    expect(
      screen.getByText("Recent activities recorded in the system."),
    ).toBeInTheDocument();
    expect(
      screen.getByText("Manage staff, dispatcher, and driver accounts."),
    ).toBeInTheDocument();
  });
});
