import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import {
  act,
  render,
  screen,
  fireEvent,
  waitFor,
  within,
} from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";

import Orders from "./Orders";
import OrdersToast from "../../components/orders/OrdersToast";
import { AuthContext } from "../../context/useAuth";
import * as ordersApi from "../../api/orders";

const mockNavigate = vi.fn();

vi.mock("react-router-dom", async () => {
  const actual = await vi.importActual("react-router-dom");
  return {
    ...actual,
    useNavigate: () => mockNavigate,
  };
});

const SAMPLE_ORDERS = [
  {
    id: "ord-pending",
    number: "ORD-20261222-0001",
    tracking_code: "trk-1",
    customer_name: "Asha Rao",
    customer_phone: "+919876500001",
    pickup_address: "FC Road, Pune",
    pickup_lat: "18.5204000",
    pickup_lng: "73.8567000",
    drop_address: "Hinjewadi, Pune",
    drop_lat: "18.5913000",
    drop_lng: "73.7389000",
    category: "parcel",
    description: "Contract folder",
    weight_kg: "3.50",
    distance_km: "12.40",
    total: "25.00",
    status: "pending",
    driver_id: null,
    driver_email: null,
    driver_vehicle_no: null,
    retry_count: 0,
    version: 1,
    created_at: "2026-12-22T08:00:00Z",
    updated_at: "2026-12-22T08:00:00Z",
  },
  {
    id: "ord-assigned",
    number: "ORD-20261222-0002",
    tracking_code: "trk-2",
    customer_name: "Vikram Patel",
    customer_phone: "+919876500002",
    pickup_address: "Kothrud, Pune",
    drop_address: "Baner, Pune",
    category: "fragile",
    weight_kg: "2.00",
    total: "18.00",
    status: "assigned",
    driver_id: "drv-1",
    driver_full_name: "Amit Patil",
    driver_email: "driver001@swiftlogistics.com",
    driver_vehicle_type: "car",
    driver_vehicle_no: "MH20AB0001",
    retry_count: 0,
    version: 1,
    created_at: "2026-12-22T08:05:00Z",
    updated_at: "2026-12-22T08:05:00Z",
  },
  {
    id: "ord-transit",
    number: "ORD-20261222-0003",
    tracking_code: "trk-3",
    customer_name: "Neha Kulkarni",
    customer_phone: "+919876500003",
    pickup_address: "Aundh, Pune",
    drop_address: "Wakad, Pune",
    category: "food",
    weight_kg: "1.50",
    total: "15.00",
    status: "in_transit",
    driver_id: "drv-1",
    driver_full_name: "Amit Patil",
    driver_email: "driver001@swiftlogistics.com",
    driver_vehicle_type: "car",
    driver_vehicle_no: "MH20AB0001",
    retry_count: 0,
    version: 2,
    created_at: "2026-12-22T08:10:00Z",
    updated_at: "2026-12-22T08:10:00Z",
  },
  {
    id: "ord-failed",
    number: "ORD-20261222-0004",
    tracking_code: "trk-4",
    customer_name: "Rohan Desai",
    customer_phone: "+919876500004",
    pickup_address: "Viman Nagar, Pune",
    drop_address: "Kharadi, Pune",
    category: "bulk",
    weight_kg: "12.00",
    total: "40.00",
    status: "failed",
    driver_id: "drv-2",
    driver_full_name: null,
    driver_email: "driver002@swiftlogistics.com",
    driver_vehicle_type: "van",
    driver_vehicle_no: "MH20AB0002",
    retry_count: 1,
    version: 3,
    created_at: "2026-12-22T08:15:00Z",
    updated_at: "2026-12-22T08:15:00Z",
  },
  {
    id: "ord-delivered",
    number: "ORD-20261222-0005",
    tracking_code: "trk-5",
    customer_name: "Meera Nair",
    customer_phone: "+919876500005",
    pickup_address: "Camp, Pune",
    drop_address: "Hadapsar, Pune",
    category: "document",
    weight_kg: "0.50",
    total: "12.00",
    status: "delivered",
    driver_id: "drv-2",
    driver_full_name: null,
    driver_email: "driver002@swiftlogistics.com",
    driver_vehicle_type: "van",
    driver_vehicle_no: "MH20AB0002",
    retry_count: 0,
    version: 4,
    created_at: "2026-12-22T08:20:00Z",
    updated_at: "2026-12-22T08:20:00Z",
  },
  {
    id: "ord-cancelled",
    number: "ORD-20261222-0006",
    tracking_code: "trk-6",
    customer_name: "Kiran Joshi",
    customer_phone: "+919876500006",
    pickup_address: "Deccan, Pune",
    drop_address: "Swargate, Pune",
    category: "parcel",
    weight_kg: "2.50",
    total: "16.00",
    status: "cancelled",
    driver_id: null,
    driver_email: null,
    driver_vehicle_no: null,
    retry_count: 0,
    version: 2,
    archived_at: null,
    created_at: "2026-12-22T08:25:00Z",
    updated_at: "2026-12-22T08:25:00Z",
  },
];

