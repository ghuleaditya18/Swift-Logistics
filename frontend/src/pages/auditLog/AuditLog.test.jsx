import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, within } from "@testing-library/react";

import AuditLog from "./AuditLog";
import * as auditApi from "../../api/auditLog";
import * as settingsApi from "../../api/settings";

const ORDER_UUID = "11111111-1111-4111-8111-111111111111";
const DRIVER_UUID = "22222222-2222-4222-8222-222222222222";
const AUDIT_UUID = "33333333-3333-4333-8333-333333333333";

describe("Audit Log - Human-Readable Activity Details", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(settingsApi, "getSettings").mockResolvedValue({
      currency_code: "INR",
    });
    vi.spyOn(auditApi, "getAuditLogs").mockResolvedValue({
      items: [
        {
          id: AUDIT_UUID,
          user_id: "u-admin",
          user_email: "aditya@swiftlogistics.com",
          actor_full_name: "Aditya Ghule",
          actor_email: "aditya@swiftlogistics.com",
          actor_role: "admin",
          module: "Orders",
          action: "STATUS_CHANGE",
          action_label: "Driver Assigned",
          entity_type: "order",
          entity_id: ORDER_UUID,
          related_record: "ORD-20261213-2827",
          description: "Order ORD-20261213-2827 status changed from pending to assigned.",
          human_description: "Order ORD-20261213-2827 moved from Pending to Assigned.",
          old_values: {
            status: "pending",
            driver_id: null,
            base_amount: "5.00",
            tracking_enabled: false,
          },
          new_values: {
            status: "assigned",
            driver_id: DRIVER_UUID,
            base_amount: "5.00", // unchanged -> should not show
            tracking_enabled: true,
          },
          resolved_references: {
            [DRIVER_UUID]: "Amit Patil",
          },
          ip_address: "127.0.0.1",
          request_id: "req-123",
          created_at: "2026-12-22T09:15:30Z",
        },
        {
          id: "44444444-4444-4444-8444-444444444444",
          user_id: null,
          user_email: null,
          actor_full_name: null,
          actor_email: "legacy@swiftlogistics.com",
          actor_role: "dispatcher",
          module: "Users",
          action: "DELETE",
          action_label: "Deleted",
          entity_type: "user",
          entity_id: "55555555-5555-4555-8555-555555555555",
          related_record: null,
          description: "Deleted user record.",
          human_description: "Deleted user record.",
          old_values: { full_name: null },
          new_values: { full_name: "Former Staff" },
          resolved_references: null,
          created_at: "2026-12-21T08:00:00Z",
        },
      ],
      total: 2,
      page: 1,
      page_size: 20,
      pages: 1,
      summary: {
        total_activities: 2,
        user_actions: 2,
        system_events: 0,
        security_events: 0,
      },
      users: [
        {
          id: "u-admin",
          full_name: "Aditya Ghule",
          email: "aditya@swiftlogistics.com",
        },
      ],
    });
  });

  it("renders Activity Details without raw JSON or UUIDs and resolves human values cleanly", async () => {
    render(<AuditLog />);

    expect(await screen.findAllByText("Aditya Ghule")).not.toHaveLength(0);

    fireEvent.click(
      screen.getAllByRole("button", { name: /View activity details/i })[0],
    );

    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText("Activity Details")).toBeInTheDocument();
    expect(within(dialog).getByText("Performed By")).toBeInTheDocument();
    expect(within(dialog).getByText("Aditya Ghule")).toBeInTheDocument();
    expect(
      within(dialog).getByText("aditya@swiftlogistics.com"),
    ).toBeInTheDocument();
    expect(within(dialog).getByText("ORD-20261213-2827")).toBeInTheDocument();

    // Raw JSON blocks & internal UUIDs must be absent
    expect(within(dialog).queryByText("Previous JSON")).not.toBeInTheDocument();
    expect(within(dialog).queryByText("Updated JSON")).not.toBeInTheDocument();
    expect(within(dialog).queryByText("Audit ID")).not.toBeInTheDocument();
    expect(within(dialog).queryByText("Entity ID")).not.toBeInTheDocument();
    expect(within(dialog).queryByText(AUDIT_UUID)).not.toBeInTheDocument();
    expect(within(dialog).queryByText(ORDER_UUID)).not.toBeInTheDocument();
    expect(within(dialog).queryByText(DRIVER_UUID)).not.toBeInTheDocument();

    // Resolved labels & only changed values
    expect(within(dialog).getAllByText("Assigned Driver").length).toBeGreaterThanOrEqual(1);
    expect(within(dialog).getAllByText("Amit Patil").length).toBeGreaterThanOrEqual(1);
    expect(within(dialog).getAllByText("Unassigned").length).toBeGreaterThanOrEqual(1);
    expect(within(dialog).getAllByText("Enabled").length).toBeGreaterThanOrEqual(1);
    expect(within(dialog).getAllByText("Disabled").length).toBeGreaterThanOrEqual(1);
    expect(within(dialog).queryByText("Base Amount")).not.toBeInTheDocument();

    fireEvent.click(within(dialog).getByRole("button", { name: /^Close$/i }));

    // Unavailable related record & null fallback
    fireEvent.click(
      screen.getAllByRole("button", { name: /View activity details/i })[1],
    );
    const secondDialog = await screen.findByRole("dialog");
    expect(
      within(secondDialog).getByText("Related record unavailable"),
    ).toBeInTheDocument();
    expect(
      within(secondDialog).getAllByText("Not set").length,
    ).toBeGreaterThanOrEqual(1);
  });
});
