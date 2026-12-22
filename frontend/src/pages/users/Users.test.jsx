import { describe, it, expect, vi, beforeEach } from "vitest";
import {
  render,
  screen,
  fireEvent,
  waitFor,
  within,
} from "@testing-library/react";

import Users from "./Users";
import * as usersApi from "../../api/users";

describe("Users Management - Full Name Identity", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.spyOn(usersApi, "getUsers").mockResolvedValue({
      items: [
        {
          id: "u-1",
          full_name: "Aditya Ghule",
          email: "aditya@swiftlogistics.com",
          role: "admin",
          is_active: true,
          created_at: "2026-12-20T09:00:00Z",
          driver_details: null,
        },
        {
          id: "u-2",
          full_name: null,
          email: "legacy-disp@swiftlogistics.com",
          role: "dispatcher",
          is_active: true,
          created_at: "2026-12-19T09:00:00Z",
          driver_details: null,
        },
      ],
      total: 2,
      page: 1,
      page_size: 10,
      summary: { total_users: 2, admins: 1, dispatchers: 1, drivers: 0 },
    });
  });

  it("displays Full Name with email and falls back cleanly for unnamed historical users", async () => {
    render(<Users />);

    expect(await screen.findAllByText("Aditya Ghule")).not.toHaveLength(0);
    expect(
      screen.getAllByText("aditya@swiftlogistics.com").length,
    ).toBeGreaterThanOrEqual(1);
    expect(
      screen.getAllByText("legacy-disp@swiftlogistics.com").length,
    ).toBeGreaterThanOrEqual(1);
  });

  it("requires Full Name when creating a user and submits updates on edit", async () => {
    const createSpy = vi.spyOn(usersApi, "createUser").mockResolvedValue({
      id: "u-3",
      full_name: "Rahul Sharma",
      email: "rahul@swiftlogistics.com",
      role: "dispatcher",
      is_active: true,
      created_at: "2026-12-22T09:00:00Z",
    });
    const updateSpy = vi.spyOn(usersApi, "updateUser").mockResolvedValue({
      id: "u-1",
      full_name: "Aditya R. Ghule",
      email: "aditya@swiftlogistics.com",
      role: "admin",
      is_active: true,
      created_at: "2026-12-20T09:00:00Z",
    });

    render(<Users />);
    await screen.findAllByText("Aditya Ghule");

    // Add User validates mandatory Full Name
    fireEvent.click(screen.getByRole("button", { name: /Add User/i }));
    const dialog = await screen.findByRole("dialog");

    fireEvent.change(within(dialog).getByLabelText(/Email/i), {
      target: { value: "rahul@swiftlogistics.com" },
    });
    fireEvent.change(within(dialog).getByLabelText(/^Role/i), {
      target: { value: "dispatcher" },
    });
    fireEvent.change(within(dialog).getByLabelText(/^Password/i), {
      target: { value: "StrongPassword123!" },
    });

    fireEvent.click(within(dialog).getByRole("button", { name: /Create User/i }));
    expect(
      await within(dialog).findByText(/Full name is required\./i),
    ).toBeInTheDocument();
    expect(createSpy).not.toHaveBeenCalled();

    fireEvent.change(within(dialog).getByLabelText(/Full Name/i), {
      target: { value: "  Rahul Sharma  " },
    });
    fireEvent.click(within(dialog).getByRole("button", { name: /Create User/i }));

    await waitFor(() => {
      expect(createSpy).toHaveBeenCalledWith(
        expect.objectContaining({
          full_name: "Rahul Sharma",
          email: "rahul@swiftlogistics.com",
          role: "dispatcher",
        }),
      );
    });

    // Edit existing user updates Full Name
    await screen.findByText(/User created successfully\./i);
    const editButtons = await screen.findAllByRole("button", { name: "Edit" });
    fireEvent.click(editButtons[0]);
    const editDialog = await screen.findByRole("dialog");
    const nameInput = within(editDialog).getByLabelText(/Full Name/i);
    expect(nameInput).toHaveValue("Aditya Ghule");
    fireEvent.change(nameInput, { target: { value: "Aditya R. Ghule" } });
    fireEvent.click(
      within(editDialog).getByRole("button", { name: /Save Changes/i }),
    );

    await waitFor(() => {
      expect(updateSpy).toHaveBeenCalledWith(
        "u-1",
        expect.objectContaining({ full_name: "Aditya R. Ghule" }),
      );
    });
  });
});
