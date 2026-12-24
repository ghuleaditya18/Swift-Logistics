# Swift Logistics â€“ OMS: Sidebar & Dashboard Refinement Report

**Project:** Swift Logistics â€“ Order Management System (OMS)
**Branch:** `swift-oms`
**Date:** December 24, 2026

---

## 1. Issues Identified

1. **Visible Sidebar Scrollbar:** `.sidebar__nav` rendered a visible scrollbar track/thumb along the right boundary of the sidebar in Windows Chromium/Edge when navigation height exceeded the viewport.
2. **Fixed Desktop Sidebar Width:** Expanded desktop sidebar width was fixed at `260px` without user-adjustable width or persistence.
3. **Redundant / Technical Dashboard Copy:** Dashboard displayed an unnecessary `ADMIN WORKSPACE` eyebrow above `"Welcome to Swift Logistics"`, used overly technical activity wording (`"Latest persisted actions from the PostgreSQL audit log."`), and had verbose shortcut descriptions.
4. **Excessive Card Header Whitespace:** Dashboard shortcut cards (`Users Management`, `System Settings`, `Audit Log`, and Dispatcher modules) stacked oversized icon wrappers vertically above `<h3>` headings inside tall card paddings, creating unnecessary vertical dead space above card titles.

---

## 2. Changes Implemented & Files Modified

