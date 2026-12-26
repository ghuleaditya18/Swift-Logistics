import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import {
  render,
  screen,
  fireEvent,
  waitFor,
  within,
} from "@testing-library/react";

import Drivers from "./Drivers";
import { AuthContext } from "../../context/useAuth";
import * as driversApi from "../../api/drivers";

const SAMPLE_DRIVERS = [
  {
    id: "drv-1",
    user_id: "u-1",
    full_name: "Amit Patil",
    email: "amit@swiftlogistics.com",
    is_active: true,
    vehicle_type: "motorcycle",
    vehicle_no: "MH20AB0001",
    licence_no: "LIC-SWIFT-0001",
    status: "available",
    is_verified: true,
    has_active_order: false,
    created_at: "2026-12-20T09:00:00Z",
    updated_at: "2026-12-20T09:00:00Z",
  },
  {
    id: "drv-2",
    user_id: "u-2",
    full_name: null,
    email: "driver002@swiftlogistics.com",
    is_active: false,
    vehicle_type: "van",
    vehicle_no: "MH20AB0002",
    licence_no: "LIC-SWIFT-0002",
    status: "offline",
    is_verified: false,
    has_active_order: false,
    created_at: "2026-12-19T09:00:00Z",
    updated_at: "2026-12-19T09:00:00Z",
  },
  {
    id: "drv-3",
    user_id: "u-3",
    full_name: "Rohan Busy",
    email: "rohan@swiftlogistics.com",
    is_active: true,
    vehicle_type: "car",
    vehicle_no: "MH20AB0003",
    licence_no: "LIC-SWIFT-0003",
    status: "busy",
    is_verified: true,
    has_active_order: true,
    created_at: "2026-12-21T09:00:00Z",
    updated_at: "2026-12-21T09:00:00Z",
  },
];

function renderDriversWithRole(role = "admin") {
  return render(
    <AuthContext.Provider
      value={{
        user: { id: "auth-1", email: `${role}@swiftlogistics.com`, role },
        role,
        isAuthenticated: true,
        loading: false,
      }}
    >
      <Drivers />
    </AuthContext.Provider>,
  );
}

