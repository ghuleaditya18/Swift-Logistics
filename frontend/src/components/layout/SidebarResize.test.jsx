import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen, fireEvent, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";

import AppLayout from "./AppLayout";
import { AuthContext } from "../../context/useAuth";
import { ThemeProvider } from "../../context/ThemeContext";

function renderAppLayout(role = "admin", initialPath = "/dashboard") {
  return render(
    <ThemeProvider>
      <AuthContext.Provider
        value={{
          user: {
            id: "u-1",
            full_name: "Aarav Deshmukh",
            email: "admin@swiftlogistics.com",
            role,
          },
          role,
          isAuthenticated: true,
          loading: false,
          logout: vi.fn(),
        }}
      >
        <MemoryRouter initialEntries={[initialPath]}>
          <Routes>
            <Route element={<AppLayout />}>
              <Route path="/dashboard" element={<div>Dashboard Content</div>} />
              <Route path="/users" element={<div>Users Content</div>} />
              <Route path="/settings" element={<div>Settings Content</div>} />
              <Route path="/audit-log" element={<div>Audit Log Content</div>} />
              <Route path="/orders/new" element={<div>New Order Content</div>} />
              <Route path="/orders/:id" element={<div>Order Details Content</div>} />
            </Route>
          </Routes>
        </MemoryRouter>
      </AuthContext.Provider>
    </ThemeProvider>,
  );
}

describe("Sidebar Width Resizing & Persistence", () => {
  beforeEach(() => {
    localStorage.clear();
    Object.defineProperty(window, "innerWidth", {
      writable: true,
      configurable: true,
      value: 1366,
    });
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("uses 260px default width and validates/clamps saved localStorage widths", () => {
    const { container, unmount } = renderAppLayout();
    expect(container.querySelector(".app-layout")?.style.getPropertyValue("--sidebar-width")).toBe("260px");
    unmount();

    localStorage.setItem("swift-sidebar-width", "310");
    const r2 = renderAppLayout();
    expect(r2.container.querySelector(".app-layout")?.style.getPropertyValue("--sidebar-width")).toBe("310px");
    r2.unmount();

    localStorage.setItem("swift-sidebar-width", "120");
    const r3 = renderAppLayout();
    expect(r3.container.querySelector(".app-layout")?.style.getPropertyValue("--sidebar-width")).toBe("220px");
    r3.unmount();

    localStorage.setItem("swift-sidebar-width", "640");
    const r4 = renderAppLayout();
    expect(r4.container.querySelector(".app-layout")?.style.getPropertyValue("--sidebar-width")).toBe("360px");
    r4.unmount();

    localStorage.setItem("swift-sidebar-width", "not-a-number");
    const r5 = renderAppLayout();
    expect(r5.container.querySelector(".app-layout")?.style.getPropertyValue("--sidebar-width")).toBe("260px");
    r5.unmount();
  });

  it("supports pointer dragging, keyboard arrows/Home/End, and hides resizer when collapsed", () => {
    const { container } = renderAppLayout();
    const resizer = screen.getByRole("separator", { name: /Resize sidebar/i });
    const layoutEl = container.querySelector(".app-layout");

    expect(resizer).toHaveAttribute("aria-valuemin", "220");
    expect(resizer).toHaveAttribute("aria-valuemax", "360");
    expect(resizer).toHaveAttribute("aria-valuenow", "260");

    // Pointer drag +40px -> 300px
    fireEvent.pointerDown(resizer, { clientX: 260, button: 0, pointerType: "mouse" });
    fireEvent.pointerMove(window, { clientX: 300 });
    fireEvent.pointerUp(window, { clientX: 300 });

    expect(layoutEl.style.getPropertyValue("--sidebar-width")).toBe("300px");
    expect(localStorage.getItem("swift-sidebar-width")).toBe("300");

    // Keyboard Home / End / Arrows
    fireEvent.keyDown(resizer, { key: "Home" });
    expect(layoutEl.style.getPropertyValue("--sidebar-width")).toBe("220px");

    fireEvent.keyDown(resizer, { key: "ArrowRight" });
    expect(layoutEl.style.getPropertyValue("--sidebar-width")).toBe("232px");

    fireEvent.keyDown(resizer, { key: "End" });
    expect(layoutEl.style.getPropertyValue("--sidebar-width")).toBe("360px");

    // Collapsing hides resizer and centers the collapsed brand logo container
    fireEvent.click(screen.getByRole("button", { name: /Collapse sidebar/i }));
    expect(
      screen.queryByRole("separator", { name: /Resize sidebar/i }),
    ).not.toBeInTheDocument();
    expect(container.querySelector(".sidebar__brand")).toHaveClass(
      "justify-center",
    );
  });

  it("removes Logout from the sidebar and avoids duplicating sidebar module names in the page header", () => {
    const { container, unmount } = renderAppLayout("admin", "/dashboard");
    const sidebar = container.querySelector("aside.sidebar");
    const header = container.querySelector("header.app-header");

    expect(
      within(sidebar).queryByRole("button", { name: /Logout/i }),
    ).not.toBeInTheDocument();
    expect(within(header).queryByRole("heading", { level: 1 })).not.toBeInTheDocument();
    unmount();

    for (const path of ["/users", "/settings", "/audit-log", "/orders/new"]) {
      const r = renderAppLayout("admin", path);
      const h = r.container.querySelector("header.app-header");
      expect(within(h).queryByRole("heading", { level: 1 })).not.toBeInTheDocument();
      r.unmount();
    }

    const detailRender = renderAppLayout("admin", "/orders/ord-1");
    const detailHeader = detailRender.container.querySelector("header.app-header");
    expect(
      within(detailHeader).getByRole("heading", { level: 1, name: "Order Details" }),
    ).toBeInTheDocument();
    detailRender.unmount();
  });
});