- **Sidebar Scrollbar Hiding ([layout.css](file:///d:/Digitos/Project/Swift-Logistics/frontend/src/components/layout/layout.css)):**
  - Updated `.sidebar__nav` to keep `overflow-y: auto; overflow-x: hidden;` while hiding only the sidebar scrollbar visually via `scrollbar-width: none`, `-ms-overflow-style: none`, and `.sidebar__nav::-webkit-scrollbar { display: none; width: 0; height: 0; }`.
  - Preserved mouse wheel, trackpad, and touch scrolling without touching table or page scrollbars elsewhere.
- **Draggable Sidebar Width Resizer ([AppLayout.jsx](file:///d:/Digitos/Project/Swift-Logistics/frontend/src/components/layout/AppLayout.jsx), [Sidebar.jsx](file:///d:/Digitos/Project/Swift-Logistics/frontend/src/components/layout/Sidebar.jsx), [layout.css](file:///d:/Digitos/Project/Swift-Logistics/frontend/src/components/layout/layout.css)):**
  - Controlled sidebar width via CSS custom property `--sidebar-width` (`default: 260px`, clamped `[220px, 360px]` and capped cleanly on narrower desktop viewports).
  - Added an accessible `role="separator"` (`aria-orientation="vertical"`, `aria-valuemin={220}`, `aria-valuemax={360}`, `aria-valuenow`) resize handle on the right edge of expanded desktop sidebars supporting Pointer drag (mouse/touch/trackpad), `ArrowLeft` / `ArrowRight` / `Home` / `End` keyboard resizing, subtle hover/focus accent grip, and `.sidebar--resizing` transition suppression to prevent flicker.
  - Persisted width in `localStorage` under `"swift-sidebar-width"` with safe parsing/clamping on reload, and kept mobile/portrait tablet `< 1024px` drawer (`260px`) intact with `.sidebar__resizer` hidden.
- **Header Manual Cleanup Preserved ([Header.jsx](file:///d:/Digitos/Project/Swift-Logistics/frontend/src/components/layout/Header.jsx)):**
  - Preserved the user's manual breadcrumb removal (`Swift Logistics / ...`) and removed the unused destructured `breadcrumb` prop to satisfy ESLint without restoring removed markup.
- **Dashboard Content & Card Spacing Refinements ([Dashboard.jsx](file:///d:/Digitos/Project/Swift-Logistics/frontend/src/pages/dashboard/Dashboard.jsx), [common.css](file:///d:/Digitos/Project/Swift-Logistics/frontend/src/components/common/common.css)):**
  - Removed the `ADMIN WORKSPACE` eyebrow above `"Welcome to Swift Logistics"` and added a concise operational subtitle.
  - Replaced `"Latest persisted actions from the PostgreSQL audit log."` with `"Recent activities recorded in the system."` and tightened shortcut descriptions and dispatcher queue copy.
  - Compacted shortcut card headers into a single horizontal `items-center` icon + title row (`32px` icon chip beside `<h3>`) with content-driven `p-4` card padding, and trimmed `.summary-card` vertical padding (`12px 16px`, `36px` icon container).
- **Automated Tests Added:**
  - [SidebarResize.test.jsx](file:///d:/Digitos/Project/Swift-Logistics/frontend/src/components/layout/SidebarResize.test.jsx)
  - [Dashboard.test.jsx](file:///d:/Digitos/Project/Swift-Logistics/frontend/src/pages/dashboard/Dashboard.test.jsx)

---

## 3. Live Verification & Responsive Results

Verified against the rebuilt production frontend container (`http://localhost:8080`) in headless Microsoft Edge:
- **Sidebar Scrollbar:** Computed `overflowY: "auto"`, `scrollbarWidth: "none"`, `navScrollable: true` at `1366 Ã— 640`, and programmatic scroll verified (`scrollWorked: true`) with zero visible scrollbar track/thumb (`after-sidebar-hidden-scrollbar.png`).
- **Sidebar Width Resizer & Persistence:**
  - Default width: `260px` (`after-sidebar-default-width.png`)
  - Pointer drag left to `180px` clamped cleanly to **`220px`** (`after-sidebar-min-width.png`)
  - Pointer drag right to `420px` clamped cleanly to **`360px`**, persisted to `localStorage`, and restored **`360px`** after full page reload (`after-sidebar-max-width.png`)
- **Responsive Viewports (Light Mode, `overflowX: false` on every resolution):**
  - `1920 Ã— 1080`: `scrollW=1920, clientW=1920`
  - `1366 Ã— 768`: `scrollW=1366, clientW=1366` ([after-dashboard-refined-desktop.png](file:///d:/Digitos/Project/Swift-Logistics/docs/ui-ux-evidence/after-dashboard-refined-desktop.png))
  - `1024 Ã— 768`: `scrollW=1024, clientW=1024`
  - `768 Ã— 1024`: `scrollW=768, clientW=768`
  - `390 Ã— 844`: `scrollW=390, clientW=390` ([after-dashboard-refined-mobile.png](file:///d:/Digitos/Project/Swift-Logistics/docs/ui-ux-evidence/after-dashboard-refined-mobile.png))
  - `360 Ã— 800`: `scrollW=360, clientW=360`
- **Dark Mode:** Verified cleanly on Dashboard (`theme="dark"`, `overflowX=false`, [after-dashboard-refined-desktop-dark.png](file:///d:/Digitos/Project/Swift-Logistics/docs/ui-ux-evidence/after-dashboard-refined-desktop-dark.png)).

---

## 4. Test & Build Results

- **Frontend ESLint (`npm run lint`):** **Passed** (`0` errors, `0` warnings)
- **Frontend Vitest (`npm test -- --run`):** **12 test files passed, 28 tests passed, 0 failed** (`23.77s`)
- **Frontend Build (`npm run build`):** **Passed** (`2,366` modules transformed in `1.20s` in Docker / `2.64s` local)
- **Docker Container (`docker compose up -d --build frontend`):** Rebuilt & running (`http://localhost:8080`), preserving existing backend and PostgreSQL data intact.

---

## 5. Remaining Limitations

- All changes remain uncommitted on branch `swift-oms` per repository safety guidelines.
- Desktop sidebar width resizing applies at desktop/landscape widths (`>= 1024px`); below `1024px`, the responsive slide-in drawer retains its fixed `260px` width to prevent horizontal overflow on tablets and phones.
