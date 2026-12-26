import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import {
  render,
  screen,
  fireEvent,
  waitFor,
  within,
} from "@testing-library/react";

import Notifications from "./Notifications";
import { AuthContext } from "../../context/useAuth";
import * as notificationsApi from "../../api/notifications";

const SAMPLE_NOTIFICATIONS = [
  {
    id: "notif-failed-1",
    order_id: "ord-1",
    order_number: "ORD-20261226-0001",
    customer_name: "Priya Sharma",
    channel: "email",
    recipient: "priya@example.com",
    subject: "Order ORD-20261226-0001 Delivered",
    body: "Hello Priya Sharma, your order ORD-20261226-0001 has been delivered.",
    event_key: "order:ord-1:event:ev-1:email",
    status: "failed",
    attempts: 4,
    error: "Simulated permanent notification delivery failure.",
    sent_at: null,
    next_retry_at: null,
    created_at: "2026-12-26T10:00:00Z",
    updated_at: "2026-12-26T10:05:00Z",
  },
  {
    id: "notif-sent-2",
    order_id: "ord-2",
    order_number: "ORD-20261226-0002",
    customer_name: "Vikram Kulkarni",
    channel: "sms",
    recipient: "+919876543210",
    subject: "Order ORD-20261226-0002 Assigned",
    body: "Hello Vikram, your order has been assigned to a driver.",
    event_key: "order:ord-2:event:ev-2:sms",
    status: "sent",
    attempts: 1,
    error: null,
    sent_at: "2026-12-26T11:00:00Z",
    next_retry_at: null,
    created_at: "2026-12-26T10:59:00Z",
    updated_at: "2026-12-26T11:00:00Z",
  },
];

function renderNotifications(role = "admin") {
  return render(
    <AuthContext.Provider value={{ role }}>
      <Notifications />
    </AuthContext.Provider>,
  );
}

describe("Notifications management page", () => {
  beforeEach(() => {
    vi.spyOn(notificationsApi, "getNotifications").mockResolvedValue({
      items: SAMPLE_NOTIFICATIONS,
      total: 2,
      page: 1,
      page_size: 20,
      pages: 1,
      summary: {
        total_notifications: 2,
        pending_count: 0,
        sent_count: 1,
        failed_count: 1,
      },
    });
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("loads and renders summary metrics and notification records", async () => {
    renderNotifications("dispatcher");

    expect(
      (await screen.findAllByText("ORD-20261226-0001")).length,
    ).toBeGreaterThan(0);
    expect(screen.getAllByText("priya@example.com").length).toBeGreaterThan(0);
    expect(screen.getAllByText("+919876543210").length).toBeGreaterThan(0);

    // Resend button appears only for failed notifications, not sent ones
    expect(
      screen.getAllByRole("button", {
        name: "Resend notification to priya@example.com",
      }).length,
    ).toBeGreaterThan(0);
    expect(
      screen.queryByRole("button", {
        name: "Resend notification to +919876543210",
      }),
    ).not.toBeInTheDocument();
  });

  it("filters by delivery status, channel, and search query", async () => {
    renderNotifications("admin");

    await screen.findAllByText("ORD-20261226-0001");

    fireEvent.change(
      screen.getByLabelText("Filter by delivery status"),
      { target: { value: "failed" } },
    );

    await waitFor(() => {
      expect(notificationsApi.getNotifications).toHaveBeenCalledWith(
        expect.objectContaining({ status: "failed" }),
      );
    });

    fireEvent.change(screen.getByLabelText("Filter by channel"), {
      target: { value: "sms" },
    });

    await waitFor(() => {
      expect(notificationsApi.getNotifications).toHaveBeenCalledWith(
        expect.objectContaining({ status: "failed", channel: "sms" }),
      );
    });

    fireEvent.change(screen.getByLabelText("Search notifications"), {
      target: { value: "ORD-20261226-0001" },
    });

    await waitFor(() => {
      expect(notificationsApi.getNotifications).toHaveBeenCalledWith(
        expect.objectContaining({ search: "ORD-20261226-0001" }),
      );
    });
  });

  it("shows details dialog with message body, attempts, and error message", async () => {
    renderNotifications("admin");

    const viewButtons = await screen.findAllByRole("button", {
      name: "View notification for priya@example.com",
    });
    fireEvent.click(viewButtons[0]);

    const dialog = await screen.findByRole("dialog");
    expect(
      within(dialog).getByText("Notification Details"),
    ).toBeInTheDocument();
    expect(
      within(dialog).getByText(
        "Hello Priya Sharma, your order ORD-20261226-0001 has been delivered.",
      ),
    ).toBeInTheDocument();
    expect(
      within(dialog).getByText(
        "Simulated permanent notification delivery failure.",
      ),
    ).toBeInTheDocument();
    expect(within(dialog).getByText("4")).toBeInTheDocument();
  });

  it("resends a failed notification after confirmation and refreshes list", async () => {
    const updatedItem = {
      ...SAMPLE_NOTIFICATIONS[0],
      status: "pending",
      attempts: 0,
      error: null,
    };
    const resendSpy = vi
      .spyOn(notificationsApi, "resendNotification")
      .mockResolvedValue(updatedItem);

    renderNotifications("dispatcher");

    const resendBtns = await screen.findAllByRole("button", {
      name: "Resend notification to priya@example.com",
    });
    fireEvent.click(resendBtns[0]);

    const dialog = await screen.findByRole("dialog");
    fireEvent.change(within(dialog).getByLabelText(/Optional Reason/i), {
      target: { value: "Customer confirmed email inbox cleared" },
    });
    fireEvent.click(within(dialog).getByRole("button", { name: /Confirm Resend/i }));

    await waitFor(() => {
      expect(resendSpy).toHaveBeenCalledWith("notif-failed-1", {
        reason: "Customer confirmed email inbox cleared",
      });
    });

    expect(
      await screen.findByText(
        "Notification to priya@example.com re-queued for delivery.",
      ),
    ).toBeInTheDocument();
  });

  it("handles HTTP 409 resend conflict and prevents duplicate resend submission", async () => {
    let resolvePending;
    const resendSpy = vi
      .spyOn(notificationsApi, "resendNotification")
      .mockImplementationOnce(
        () =>
          new Promise((_, reject) => {
            resolvePending = reject;
          }),
      );

    renderNotifications("admin");

    const resendBtns = await screen.findAllByRole("button", {
      name: "Resend notification to priya@example.com",
    });
    fireEvent.click(resendBtns[0]);

    const dialog = await screen.findByRole("dialog");
    const confirmBtn = within(dialog).getByRole("button", {
      name: /Confirm Resend/i,
    });
    fireEvent.click(confirmBtn);

    expect(
      within(dialog).getByRole("button", { name: /Queuing\.\.\./i }),
    ).toBeDisabled();
    fireEvent.click(
      within(dialog).getByRole("button", { name: /Queuing\.\.\./i }),
    );
    expect(resendSpy).toHaveBeenCalledTimes(1);

    resolvePending({
      response: {
        status: 409,
        data: {
          error: {
            message:
              "Cannot resend notification with status 'pending'. Only failed notifications can be resent.",
          },
        },
      },
    });

    expect(
      await within(dialog).findByText(/Only failed notifications can be resent/i),
    ).toBeInTheDocument();
  });

  it("displays an error banner when loading notifications fails", async () => {
    vi.spyOn(notificationsApi, "getNotifications").mockRejectedValueOnce({
      response: {
        status: 500,
        data: { error: { message: "Notifications service unavailable" } },
      },
    });

    renderNotifications("admin");

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Notifications service unavailable",
    );
  });
});
