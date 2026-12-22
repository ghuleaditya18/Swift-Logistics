import { describe, it, expect, vi, beforeEach } from "vitest";
import {
  render,
  screen,
  fireEvent,
  waitFor,
  within,
} from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";

import Settings from "./Settings";
import { AuthContext } from "../../context/useAuth";
import * as settingsApi from "../../api/settings";

const MOCK_SETTINGS = {
  id: "set-1",
  company_name: "Swift Logistics",
  company_email: "support@swiftlogistics.com",
  company_phone: "+919876543210",
  company_address: "Baner Road, Pune",
  currency_code: "INR",
  time_zone: "Asia/Kolkata",
  country_code: "+91",
  base_amount: "5.00",
  rate_per_km: "1.50",
  free_weight_kg: "5.00",
  rate_per_kg: "0.50",
  tax_rate: "0.18",
  auto_dispatch_enabled: false,
  notifications_enabled: true,
  tracking_enabled: true,
};

function renderSettings(role = "admin") {
  return render(
    <AuthContext.Provider
      value={{
        user: {
          id: "u-1",
          full_name: "Aditya Ghule",
          email: "aditya@swiftlogistics.com",
          role,
          is_active: true,
        },
        role,
        isAuthenticated: true,
        loading: false,
        setUser: vi.fn(),
        logout: vi.fn(),
      }}
    >
      <MemoryRouter>
        <Settings />
      </MemoryRouter>
    </AuthContext.Provider>,
  );
}

describe("Settings - Single Global Edit Workflow", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(settingsApi, "getSettings").mockResolvedValue({ ...MOCK_SETTINGS });
  });

  it("opens in read-only mode with zero active inputs and exactly one Edit Settings button", async () => {
    const { container } = renderSettings("admin");

    await screen.findByText("Company Details");
    expect(screen.getByText("Regional Settings")).toBeInTheDocument();
    expect(screen.getByText("Base Pricing")).toBeInTheDocument();
    expect(screen.getByText("Weight Pricing")).toBeInTheDocument();
    expect(screen.getByText("Tax Configuration")).toBeInTheDocument();
    expect(screen.getByText("Operational Preferences")).toBeInTheDocument();

    const editButtons = screen.getAllByRole("button", { name: /Edit Settings/i });
    expect(editButtons).toHaveLength(1);
    expect(
      screen.queryByRole("button", { name: /Save Changes/i }),
    ).not.toBeInTheDocument();

    // No active form inputs, selects, textareas, or switches in default view
    expect(container.querySelectorAll("input, select, textarea")).toHaveLength(0);
    expect(screen.queryAllByRole("switch")).toHaveLength(0);
  });

  it("enters global edit mode for all six sections, confirms dirty cancel, and preserves draft on API error", async () => {
    const updateSpy = vi.spyOn(settingsApi, "updateSettings");

    renderSettings("admin");
    await screen.findByText("Company Details");

    // Enter edit mode without triggering immediate PUT /settings submit
    fireEvent.click(screen.getByRole("button", { name: /Edit Settings/i }));
    expect(updateSpy).not.toHaveBeenCalled();
    expect(screen.getAllByRole("button", { name: /Save Changes/i })).toHaveLength(1);
    expect(screen.getAllByRole("button", { name: /^Cancel$/i })).toHaveLength(1);
    expect(screen.getAllByRole("switch")).toHaveLength(3);

    // Dirty edit -> Cancel asks confirmation -> Keep Editing preserves draft -> Discard restores
    const nameInput = screen.getByLabelText(/Company Name/i);
    fireEvent.change(nameInput, { target: { value: "Swift Express Co" } });
    fireEvent.click(screen.getByRole("button", { name: /^Cancel$/i }));

    const confirmDialog = await screen.findByRole("dialog");
    expect(
      within(confirmDialog).getByText(/Discard unsaved changes\?/i),
    ).toBeInTheDocument();
    fireEvent.click(
      within(confirmDialog).getByRole("button", { name: /Keep Editing/i }),
    );
    expect(screen.getByLabelText(/Company Name/i)).toHaveValue("Swift Express Co");

    fireEvent.click(screen.getByRole("button", { name: /^Cancel$/i }));
    const confirmDialog2 = await screen.findByRole("dialog");
    fireEvent.click(
      within(confirmDialog2).getByRole("button", { name: /Discard Changes/i }),
    );
    expect(screen.queryByLabelText(/Company Name/i)).not.toBeInTheDocument();
    expect(screen.getByText("Swift Logistics")).toBeInTheDocument();

    // Enter edit mode again -> Failed API save stays in edit mode and keeps draft
    fireEvent.click(screen.getByRole("button", { name: /Edit Settings/i }));
    fireEvent.change(screen.getByLabelText(/Company Name/i), {
      target: { value: "Swift Logistics Updated" },
    });
    updateSpy.mockRejectedValueOnce({
      response: { data: { error: { message: "Database timeout" } } },
    });
    fireEvent.click(screen.getByRole("button", { name: /Save Changes/i }));
    expect(await screen.findByText("Database timeout")).toBeInTheDocument();
    expect(screen.getByLabelText(/Company Name/i)).toHaveValue(
      "Swift Logistics Updated",
    );

    // Successful save exits edit mode and displays saved value
    updateSpy.mockResolvedValueOnce({
      ...MOCK_SETTINGS,
      company_name: "Swift Logistics Updated",
    });
    fireEvent.click(screen.getByRole("button", { name: /Save Changes/i }));
    await waitFor(() => {
      expect(screen.queryByLabelText(/Company Name/i)).not.toBeInTheDocument();
    });
    expect(screen.getByText("Swift Logistics Updated")).toBeInTheDocument();
  });

  it("hides Edit Settings and prevents edit mode for dispatcher and driver roles", async () => {
    for (const nonAdmin of ["dispatcher", "driver"]) {
      const { unmount } = renderSettings(nonAdmin);
      await screen.findByText("Company Details");
      expect(
        screen.queryByRole("button", { name: /Edit Settings/i }),
      ).not.toBeInTheDocument();
      unmount();
    }
  });
});
