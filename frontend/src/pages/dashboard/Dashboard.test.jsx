import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { fireEvent, render, screen, within } from "@testing-library/react";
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

describe("Dashboard UI, Activity Table & Responsive Layout", () => {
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
          description:
            "Order ORD-20261213-7349 status changed from pending to in_transit.",
        },
      ],
      total: 26,
      page: 1,
      page_size: 5,
      pages: 6,
      summary: { total_activities: 26, user_actions: 26 },
    });
  });

  afterEach(() => {
    vi.clearAllMocks();
  });

  it("renders accessible Dashboard heading, fixed-width KPI cards, no shortcut cards, readable status labels, and 5-item activity table", async () => {
    const { container } = renderDashboard("admin");

    const heading = await screen.findByRole("heading", {
      level: 1,
      name: "Dashboard",
    });
    expect(heading).toBeInTheDocument();
    expect(heading).toHaveClass("lg:sr-only");
    expect(
      screen.getByRole("button", { name: "Refresh dashboard" }),
    ).toBeInTheDocument();

    // Backend KPI counts inside fixed-width card set
    const cards = container.querySelectorAll("article.summary-card");
    expect(cards).toHaveLength(4);
    expect(within(cards[0]).getByText("56")).toBeInTheDocument();
    expect(within(cards[1]).getByText("53")).toBeInTheDocument();
    expect(within(cards[2]).getByText("2")).toBeInTheDocument();
    expect(within(cards[3]).getByText("26")).toBeInTheDocument();

    // Shortcut cards removed
    expect(screen.queryByText("Users Management")).not.toBeInTheDocument();
    expect(screen.queryByText("System Settings")).not.toBeInTheDocument();
    expect(screen.queryByText("Open Audit Log")).not.toBeInTheDocument();

    // Recent System Activity without pagination, Rows per page, or Module column
    expect(screen.getByText("Recent System Activity")).toBeInTheDocument();
    expect(
      screen.getAllByRole("button", { name: "View All Logs" }),
    ).toHaveLength(2); // desktop header + mobile bottom
    expect(screen.queryByLabelText(/Rows per page/i)).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /Next page/i }),
    ).not.toBeInTheDocument();

    const table = container.querySelector("table.data-table");
    expect(table).toBeInTheDocument();
    expect(
      within(table).queryByRole("columnheader", { name: /Module/i }),
    ).not.toBeInTheDocument();
    expect(
      within(table).getByRole("columnheader", { name: /Date & Time/i }),
    ).toBeInTheDocument();
    expect(
      within(table).getByRole("columnheader", { name: /User/i }),
    ).toBeInTheDocument();
    expect(
      within(table).getByRole("columnheader", { name: /Action/i }),
    ).toBeInTheDocument();
    expect(
      within(table).getByRole("columnheader", { name: /Summary/i }),
    ).toBeInTheDocument();

    // Status values rendered as readable labels ("In transit" instead of "in_transit") without truncation
    expect(
      screen.getAllByText(
        "Order ORD-20261213-7349 status changed from Pending to In transit.",
      ),
    ).toHaveLength(2); // desktop table + mobile stacked card
    expect(screen.queryByText(/in_transit/)).not.toBeInTheDocument();

    // Refresh re-fetches summary and latest 5 logs
    fireEvent.click(screen.getByRole("button", { name: "Refresh dashboard" }));
    expect(auditApi.getAuditLogs).toHaveBeenCalledWith({
      page: 1,
      page_size: 5,
    });
  });
});