function renderOrders(role = "admin") {
  return render(
    <AuthContext.Provider
      value={{
        user: { id: "u-1", email: `${role}@swiftlogistics.com`, role },
        role,
        isAuthenticated: true,
        loading: false,
      }}
    >
      <MemoryRouter>
        <Orders />
      </MemoryRouter>
    </AuthContext.Provider>,
  );
}

describe("Orders Listing (OR-3) & Status Management (OR-5)", () => {
  beforeEach(() => {
    mockNavigate.mockReset();

    vi.spyOn(ordersApi, "getOrderDrivers").mockResolvedValue({
      items: [
        {
          id: "drv-1",
          user_id: "u-d1",
          full_name: "Amit Patil",
          email: "driver001@swiftlogistics.com",
          is_active: true,
          licence_no: "LIC-001",
          vehicle_type: "car",
          vehicle_no: "MH20AB0001",
          status: "available",
          is_verified: true,
          has_active_order: false,
        },
        {
          id: "drv-2",
          user_id: "u-d2",
          full_name: null,
          email: "driver002@swiftlogistics.com",
          is_active: true,
          licence_no: "LIC-002",
          vehicle_type: "van",
          vehicle_no: "MH20AB0002",
          status: "offline",
          is_verified: false,
          has_active_order: false,
        },
      ],
    });

    vi.spyOn(ordersApi, "getLocationConfig").mockResolvedValue({
      country_code: "+91",
      region_codes: ["in"],
    });

    vi.spyOn(ordersApi, "getOrders").mockResolvedValue({
      items: SAMPLE_ORDERS,
      total: 45,
      page: 1,
      page_size: 10,
      pages: 5,
    });
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("uses default page_size 10 and handles debounced search, filters, sorting, pagination, loading, empty, and error states", async () => {
    renderOrders("admin");

    expect(
      await screen.findAllByText("ORD-20261222-0001"),
    ).not.toHaveLength(0);
    // Orders table displays driver full name + vehicle, and email fallback when unnamed
    expect(screen.getAllByText("Amit Patil").length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText(/MH20AB0001 · Car/i).length).toBeGreaterThanOrEqual(1);
    expect(
      screen.getAllByText("driver002@swiftlogistics.com").length,
    ).toBeGreaterThanOrEqual(1);
    expect(screen.getByText(/Showing/i)).toHaveTextContent(
      "Showing 1–10 of 45 orders",
    );
    expect(screen.getByLabelText(/Rows per page/i)).toHaveValue("10");

    // Debounced search resets page & passes q with page_size 10
    const searchInput = screen.getByLabelText(/Search orders/i);
    fireEvent.change(searchInput, { target: { value: "Asha" } });

    await waitFor(() => {
      expect(ordersApi.getOrders).toHaveBeenLastCalledWith(
        expect.objectContaining({
          q: "Asha",
          page: 1,
          page_size: 10,
          sort_by: "created_at",
          sort_order: "desc",
        }),
      );
    });

    // Status, Category, Driver, Date, and Sort controls
    fireEvent.change(screen.getByLabelText(/Filter by status/i), {
      target: { value: "assigned" },
    });
    fireEvent.change(screen.getByLabelText(/Filter by category/i), {
      target: { value: "fragile" },
    });
    fireEvent.change(screen.getByLabelText(/Filter by driver/i), {
      target: { value: "drv-1" },
    });
    fireEvent.change(screen.getByLabelText(/From date/i), {
      target: { value: "2026-12-20" },
    });
    fireEvent.change(screen.getByLabelText(/To date/i), {
      target: { value: "2026-12-22" },
    });
    fireEvent.change(screen.getByLabelText(/Sort by/i), {
      target: { value: "customer_name" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Sort direction/i }));

    await waitFor(() => {
      expect(ordersApi.getOrders).toHaveBeenLastCalledWith(
        expect.objectContaining({
          q: "Asha",
          status: "assigned",
          category: "fragile",
          driver_id: "drv-1",
          from_date: "2026-12-20",
          to_date: "2026-12-22",
          sort_by: "customer_name",
          sort_order: "asc",
        }),
      );
    });

    // Pagination next page
    fireEvent.click(screen.getByRole("button", { name: /Next page/i }));
    await waitFor(() => {
      expect(ordersApi.getOrders).toHaveBeenLastCalledWith(
        expect.objectContaining({ page: 2 }),
      );
    });

    // Mobile filters toggle button toggles aria-expanded
    const mobileToggle = screen.getByRole("button", { name: /^Filters/i });
    expect(mobileToggle).toHaveAttribute("aria-expanded", "false");
    fireEvent.click(mobileToggle);
    expect(mobileToggle).toHaveAttribute("aria-expanded", "true");

    // Empty state on reset + empty response
    ordersApi.getOrders.mockResolvedValueOnce({
      items: [],
      total: 0,
      page: 1,
      page_size: 20,
      pages: 1,
    });
    fireEvent.click(screen.getByRole("button", { name: /Reset Filters/i }));
    expect(
      await screen.findAllByText(/No orders found\./i),
    ).not.toHaveLength(0);

    // Error state
    ordersApi.getOrders.mockRejectedValueOnce(new Error("Network error"));
    fireEvent.click(screen.getByRole("button", { name: /Refresh orders/i }));
    expect(
      await screen.findByText(/Unable to reach the server/i),
    ).toBeInTheDocument();
  });

  it("enforces role-based action visibility and More menu items for dispatcher and driver", async () => {
    const { unmount } = renderOrders("dispatcher");
    await screen.findAllByText("ORD-20261222-0001");

    // Dispatcher sees Assign Driver on pending, Unassign on assigned, Retry on failed
    expect(
      screen.getAllByRole("button", { name: "Assign Driver" }).length,
    ).toBeGreaterThan(0);
    expect(
      screen.getAllByRole("button", { name: "Unassign" }).length,
    ).toBeGreaterThan(0);
    expect(
      screen.getAllByRole("button", { name: /Retry \(1\/3\)/i }).length,
    ).toBeGreaterThan(0);
    expect(
      screen.queryByRole("button", { name: "Start Transit" }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Deliver" }),
    ).not.toBeInTheDocument();

    // Pending More menu for dispatcher contains Edit Order and Cancel Order
    const morePendingBtns = screen.getAllByRole("button", {
      name: /More actions for ORD-20261222-0001/i,
    });
    fireEvent.click(morePendingBtns[0]);
    const menu = await screen.findByRole("menu");
    expect(
      within(menu).getByRole("menuitem", { name: "Edit Order" }),
    ).toBeInTheDocument();
    expect(
      within(menu).getByRole("menuitem", { name: "Cancel Order" }),
    ).toBeInTheDocument();
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByRole("menu")).not.toBeInTheDocument();

    // Cancelled More menu contains Archive Order without duplicating History
    const moreCancelledBtns = screen.getAllByRole("button", {
      name: /More actions for ORD-20261222-0006/i,
    });
    fireEvent.click(moreCancelledBtns[0]);
    const cancelMenu = await screen.findByRole("menu");
    expect(
      within(cancelMenu).getByRole("menuitem", { name: "Archive Order" }),
    ).toBeInTheDocument();
    expect(
      within(cancelMenu).queryByRole("menuitem", { name: "History" }),
    ).not.toBeInTheDocument();
    expect(
      screen.getAllByRole("button", {
        name: /View history for ORD-20261222-0006/i,
      }).length,
    ).toBeGreaterThanOrEqual(1);
    fireEvent.keyDown(document, { key: "Escape" });
    unmount();

    // Driver view: no New Order button, no driver filter, Start Transit & Deliver primary, Release & Mark Failed in More menu
    ordersApi.getOrders.mockResolvedValueOnce({
      items: [SAMPLE_ORDERS[1], SAMPLE_ORDERS[2]],
      total: 2,
      page: 1,
      page_size: 20,
      pages: 1,
    });
    renderOrders("driver");
    await screen.findAllByText("ORD-20261222-0002");

    expect(
      screen.queryByRole("button", { name: /New Order/i }),
    ).not.toBeInTheDocument();
    expect(screen.queryByLabelText(/Filter by driver/i)).not.toBeInTheDocument();
    expect(
      screen.getAllByRole("button", { name: "Start Transit" }).length,
    ).toBeGreaterThan(0);
    expect(
      screen.getAllByRole("button", { name: "Deliver" }).length,
    ).toBeGreaterThan(0);

    fireEvent.click(
      screen.getAllByRole("button", {
        name: /More actions for ORD-20261222-0002/i,
      })[0],
    );
    const drvMenu = await screen.findByRole("menu");
    expect(
      within(drvMenu).getByRole("menuitem", { name: "Release" }),
    ).toBeInTheDocument();
    expect(
      within(drvMenu).queryByRole("menuitem", { name: "Cancel" }),
    ).not.toBeInTheDocument();
  });

  it("validates reasons, handles failed transitions, submits multipart delivery proof, and shows history timeline", async () => {
    const updateSpy = vi.spyOn(ordersApi, "updateOrderStatus");
    vi.spyOn(ordersApi, "getOrderEvents").mockResolvedValue({
      order_id: "ord-pending",
      order_number: "ORD-20261222-0001",
      current_status: "assigned",
      items: [
        {
          id: "ev-1",
          order_id: "ord-pending",
          old_status: null,
          new_status: "pending",
          actor_email: "dispatcher@swiftlogistics.com",
          actor_role: "dispatcher",
          reason: "Order created.",
          event_at: "2026-12-22T08:00:00Z",
        },
        {
          id: "ev-2",
          order_id: "ord-pending",
          old_status: "pending",
          new_status: "assigned",
          actor_email: "admin@swiftlogistics.com",
          actor_role: "admin",
          reason: "Assigned to driver001",
          event_at: "2026-12-22T08:05:00Z",
        },
      ],
    });

    renderOrders("admin");
    await screen.findAllByText("ORD-20261222-0001");

    // Assign Driver dialog displays rich Driver Selection Cards and disables ineligible drivers
    const assignBtns = screen.getAllByRole("button", { name: "Assign Driver" });
    fireEvent.click(assignBtns[0]);
    const assignDialog = await screen.findByRole("dialog");
    const radioCards = await within(assignDialog).findAllByRole("radio");
    expect(radioCards).toHaveLength(2);
    expect(radioCards[0]).toBeEnabled();
    expect(radioCards[0]).toHaveTextContent(/Amit Patil/i);
    expect(radioCards[0]).toHaveTextContent(/MH20AB0001/i);
    expect(radioCards[0]).toHaveTextContent(/Verified/i);
    expect(radioCards[1]).toBeDisabled();
    expect(radioCards[1]).toHaveTextContent(/Unverified driver/i);
    fireEvent.click(within(assignDialog).getByRole("button", { name: /Close dialog/i }));

    // 1. Open Cancel Order via More menu -> enforces mandatory reason
    fireEvent.click(
      screen.getAllByRole("button", {
        name: /More actions for ORD-20261222-0001/i,
      })[0],
    );
    const moreMenu = await screen.findByRole("menu");
    fireEvent.click(
      within(moreMenu).getByRole("menuitem", { name: "Cancel Order" }),
    );

    const dialog = await screen.findByRole("dialog");
    const submitBtn = dialog.querySelector('button[type="submit"]');
    fireEvent.click(submitBtn);
    expect(
      await within(dialog).findByText(/Cancellation Reason is required/i),
    ).toBeInTheDocument();
    expect(updateSpy).not.toHaveBeenCalled();

    // Failed API status update displays error in dialog
    updateSpy.mockRejectedValueOnce({
      response: { data: { error: { message: "Conflict updating order." } } },
    });
    fireEvent.change(within(dialog).getByLabelText(/Cancellation Reason/i), {
      target: { value: "Customer cancelled" },
    });
    fireEvent.click(submitBtn);
    expect(
      await within(dialog).findByText(/Conflict updating order\./i),
    ).toBeInTheDocument();

    // Close dialog via Close button
    fireEvent.click(within(dialog).getByRole("button", { name: /Close dialog/i }));

    // 2. Delivery proof multipart submission & listing refresh
    updateSpy.mockResolvedValueOnce({
      ...SAMPLE_ORDERS[2],
      status: "delivered",
      invoice_number: "INV-20261222-0001",
    });
    fireEvent.click(screen.getAllByRole("button", { name: "Deliver" })[0]);
    const deliverDialog = await screen.findByRole("dialog");

    fireEvent.change(within(deliverDialog).getByLabelText(/Receiver Name/i), {
      target: { value: "Rohan Receiver" },
    });
    const fileInput = deliverDialog.querySelector('input[type="file"]');
    const validPngBytes = new Uint8Array([
      0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a,
      0x00, 0x00, 0x00, 0x0d, 0x49, 0x48, 0x44, 0x52,
    ]);
    const proofFile = new File([validPngBytes], "proof.png", { type: "image/png" });
    fireEvent.change(fileInput, { target: { files: [proofFile] } });

    await within(deliverDialog).findByText(/proof\.png/i);
    fireEvent.click(deliverDialog.querySelector('button[type="submit"]'));

    await waitFor(() => {
      expect(updateSpy).toHaveBeenCalledWith(
        "ord-transit",
        expect.any(FormData),
      );
      expect(
        screen.getByText(/ORD-20261222-0003 updated to Delivered/i),
      ).toBeInTheDocument();
    });

    const sentForm = updateSpy.mock.calls[1][1];
    expect(sentForm.get("status")).toBe("delivered");
    expect(sentForm.get("receiver_name")).toBe("Rohan Receiver");
    expect(sentForm.get("proof_type")).toBe("photo");
    expect(sentForm.get("proof_file")).toBeInstanceOf(File);

    // 3. History timeline dialog
    fireEvent.click(
      screen.getAllByRole("button", {
        name: /View history for ORD-20261222-0001/i,
      })[0],
    );
    const historyDialog = await screen.findByRole("dialog");
    expect(
      await within(historyDialog).findByText("Assigned to driver001"),
    ).toBeInTheDocument();
    expect(
      within(historyDialog).getByText(/admin@swiftlogistics\.com/i),
    ).toBeInTheDocument();
  });

  it("supports Edit Pending Order, multi-row selection, indeterminate Select All, Bulk Archive, Archived view, and Restore", async () => {
    const updateOrderSpy = vi
      .spyOn(ordersApi, "updateOrder")
      .mockResolvedValue({
        ...SAMPLE_ORDERS[0],
        customer_name: "Asha Edited",
        total: "28.00",
        version: 2,
      });
    const bulkArchiveSpy = vi
      .spyOn(ordersApi, "bulkArchiveOrders")
      .mockResolvedValue({
        archived_count: 1,
        archived_order_ids: ["ord-cancelled"],
        archived_at: "2026-12-22T10:00:00Z",
      });
    const restoreSpy = vi
      .spyOn(ordersApi, "restoreOrder")
      .mockResolvedValue({
        ...SAMPLE_ORDERS[5],
        archived_at: null,
      });

    renderOrders("admin");
    await screen.findAllByText("ORD-20261222-0001");

    // Edit Pending order via More menu
    fireEvent.click(
      screen.getAllByRole("button", {
        name: /More actions for ORD-20261222-0001/i,
      })[0],
    );
    const editMenu = await screen.findByRole("menu");
    fireEvent.click(within(editMenu).getByRole("menuitem", { name: "Edit Order" }));
    const editDialog = await screen.findByRole("dialog");
    expect(within(editDialog).getByLabelText(/Customer Name/i)).toHaveValue("Asha Rao");
    fireEvent.change(within(editDialog).getByLabelText(/Customer Name/i), {
      target: { value: "Asha Edited" },
    });
    fireEvent.click(within(editDialog).getByRole("button", { name: /Save Changes/i }));

    await waitFor(() => {
      expect(updateOrderSpy).toHaveBeenCalledWith(
        "ord-pending",
        expect.objectContaining({
          customer_name: "Asha Edited",
          expected_version: 1,
        }),
      );
      expect(
        screen.getByText(/ORD-20261222-0001 updated cleanly/i),
      ).toBeInTheDocument();
    });

    // Edit Pending Order shows "Not pinned" when coordinates are cleared and displays 409 Conflict banner
    updateOrderSpy.mockRejectedValueOnce({
      response: {
        status: 409,
        data: {
          error: {
            message:
              "Order was modified by another request. Refresh and try again.",
          },
        },
      },
    });
    fireEvent.click(
      screen.getAllByRole("button", {
        name: /More actions for ORD-20261222-0001/i,
      })[0],
    );
    const conflictMenu = await screen.findByRole("menu");
    fireEvent.click(
      within(conflictMenu).getByRole("menuitem", { name: "Edit Order" }),
    );
    const conflictDialog = await screen.findByRole("dialog");
    fireEvent.change(within(conflictDialog).getByLabelText(/Pickup Address/i), {
      target: { value: "Cleared Street" },
    });
    expect(within(conflictDialog).getByText(/Not pinned/i)).toBeInTheDocument();
    fireEvent.change(within(conflictDialog).getByLabelText(/Pickup Address/i), {
      target: { value: "FC Road, Pune" },
    });
    fireEvent.click(within(conflictDialog).getByRole("button", { name: /Cancel/i }));

    // Re-open with original coords and submit to verify 409 Conflict recovery banner
    fireEvent.click(
      screen.getAllByRole("button", {
        name: /More actions for ORD-20261222-0001/i,
      })[0],
    );
    const conflictMenu2 = await screen.findByRole("menu");
    fireEvent.click(
      within(conflictMenu2).getByRole("menuitem", { name: "Edit Order" }),
    );
    const conflictDialog2 = await screen.findByRole("dialog");
    fireEvent.click(
      within(conflictDialog2).getByRole("button", { name: /Save Changes/i }),
    );
    expect(
      await within(conflictDialog2).findByText(/Update Conflict Detected/i),
    ).toBeInTheDocument();
    fireEvent.click(
      within(conflictDialog2).getByRole("button", { name: /Close & Refresh/i }),
    );
    await waitFor(() => {
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    });

    // Partial selection shows indeterminate Select All + mixed-status disables Archive Selected
    const rowPendingCb = screen.getAllByLabelText("Select order ORD-20261222-0001")[0];
    const rowCancelledCb = screen.getAllByLabelText("Select order ORD-20261222-0006")[0];
    const selectAllCb = screen.getByLabelText("Select all orders on this page");

    fireEvent.click(rowPendingCb);
    expect(selectAllCb.indeterminate).toBe(true);
    expect(screen.getByText("1 order selected")).toBeInTheDocument();
    expect(
      screen.getByText(/Only cancelled orders can be archived/i),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: /Archive Selected/i }),
    ).toBeDisabled();

    // Select All selects current page, Clear Selection clears
    fireEvent.click(selectAllCb);
    expect(selectAllCb.checked).toBe(true);
    expect(screen.getByText("6 orders selected")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Clear Selection/i }));
    expect(screen.queryByRole("button", { name: /Archive Selected/i })).not.toBeInTheDocument();

    // Cancelled-only selection enables Archive Selected -> confirm -> calls bulkArchiveOrders
    fireEvent.click(rowCancelledCb);
    const bulkBtn = screen.getByRole("button", { name: /Archive Selected/i });
    expect(bulkBtn).toBeEnabled();
    fireEvent.click(bulkBtn);

    const bulkDialog = await screen.findByRole("dialog");
    fireEvent.click(
      within(bulkDialog).getByRole("button", { name: /Archive Selected/i }),
    );
    await waitFor(() => {
      expect(bulkArchiveSpy).toHaveBeenCalledWith({
        order_ids: ["ord-cancelled"],
        archive_reason: null,
      });
    });

    const archiveToast = await screen.findByRole("status");
    expect(archiveToast).toHaveTextContent(/1 cancelled order moved to Archived Orders\./i);
    const undoBtn = within(archiveToast).getByRole("button", { name: /Undo/i });
    fireEvent.click(undoBtn);
    await waitFor(() => {
      expect(restoreSpy).toHaveBeenCalledWith("ord-cancelled");
    });

    // Switch to Archived Orders tab -> Restore action works
    ordersApi.getOrders.mockResolvedValueOnce({
      items: [
        {
          ...SAMPLE_ORDERS[5],
          archived_at: "2026-12-22T10:00:00Z",
          archive_reason: "Cleanup",
        },
      ],
      total: 1,
      page: 1,
      page_size: 10,
      pages: 1,
    });
    fireEvent.click(screen.getByRole("tab", { name: /Archived Orders/i }));

    await waitFor(() => {
      expect(ordersApi.getOrders).toHaveBeenLastCalledWith(
        expect.objectContaining({
          archived: true,
          page: 1,
          page_size: 10,
        }),
      );
    });
    expect(screen.queryByLabelText("Select all orders on this page")).not.toBeInTheDocument();

    fireEvent.click(screen.getAllByRole("button", { name: /Restore/i })[0]);
    const restoreDialog = await screen.findByRole("dialog");
    fireEvent.click(
      within(restoreDialog).getByRole("button", { name: /Restore Order/i }),
    );
    await waitFor(() => {
      expect(restoreSpy).toHaveBeenCalledWith("ord-cancelled");
    });
  });

  it("auto-dismisses OrdersToast after minimum 3 seconds and pauses on hover", () => {
    vi.useFakeTimers();
    const onDismiss = vi.fn();
    const onUndo = vi.fn();

    render(
      <OrdersToast
        toast={{
          id: 99,
          tone: "success",
          durationMs: 2000, // clamped to min 3000ms
          message: "Order ORD-20261213-2827 moved to Archived Orders.",
          undoOrderIds: ["ord-cancelled"],
        }}
        onDismiss={onDismiss}
        onUndo={onUndo}
      />,
    );

    const toastEl = screen.getByRole("status");
    act(() => {
      vi.advanceTimersByTime(2999);
    });
    expect(onDismiss).not.toHaveBeenCalled();

    // Hover pauses countdown
    fireEvent.mouseEnter(toastEl);
    act(() => {
      vi.advanceTimersByTime(5000);
    });
    expect(onDismiss).not.toHaveBeenCalled();

    // Unhover restarts remaining duration (>= 3000ms) and dismisses cleanly
    fireEvent.mouseLeave(toastEl);
    act(() => {
      vi.advanceTimersByTime(3000);
    });
    expect(onDismiss).toHaveBeenCalledTimes(1);

    vi.useRealTimers();
  });

  it("supports manual assignment, automatic assignment, 409 conflicts, duplicate submit guard, and list refresh", async () => {
    let resolveAssign;
    const pendingPromise = new Promise((resolve) => {
      resolveAssign = resolve;
    });
    const assignSpy = vi
      .spyOn(ordersApi, "assignOrder")
      .mockImplementationOnce(() => pendingPromise)
      .mockRejectedValueOnce({
        response: {
          status: 409,
          data: {
            error: {
              message: "No eligible available driver found for automatic assignment.",
            },
          },
        },
      })
      .mockResolvedValueOnce({
        ...SAMPLE_ORDERS[0],
        status: "assigned",
        driver_id: "drv-1",
        driver_full_name: "Amit Patil",
        driver_email: "driver001@swiftlogistics.com",
        assignment_mode: "automatic",
        selection_strategy: "nearest_recent_location",
      });

    renderOrders("dispatcher");
    await screen.findAllByText("ORD-20261222-0001");

    // 1. Open Assign Driver -> Manual selection + duplicate submission guard
    fireEvent.click(screen.getAllByRole("button", { name: "Assign Driver" })[0]);
    const dialog = await screen.findByRole("dialog");
    const radioCards = await within(dialog).findAllByRole("radio");
    expect(radioCards[0]).toBeEnabled();
    expect(radioCards[1]).toBeDisabled();

    fireEvent.click(radioCards[0]);
    const submitManualBtn = within(dialog).getByRole("button", {
      name: "Assign Driver",
    });
    fireEvent.click(submitManualBtn);
    // Repeated click while in-flight must not trigger a second API call
    fireEvent.click(submitManualBtn);
    expect(assignSpy).toHaveBeenCalledTimes(1);
    expect(assignSpy).toHaveBeenCalledWith("ord-pending", {
      mode: "manual",
      driver_id: "drv-1",
      expected_version: 1,
    });

    await act(async () => {
      resolveAssign({
        ...SAMPLE_ORDERS[0],
        status: "assigned",
        driver_id: "drv-1",
        driver_full_name: "Amit Patil",
        driver_email: "driver001@swiftlogistics.com",
      });
    });

    expect(
      await screen.findByText(/ORD-20261222-0001 updated to Assigned · Assigned to Amit Patil/i),
    ).toBeInTheDocument();

    // 2. Auto Assign mode -> HTTP 409 conflict display, then successful auto-assign & refresh
    fireEvent.click(screen.getAllByRole("button", { name: "Assign Driver" })[0]);
    const autoDialog = await screen.findByRole("dialog");
    await within(autoDialog).findAllByRole("radio");

    fireEvent.click(within(autoDialog).getByRole("tab", { name: /Auto Assign/i }));
    expect(
      within(autoDialog).getByText(/1 eligible driver currently ready\./i),
    ).toBeInTheDocument();

    const autoSubmitBtn = within(autoDialog).getByRole("button", {
      name: /Auto-Assign Driver/i,
    });
    fireEvent.click(autoSubmitBtn);

    expect(
      await within(autoDialog).findByText(
        /No eligible available driver found for automatic assignment\./i,
      ),
    ).toBeInTheDocument();

    fireEvent.click(autoSubmitBtn);
    await waitFor(() => {
      expect(assignSpy).toHaveBeenNthCalledWith(3, "ord-pending", {
        mode: "automatic",
        expected_version: 1,
      });
      expect(ordersApi.getOrders).toHaveBeenCalledTimes(3);
    });
  });
});
