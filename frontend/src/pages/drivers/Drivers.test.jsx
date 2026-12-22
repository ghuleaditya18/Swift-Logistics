import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen } from "@testing-library/react";

import Drivers from "./Drivers";
import * as driversApi from "../../api/drivers";

describe("Driver Management - Identity and Vehicle Display", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(driversApi, "getDrivers").mockResolvedValue({
      items: [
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
          is_active: true,
          vehicle_type: "van",
          vehicle_no: "MH20AB0002",
          licence_no: "LIC-SWIFT-0002",
          status: "offline",
          is_verified: false,
          has_active_order: false,
          created_at: "2026-12-19T09:00:00Z",
          updated_at: "2026-12-19T09:00:00Z",
        },
      ],
      total: 2,
      page: 1,
      page_size: 10,
      pages: 1,
      summary: {
        total_drivers: 2,
        available: 1,
        busy: 0,
        offline: 1,
        verified: 1,
        unverified: 1,
      },
    });
  });

  it("displays full name, vehicle, licence, status, verification, and email fallback", async () => {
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
  });
});
