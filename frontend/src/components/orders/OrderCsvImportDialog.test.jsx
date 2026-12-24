import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import {
  render,
  screen,
  fireEvent,
  waitFor,
  within,
} from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";

import Orders from "../../pages/orders/Orders";
import { AuthContext } from "../../context/useAuth";
import * as ordersApi from "../../api/orders";

function renderOrdersWithRole(role = "dispatcher") {
  return render(
    <AuthContext.Provider
      value={{
        user: { id: "u-1", email: `${role}@swiftlogistics.com`, role },
        role,
        isAuthenticated: true,
        loading: false,
      }}
    >
      <MemoryRouter initialEntries={["/orders"]}>
        <Orders />
      </MemoryRouter>
    </AuthContext.Provider>,
  );
}

describe("OrderCsvImportDialog & Orders CSV Integration (OR-6)", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(ordersApi, "getOrders").mockResolvedValue({
      items: [],
      total: 0,
      page: 1,
      page_size: 10,
      pages: 1,
    });
    vi.spyOn(ordersApi, "getOrderDrivers").mockResolvedValue({ items: [] });
  });

  afterEach(() => {
    vi.clearAllMocks();
  });

  it("shows CSV Import button only to admin/dispatcher and hides it for driver", async () => {
    const { unmount } = renderOrdersWithRole("driver");
    await waitFor(() => expect(ordersApi.getOrders).toHaveBeenCalled());
    expect(
      screen.queryByRole("button", { name: /CSV Import/i }),
    ).not.toBeInTheDocument();
    unmount();

    renderOrdersWithRole("admin");
    await waitFor(() => expect(ordersApi.getOrders).toHaveBeenCalledTimes(2));
    expect(
      screen.getByRole("button", { name: /CSV Import/i }),
    ).toBeInTheDocument();
  });

  it("validates file selection, displays preview counts/errors/duplicates, confirms import, and refreshes list", async () => {
    const previewSpy = vi
      .spyOn(ordersApi, "previewOrdersCsv")
      .mockResolvedValueOnce({
        filename: "orders-batch.csv",
        checksum: "abc123checksum",
        total_rows: 3,
        valid_count: 1,
        invalid_count: 1,
        duplicate_count: 1,
        estimated_subtotal: "25.10",
        estimated_tax: "4.52",
        estimated_final_total: "29.62",
        currency_code: "INR",
        rows: [
          {
            row_number: 2,
            status: "valid",
            customer_name: "Asha Kulkarni",
            customer_phone: "+919876543210",
            category: "parcel",
            weight_kg: "8.00",
            distance_km: "12.40",
            subtotal: "25.10",
            final_total: "29.62",
            currency_code: "INR",
            errors: [],
          },
          {
            row_number: 3,
            status: "duplicate",
            customer_name: "Asha Kulkarni",
            customer_phone: "+919876543210",
            category: "parcel",
            weight_kg: "8.00",
            errors: ["Duplicate of Row 2 in this CSV file."],
            duplicate_of: "Row 2",
          },
          {
            row_number: 4,
            status: "invalid",
            customer_name: "X",
            customer_phone: "bad",
            category: "unknown",
            weight_kg: "0",
            errors: ["weight_kg: Input should be greater than or equal to 0.1"],
          },
        ],
      });

    let resolveConfirm;
    const confirmSpy = vi
      .spyOn(ordersApi, "confirmOrdersCsv")
      .mockImplementationOnce(
        () =>
          new Promise((resolve) => {
            resolveConfirm = resolve;
          }),
      );

    renderOrdersWithRole("dispatcher");
    await waitFor(() => expect(ordersApi.getOrders).toHaveBeenCalledTimes(1));

    // Apply a filter before opening CSV Import to verify filters stay intact on refresh
    fireEvent.change(screen.getByLabelText("Filter by status"), {
      target: { value: "pending" },
    });
    await waitFor(() => expect(ordersApi.getOrders).toHaveBeenCalledTimes(2));

    fireEvent.click(screen.getByRole("button", { name: /CSV Import/i }));
    const dialog = await screen.findByRole("dialog");

    // Reject non-CSV extension client-side
    const fileInput = within(dialog).getByLabelText(/Choose CSV file/i);
    const badFile = new File(["hello"], "bad.xlsx", {
      type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    });
    fireEvent.change(fileInput, { target: { files: [badFile] } });
    expect(
      await within(dialog).findByText(/Only \.csv files are accepted/i),
    ).toBeInTheDocument();

    // Accept valid CSV file
    const csvFile = new File(["customer_name\nAsha\n"], "orders-batch.csv", {
      type: "text/csv",
    });
    fireEvent.change(fileInput, { target: { files: [csvFile] } });
    expect(await within(dialog).findByText("orders-batch.csv")).toBeInTheDocument();

    fireEvent.click(
      within(dialog).getByRole("button", { name: /Preview Import/i }),
    );
    await waitFor(() => expect(previewSpy).toHaveBeenCalledWith(csvFile));

    // Preview summary & row rows rendered cleanly
    expect(await within(dialog).findByText("Row 2")).toBeInTheDocument();
    expect(within(dialog).getByText("Row 3")).toBeInTheDocument();
    expect(within(dialog).getByText("Row 4")).toBeInTheDocument();
    expect(
      within(dialog).getByText(/Duplicate of Row 2 in this CSV file/i),
    ).toBeInTheDocument();
    expect(
      within(dialog).getByText(/Input should be greater than or equal to 0\.1/i),
    ).toBeInTheDocument();
    expect(
      within(dialog).getAllByText("₹25.10").length,
    ).toBeGreaterThanOrEqual(2);
    expect(within(dialog).getByText("₹29.62")).toBeInTheDocument();

    // Confirm import enters processing state and blocks duplicate click
    const confirmBtn = within(dialog).getByRole("button", {
      name: /Confirm Import \(1\)/i,
    });
    fireEvent.click(confirmBtn);
    expect(confirmSpy).toHaveBeenCalledWith(csvFile, "abc123checksum");
    expect(
      within(dialog).getByRole("button", { name: /Importing Valid Orders/i }),
    ).toBeDisabled();

    resolveConfirm({
      filename: "orders-batch.csv",
      checksum: "abc123checksum",
      total_rows: 3,
      valid_count: 1,
      invalid_count: 1,
      duplicate_count: 1,
      imported_count: 1,
      failed_count: 1,
      skipped_duplicate_count: 1,
      currency_code: "INR",
      imported_orders: [{ id: "ord-99", number: "ORD-20261224-0099" }],
      row_results: [
        {
          row_number: 2,
          status: "imported",
          order_id: "ord-99",
          order_number: "ORD-20261224-0099",
          customer_name: "Asha Kulkarni",
          subtotal: "25.10",
          errors: [],
        },
        {
          row_number: 3,
          status: "duplicate",
          customer_name: "Asha Kulkarni",
          errors: ["Duplicate of Row 2 in this CSV file."],
        },
        {
          row_number: 4,
          status: "invalid",
          customer_name: "X",
          errors: ["weight_kg: Input should be greater than or equal to 0.1"],
        },
      ],
    });

    expect(
      await within(dialog).findByText(/CSV Import Processed/i),
    ).toBeInTheDocument();
    expect(within(dialog).getByText("ORD-20261224-0099")).toBeInTheDocument();

    // Orders listing refreshed while preserving status filter
    await waitFor(() => expect(ordersApi.getOrders).toHaveBeenCalledTimes(3));
    expect(ordersApi.getOrders).toHaveBeenLastCalledWith(
      expect.objectContaining({ status: "pending" }),
    );
    expect(
      await screen.findByText(/CSV import complete: 1 order created/i),
    ).toBeInTheDocument();
  });

  it("displays API error messages cleanly when preview fails", async () => {
    vi.spyOn(ordersApi, "previewOrdersCsv").mockRejectedValueOnce({
      response: {
        data: {
          error: { message: "Missing required CSV columns: weight_kg." },
        },
      },
    });

    renderOrdersWithRole("admin");
    await waitFor(() => expect(ordersApi.getOrders).toHaveBeenCalled());

    fireEvent.click(screen.getByRole("button", { name: /CSV Import/i }));
    const dialog = await screen.findByRole("dialog");

    const fileInput = within(dialog).getByLabelText(/Choose CSV file/i);
    const csvFile = new File(["customer_name\nAsha\n"], "missing.csv", {
      type: "text/csv",
    });
    fireEvent.change(fileInput, { target: { files: [csvFile] } });
    fireEvent.click(
      within(dialog).getByRole("button", { name: /Preview Import/i }),
    );

    expect(
      await within(dialog).findByText(
        "Missing required CSV columns: weight_kg.",
      ),
    ).toBeInTheDocument();
  });
});
