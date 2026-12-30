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
import {
  formatAverageRating,
  formatDurationMinutes,
  formatSuccessRate,
} from "../../utils/driverUtils";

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

describe("Driver Performance (DR-5)", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(driversApi, "getDrivers").mockResolvedValue({
      items: SAMPLE_DRIVERS,
      total: 1,
      page: 1,
      page_size: 10,
      pages: 1,
      summary: {
        total_drivers: 1,
        available: 1,
        busy: 0,
        offline: 0,
        verified: 1,
        unverified: 0,
      },
    });
  });

  afterEach(() => {
    vi.clearAllMocks();
  });

  it("formats success rate, average rating, and duration accurately", () => {
    expect(formatSuccessRate(93.75)).toBe("93.75%");
    expect(formatSuccessRate(50)).toBe("50%");
    expect(formatSuccessRate(50.5)).toBe("50.5%");
    expect(formatSuccessRate(0)).toBe("0%");
    expect(formatSuccessRate(null)).toBe("No Data");

    expect(formatAverageRating(4.5)).toBe("4.50 / 5");
    expect(formatAverageRating(null)).toBe("Not Rated");
    expect(formatAverageRating(6)).toBe("Not Rated");

    expect(formatDurationMinutes(null)).toBe("Unavailable");
    expect(formatDurationMinutes(0.63)).toBe("38 sec");
    expect(formatDurationMinutes(12.9)).toBe("12m 54s");
    expect(formatDurationMinutes(48)).toBe("48 min");
    expect(formatDurationMinutes(75)).toBe("1h 15m");
    expect(formatDurationMinutes(120)).toBe("2h");
  });

  it("renders all five metrics accurately with Not Rated when rating is missing", async () => {
    vi.spyOn(driversApi, "getDriverPerformance").mockResolvedValueOnce({
      driver_id: "drv-1",
      performance: {
        delivered_orders: 120,
        failed_orders: 8,
        success_rate: 93.75,
        average_rating: null,
        average_delivery_time_minutes: 48.5,
      },
    });

    renderDriversWithRole("admin");
    await screen.findAllByText("Amit Patil");

    fireEvent.click(
      screen.getByRole("button", { name: "View performance for Amit Patil" }),
    );

    const dialog = await screen.findByRole("dialog");
    expect(
      within(dialog).getByText("Driver Performance: Amit Patil"),
    ).toBeInTheDocument();

    expect(await within(dialog).findByText("120")).toBeInTheDocument();
    expect(within(dialog).getByText("8")).toBeInTheDocument();
    expect(within(dialog).getByText("93.75%")).toBeInTheDocument();
    expect(within(dialog).getByText("Not Rated")).toBeInTheDocument();
    expect(within(dialog).getByText("48m 30s")).toBeInTheDocument();
  });

  it("displays actual average rating when rating records exist", async () => {
    vi.spyOn(driversApi, "getDriverPerformance").mockResolvedValueOnce({
      driver_id: "drv-1",
      performance: {
        delivered_orders: 10,
        failed_orders: 2,
        success_rate: 83.33,
        average_rating: 4.5,
        average_delivery_time_minutes: 75,
      },
    });

    renderDriversWithRole("dispatcher");
    await screen.findAllByText("Amit Patil");

    // Dispatcher can view performance, while management actions remain hidden
    expect(
      screen.queryByRole("button", { name: /Add Driver/i }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /Edit Amit Patil/i }),
    ).not.toBeInTheDocument();

    fireEvent.click(
      screen.getByRole("button", { name: "View performance for Amit Patil" }),
    );

    const dialog = await screen.findByRole("dialog");
    expect(await within(dialog).findByText("4.50 / 5")).toBeInTheDocument();
    expect(within(dialog).getByText("83.33%")).toBeInTheDocument();
    expect(within(dialog).getByText("1h 15m")).toBeInTheDocument();
  });

  it("renders zero-data empty state cleanly without division errors", async () => {
    vi.spyOn(driversApi, "getDriverPerformance").mockResolvedValueOnce({
      driver_id: "drv-1",
      performance: {
        delivered_orders: 0,
        failed_orders: 0,
        success_rate: null,
        average_rating: null,
        average_delivery_time_minutes: null,
      },
    });

    renderDriversWithRole("admin");
    await screen.findAllByText("Amit Patil");

    fireEvent.click(
      screen.getByRole("button", { name: "View performance for Amit Patil" }),
    );

    const dialog = await screen.findByRole("dialog");
    expect(
      await within(dialog).findByText(
        /No completed deliveries or failed delivery attempts have been recorded/i,
      ),
    ).toBeInTheDocument();
    expect(within(dialog).getByText("No Data")).toBeInTheDocument();
    expect(within(dialog).getByText("Not Rated")).toBeInTheDocument();
    expect(within(dialog).getByText("Unavailable")).toBeInTheDocument();
  });

  it("shows loading state, disables duplicate requests, handles error, and supports retry", async () => {
    let resolveFirst;
    const perfSpy = vi
      .spyOn(driversApi, "getDriverPerformance")
      .mockImplementationOnce(
        () =>
          new Promise((resolve) => {
            resolveFirst = resolve;
          }),
      )
      .mockRejectedValueOnce({
        response: {
          status: 500,
          data: { error: { message: "Database temporarily unavailable." } },
        },
      })
      .mockResolvedValueOnce({
        driver_id: "drv-1",
        performance: {
          delivered_orders: 1,
          failed_orders: 1,
          success_rate: 50,
          average_rating: null,
          average_delivery_time_minutes: 12.9,
        },
      });

    renderDriversWithRole("admin");
    await screen.findAllByText("Amit Patil");

    fireEvent.click(
      screen.getByRole("button", { name: "View performance for Amit Patil" }),
    );

    const dialog = await screen.findByRole("dialog");
    expect(
      within(dialog).getByText(/Loading performance metrics/i),
    ).toBeInTheDocument();

    // Refresh button disabled while loading -> prevents duplicate requests
    const loadingBtn = within(dialog).getByRole("button", {
      name: /Loading\.\.\./i,
    });
    expect(loadingBtn).toBeDisabled();
    fireEvent.click(loadingBtn);
    expect(perfSpy).toHaveBeenCalledTimes(1);

    resolveFirst({
      driver_id: "drv-1",
      performance: {
        delivered_orders: 2,
        failed_orders: 0,
        success_rate: 100,
        average_rating: null,
        average_delivery_time_minutes: 10,
      },
    });
    expect(await within(dialog).findByText("100%")).toBeInTheDocument();

    // Trigger refresh -> fails with API error
    fireEvent.click(within(dialog).getByRole("button", { name: /Refresh/i }));
    expect(
      await within(dialog).findByText(/Database temporarily unavailable\./i),
    ).toBeInTheDocument();

    // Retry succeeds and renders updated real metrics
    fireEvent.click(within(dialog).getByRole("button", { name: /Retry/i }));
    await waitFor(() => {
      expect(within(dialog).getByText("50%")).toBeInTheDocument();
      expect(within(dialog).getByText("12m 54s")).toBeInTheDocument();
    });
    expect(perfSpy).toHaveBeenCalledTimes(3);
  });

  it("hides performance action for unauthorized driver role", async () => {
    renderDriversWithRole("driver");
    await screen.findAllByText("Amit Patil");

    expect(
      screen.queryByRole("button", { name: /View performance for Amit Patil/i }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /^Performance$/i }),
    ).not.toBeInTheDocument();
  });
});
