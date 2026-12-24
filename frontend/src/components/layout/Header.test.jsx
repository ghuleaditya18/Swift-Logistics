import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";

import Header from "./Header";
import { ThemeProvider } from "../../context/ThemeContext";
import { THEME_STORAGE_KEY } from "../../context/themeUtils";

describe("Header Theme Switcher (Light / Dark / System)", () => {
  beforeEach(() => {
    localStorage.clear();
    document.documentElement.removeAttribute("data-theme");
    Object.defineProperty(window, "matchMedia", {
      writable: true,
      value: vi.fn().mockImplementation((query) => ({
        matches: false,
        media: query,
        addEventListener: vi.fn(),
        removeEventListener: vi.fn(),
      })),
    });
  });

  it("switches between light, dark, and system appearance modes and persists preference", () => {
    render(
      <ThemeProvider>
        <MemoryRouter>
          <Header
            title="Orders"
            breadcrumb="Orders"
            userFullName="Aarav Deshmukh"
            userEmail="admin@swiftlogistics.com"
            role="admin"
          />
        </MemoryRouter>
      </ThemeProvider>,
    );

    expect(document.documentElement).toHaveAttribute("data-theme", "light");

    // Quick toggle in header switches to dark mode
    fireEvent.click(screen.getByRole("button", { name: /Switch to dark mode/i }));
    expect(document.documentElement).toHaveAttribute("data-theme", "dark");
    expect(localStorage.getItem(THEME_STORAGE_KEY)).toBe("dark");

    // Account menu exposes Light / Dark / System controls
    fireEvent.click(
      screen.getByRole("button", { name: /Account menu for admin@swiftlogistics\.com/i }),
    );
    fireEvent.click(screen.getByRole("button", { name: /^System$/i }));
    expect(localStorage.getItem(THEME_STORAGE_KEY)).toBe("system");
    expect(document.documentElement).toHaveAttribute("data-theme", "light");

    fireEvent.click(screen.getByRole("button", { name: /^Light$/i }));
    expect(localStorage.getItem(THEME_STORAGE_KEY)).toBe("light");
  });
});
