import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import {
  render,
  screen,
  fireEvent,
  waitFor,
  within,
} from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";

import OrderDetails from "./OrderDetails";
import { AuthContext } from "../../context/useAuth";
import * as ordersApi from "../../api/orders";

function renderOrderDetails({
  orderId = "ord-pending",
  role = "dispatcher",
} = {}) {
  return render(
    <AuthContext.Provider
      value={{
        user: { id: "u-1", email: "disp@swiftlogistics.com", role },
        role,
        isAuthenticated: true,
        loading: false,
      }}
    >
      <MemoryRouter initialEntries={[`/orders/${orderId}`]}>
        <Routes>
          <Route path="/orders" element={<div>Orders List Route</div>} />
          <Route path="/jobs" element={<div>Driver Jobs Route</div>} />
          <Route path="/orders/:id" element={<OrderDetails />} />
        </Routes>
      </MemoryRouter>
    </AuthContext.Provider>,
  );
}

const BASE_PENDING_DETAIL = {
  id: "ord-pending",
  number: "ORD-20261224-0001",
  tracking_code: "trk-detail-001",
  customer_name: "Asha Rao",
  customer_phone: "+919876500001",
  customer_email: null,
  pickup_address: "FC Road, Pune",
  pickup_lat: "18.5204000",
  pickup_lng: "73.8567000",
  drop_address: "Hinjewadi, Pune",
  drop_lat: "18.5913000",
  drop_lng: "73.7389000",
  category: "parcel",
  description: "Contract folder",
  weight_kg: "8.00",
  instructions: "Call before arrival",
  distance_km: "12.40",
  base_amount: "5.00",
  distance_amount: "18.60",
  weight_amount: "1.50",
  total: "25.10",
  tax_rate: "0.1800",
  tax: "4.52",
  final_total: "29.62",
  status: "pending",
  driver_id: null,
  driver: null,
  pricing: {
    currency_code: "INR",
    distance_km: "12.40",
    base_amount: "5.00",
    distance_amount: "18.60",
    weight_kg: "8.00",
    weight_amount: "1.50",
    subtotal: "25.10",
    tax_rate: "0.1800",
    tax_amount: "4.52",
    final_total: "29.62",
    is_estimate: true,
    pricing_source: "estimated_from_settings",
  },
  proof: null,
  invoice: null,
  retry_count: 0,
  failure_reason: null,
  assigned_at: null,
  picked_up_at: null,
  delivered_at: null,
  version: 1,
  archived_at: null,
  created_at: "2026-12-24T08:00:00Z",
  updated_at: "2026-12-24T08:00:00Z",
  events: [
    {
      id: "ev-1",
      order_id: "ord-pending",
      old_status: null,
      new_status: "pending",
      actor_full_name: "Shruti Salunkhe",
      actor_email: "disp@swiftlogistics.com",
      actor_role: "dispatcher",
      reason: "Order created.",
      event_at: "2026-12-24T08:00:00Z",
      created_at: "2026-12-24T08:00:00Z",
    },
  ],
};

const DELIVERED_DETAIL = {
  ...BASE_PENDING_DETAIL,
  id: "ord-delivered",
  number: "ORD-20261224-0099",
  status: "delivered",
  version: 4,
  driver_id: "drv-1",
  driver: {
    id: "drv-1",
    user_id: "u-drv-1",
    full_name: "Kiran Deshpande",
    email: "kiran@swiftlogistics.com",
    vehicle_type: "van",
    vehicle_no: "MH12AB1234",
    licence_no: "LIC-SWIFT-0001",
    status: "available",
    is_verified: true,
  },
  pricing: {
    ...BASE_PENDING_DETAIL.pricing,
    is_estimate: false,
    pricing_source: "invoice",
  },
  proof: {
    id: "prf-1",
    receiver_name: "Riya Kulkarni",
    proof_type: "photo",
    lat: "18.5913000",
    lng: "73.7389000",
    delivered_at: "2026-12-24T10:30:00Z",
    created_at: "2026-12-24T10:30:00Z",
    has_file: true,
    file_extension: "png",
  },
  invoice: {
    id: "inv-1",
    number: "INV-20261224-0001",
    subtotal: "25.10",
    tax_rate: "0.1800",
    tax: "4.52",
    total: "29.62",
    paid_at: "2026-12-24T11:00:00Z",
    method: "upi",
    reference: "UPI-REF-99",
    created_at: "2026-12-24T10:30:00Z",
  },
  events: [
    ...BASE_PENDING_DETAIL.events,
    {
      id: "ev-2",
      order_id: "ord-delivered",
      old_status: "in_transit",
      new_status: "delivered",
      actor_full_name: "Kiran Deshpande",
      actor_email: "kiran@swiftlogistics.com",
      actor_role: "driver",
      reason: "Delivered to Riya Kulkarni.",
      event_at: "2026-12-24T10:30:00Z",
      created_at: "2026-12-24T10:30:00Z",
    },
  ],
};