describe("Driver Management (DR-1)", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(driversApi, "getDrivers").mockResolvedValue({
      items: SAMPLE_DRIVERS,
      total: 3,
      page: 1,
      page_size: 10,
      pages: 1,
      summary: {
        total_drivers: 3,
        available: 1,
        busy: 1,
        offline: 1,
        verified: 2,
        unverified: 1,
      },
    });
  });

  afterEach(() => {
    vi.clearAllMocks();
  });

  it("displays full name, vehicle, licence, status, verification, email fallback, and Account Inactive indicator on desktop and mobile", async () => {
    render(<Drivers />);

    expect(await screen.findAllByText("Amit Patil")).not.toHaveLength(0);
    expect(screen.getAllByText("amit@swiftlogistics.com").length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText("MH20AB0001").length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText("Motorcycle").length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText("LIC-SWIFT-0001").length).toBeGreaterThanOrEqual(1);

    // Fallback when historical driver has full_name = null
    expect(
      screen.getAllByText("driver002@swiftlogistics.com").length,
    ).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText("Name not set").length).toBeGreaterThanOrEqual(1);

    // Both desktop table and mobile cards render Account Inactive for drv-2
    expect(screen.getAllByText("Account Inactive")).toHaveLength(2);
  });

  it("supports Account Status filter (is_active) and resetting filters", async () => {
    renderDriversWithRole("admin");
    await screen.findAllByText("Amit Patil");

    const accountFilter = screen.getByLabelText(/Filter by account status/i);
    fireEvent.change(accountFilter, { target: { value: "false" } });

    await waitFor(() => {
      expect(driversApi.getDrivers).toHaveBeenLastCalledWith(
        expect.objectContaining({ is_active: false, page: 1 }),
      );
    });

    fireEvent.change(accountFilter, { target: { value: "true" } });
    await waitFor(() => {
      expect(driversApi.getDrivers).toHaveBeenLastCalledWith(
        expect.objectContaining({ is_active: true, page: 1 }),
      );
    });

    fireEvent.click(screen.getByRole("button", { name: /Reset/i }));
    await waitFor(() => {
      const lastCall = driversApi.getDrivers.mock.calls.at(-1)?.[0] || {};
      expect(lastCall.is_active).toBeUndefined();
    });
  });

  it("handles verification toggle, edit workflow (locking Busy status), and API errors", async () => {
    const updateSpy = vi
      .spyOn(driversApi, "updateDriver")
      .mockResolvedValueOnce({ ...SAMPLE_DRIVERS[1], is_verified: true })
      .mockResolvedValueOnce({
        ...SAMPLE_DRIVERS[2],
        vehicle_no: "MH20AB9999",
      })
      .mockRejectedValueOnce({
        response: {
          status: 409,
          data: { error: { message: "Cannot unverify a driver with an active order." } },
        },
      });

    renderDriversWithRole("admin");
    await screen.findAllByText("Amit Patil");

    // Verify drv-2 (Unverified -> Verify)
    const verifyBtns = screen.getAllByRole("button", { name: "Verify" });
    fireEvent.click(verifyBtns[0]);

    await waitFor(() => {
      expect(updateSpy).toHaveBeenCalledWith("drv-2", { is_verified: true });
      expect(
        screen.getByText(/driver002@swiftlogistics\.com marked as Verified\./i),
      ).toBeInTheDocument();
    });

    // Edit busy driver drv-3: Driver Status field is disabled and status omitted from payload
    fireEvent.click(screen.getByRole("button", { name: "Edit Rohan Busy" }));
    const editDialog = await screen.findByRole("dialog");
    expect(
      within(editDialog).getByLabelText(/Driver Status/i),
    ).toBeDisabled();

    fireEvent.change(
      within(editDialog).getByLabelText(/Vehicle Registration Number/i),
      { target: { value: "MH20AB9999" } },
    );
    fireEvent.click(
      within(editDialog).getByRole("button", { name: /Save Changes/i }),
    );

    await waitFor(() => {
      expect(updateSpy).toHaveBeenNthCalledWith(
        2,
        "drv-3",
        expect.objectContaining({ vehicle_no: "MH20AB9999" }),
      );
      expect(updateSpy.mock.calls[1][1].status).toBeUndefined();
    });
    await waitFor(() => {
      expect(driversApi.getDrivers).toHaveBeenCalledTimes(3);
    });

    // Unverify conflict shows error banner cleanly
    const unverifyBtns = screen.getAllByRole("button", { name: "Unverify" });
    fireEvent.click(unverifyBtns[0]);
    expect(
      await screen.findByText(/Cannot unverify a driver with an active order\./i),
    ).toBeInTheDocument();
  });

  it("handles deactivation confirmation, success, HTTP 409 active-order conflict, and load failure", async () => {
    const updateSpy = vi
      .spyOn(driversApi, "updateDriver")
      .mockResolvedValueOnce({
        ...SAMPLE_DRIVERS[0],
        is_active: false,
        status: "offline",
      })
      .mockRejectedValueOnce({
        response: {
          status: 409,
          data: {
            error: { message: "Cannot deactivate a driver with an active order." },
          },
        },
      });

    renderDriversWithRole("admin");
    await screen.findAllByText("Amit Patil");

    // 1. Open confirmation and cancel without calling API
    fireEvent.click(
      screen.getByRole("button", { name: "Deactivate Amit Patil" }),
    );
    const cancelDialog = await screen.findByRole("dialog");
    fireEvent.click(
      within(cancelDialog).getByRole("button", { name: /Cancel/i }),
    );
    expect(updateSpy).not.toHaveBeenCalled();

    // 2. Confirm deactivation of Amit Patil -> succeeds
    fireEvent.click(
      screen.getByRole("button", { name: "Deactivate Amit Patil" }),
    );
    const confirmDialog = await screen.findByRole("dialog");
    fireEvent.click(
      within(confirmDialog).getByRole("button", { name: /^Deactivate$/i }),
    );

    await waitFor(() => {
      expect(updateSpy).toHaveBeenCalledWith("drv-1", { is_active: false });
      expect(screen.getByText(/Amit Patil account deactivated\./i)).toBeInTheDocument();
    });

    // 3. Deactivating busy driver Rohan Busy -> 409 conflict rendered in dialog
    fireEvent.click(
      screen.getByRole("button", { name: "Deactivate Rohan Busy" }),
    );
    const conflictDialog = await screen.findByRole("dialog");
    fireEvent.click(
      within(conflictDialog).getByRole("button", { name: /^Deactivate$/i }),
    );
    expect(
      await within(conflictDialog).findByText(
        /Cannot deactivate a driver with an active order\./i,
      ),
    ).toBeInTheDocument();
    fireEvent.click(
      within(conflictDialog).getByRole("button", { name: /Cancel/i }),
    );

    // 4. API failure on load displays alert
    driversApi.getDrivers.mockRejectedValueOnce({
      response: { data: { error: { message: "Failed to load drivers." } } },
    });
    fireEvent.change(screen.getByLabelText(/Filter by account status/i), {
      target: { value: "false" },
    });
    expect(
      await screen.findByText(/Failed to load drivers\./i),
    ).toBeInTheDocument();
  });

  it("enforces role-based action visibility (hides management actions for non-admin)", async () => {
    renderDriversWithRole("dispatcher");
    await screen.findAllByText("Amit Patil");

    expect(
      screen.queryByRole("button", { name: /Add Driver/i }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Verify" }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /Edit Amit Patil/i }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /Deactivate Amit Patil/i }),
    ).not.toBeInTheDocument();
  });
});