describe("OrderDetails & Conflict Recovery (OR-4)", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(ordersApi, "getLocationConfig").mockResolvedValue({
      country_code: "+91",
      region_codes: ["in"],
    });
    vi.spyOn(ordersApi, "getOrderDrivers").mockResolvedValue({ items: [] });
  });

  afterEach(() => {
    vi.clearAllMocks();
  });

  it("renders loading and error recovery state when fetch fails", async () => {
    const getSpy = vi
      .spyOn(ordersApi, "getOrderDetail")
      .mockRejectedValueOnce({
        response: { data: { error: { message: "Order not found." } } },
      })
      .mockResolvedValueOnce(BASE_PENDING_DETAIL);

    renderOrderDetails({ orderId: "ord-pending" });

    expect(screen.getByText(/Loading order details/i)).toBeInTheDocument();
    expect(await screen.findByText("Order not found.")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Retry/i }));
    expect(
      (await screen.findAllByText("ORD-20261224-0001")).length,
    ).toBeGreaterThan(0);
    expect(getSpy).toHaveBeenCalledTimes(2);
  });

  it("displays unassigned pending order breakdown, empty states, and context-aware actions", async () => {
    vi.spyOn(ordersApi, "getOrderDetail").mockResolvedValue(
      BASE_PENDING_DETAIL,
    );

    renderOrderDetails({ orderId: "ord-pending", role: "dispatcher" });

    expect(
      (await screen.findAllByText("ORD-20261224-0001")).length,
    ).toBeGreaterThan(0);
    expect(screen.getByText("Asha Rao")).toBeInTheDocument();
    expect(screen.getByText("trk-detail-001")).toBeInTheDocument();
    expect(
      screen.getByText(/No driver is currently assigned to this order/i),
    ).toBeInTheDocument();
    expect(screen.getByText("Tax Estimated")).toBeInTheDocument();
    expect(screen.getByText("₹25.10")).toBeInTheDocument();
    expect(screen.getByText("₹4.52")).toBeInTheDocument();
    expect(screen.getByText("₹29.62")).toBeInTheDocument();
    expect(
      screen.getByText(/Delivery proof will appear once the order is marked Delivered/i),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/Invoice will be generated upon delivery/i),
    ).toBeInTheDocument();
    expect(screen.getByText("Shruti Salunkhe (disp@swiftlogistics.com) (Dispatcher)")).toBeInTheDocument();

    // Pending actions available for staff
    expect(screen.getByRole("button", { name: /Edit Order/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Assign Driver/i })).toBeInTheDocument();
  });

  it("renders delivered order driver, proof, invoice, timeline, staff proof preview, and hides Edit Order", async () => {
    vi.spyOn(ordersApi, "getOrderDetail").mockResolvedValue(DELIVERED_DETAIL);
    const proofSpy = vi
      .spyOn(ordersApi, "getOrderProofBlob")
      .mockResolvedValue(new Blob(["png"], { type: "image/png" }));
    vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:staff-proof-preview");
    vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => {});

    renderOrderDetails({ orderId: "ord-delivered", role: "admin" });

    expect(
      (await screen.findAllByText("ORD-20261224-0099")).length,
    ).toBeGreaterThan(0);
    expect(screen.getByText("Kiran Deshpande")).toBeInTheDocument();
    expect(screen.getByText(/MH12AB1234/)).toBeInTheDocument();
    expect(screen.getByText("Invoiced")).toBeInTheDocument();
    expect(screen.getByText("INV-20261224-0001")).toBeInTheDocument();
    expect(screen.getByText("Riya Kulkarni")).toBeInTheDocument();
    expect(screen.getByText("Uploaded (PNG)")).toBeInTheDocument();
    expect(screen.getByText("Paid (upi)")).toBeInTheDocument();
    expect(screen.getByText("Delivered to Riya Kulkarni.")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /View Proof Image/i }));
    await waitFor(() => {
      expect(proofSpy).toHaveBeenCalledWith("ord-delivered");
    });
    expect(
      await screen.findByAltText(/Proof of delivery for ORD-20261224-0099/i),
    ).toHaveAttribute("src", "blob:staff-proof-preview");

    expect(
      screen.queryByRole("button", { name: /Edit Order/i }),
    ).not.toBeInTheDocument();
  });

  it("handles 409 conflict during Edit Order and reloads latest version without silent overwrite", async () => {
    const getDetailSpy = vi
      .spyOn(ordersApi, "getOrderDetail")
      .mockResolvedValueOnce(BASE_PENDING_DETAIL)
      .mockResolvedValueOnce({
        ...BASE_PENDING_DETAIL,
        customer_name: "Asha Updated Elsewhere",
        version: 2,
      })
      .mockResolvedValueOnce({
        ...BASE_PENDING_DETAIL,
        customer_name: "Asha Final Edit",
        version: 3,
      });

    const updateSpy = vi
      .spyOn(ordersApi, "updateOrder")
      .mockRejectedValueOnce({
        response: {
          status: 409,
          data: {
            error: {
              message:
                "Order was modified by another request. Refresh and try again.",
            },
          },
        },
      })
      .mockResolvedValueOnce({
        ...BASE_PENDING_DETAIL,
        customer_name: "Asha Final Edit",
        version: 3,
      });

    renderOrderDetails({ orderId: "ord-pending", role: "dispatcher" });

    fireEvent.click(await screen.findByRole("button", { name: /Edit Order/i }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText("Version 1")).toBeInTheDocument();

    fireEvent.change(within(dialog).getByLabelText(/Customer Name/i), {
      target: { value: "Stale Draft Name" },
    });
    fireEvent.click(
      within(dialog).getByRole("button", { name: /Save Changes/i }),
    );

    expect(
      await within(dialog).findByText("Update Conflict Detected"),
    ).toBeInTheDocument();
    expect(updateSpy).toHaveBeenCalledTimes(1);

    // Clicking Reload Latest fetches v2 without auto-resubmitting
    fireEvent.click(
      within(dialog).getByRole("button", { name: /Reload Latest/i }),
    );

    expect(
      await within(dialog).findByText(/Loaded latest server version \(v2\)/i),
    ).toBeInTheDocument();
    expect(getDetailSpy).toHaveBeenCalledTimes(2);
    expect(updateSpy).toHaveBeenCalledTimes(1);
    expect(within(dialog).getByText("Version 2")).toBeInTheDocument();
    expect(within(dialog).getByLabelText(/Customer Name/i)).toHaveValue(
      "Asha Updated Elsewhere",
    );

    // Now user can safely edit and save using updated version 2
    fireEvent.change(within(dialog).getByLabelText(/Customer Name/i), {
      target: { value: "Asha Final Edit" },
    });
    fireEvent.click(
      within(dialog).getByRole("button", { name: /Save Changes/i }),
    );

    await waitFor(() => {
      expect(updateSpy).toHaveBeenLastCalledWith(
        "ord-pending",
        expect.objectContaining({
          customer_name: "Asha Final Edit",
          expected_version: 2,
        }),
      );
    });
  });
});
