# Swift Logistics – OMS: Application-Wide UI/UX Audit Report

**Project:** Swift Logistics – Order Management System (OMS)
**Branch:** `swift-oms`
**Audit Date:** December 24, 2026
**Scope:** Complete Frontend Audit & Standardization (Layout, Light/Dark/System Theme, Login, Dashboard, Orders, New Order, Users, Drivers, Settings, Audit Log, Shared Components)

---

## 1. Issues Identified During Initial Audit

| Module | Issue Identified | Current Behaviour | Recommended Improvement | Priority |
| :--- | :--- | :--- | :--- | :--- |
| **Global Theme** | Missing Light / Dark / System appearance mode support | `:root` in `index.css` only defines light-mode variables (`#FFFFFF`, `#F5F7FC`, `#111A33`), and CSS/Tailwind classes hardcode `#ffffff`, `#111a33`, `bg-white`, `border-slate-200`. No theme switcher existed. | Implement `ThemeProvider` (`light` / `dark` / `system` with `localStorage` persistence and `prefers-color-scheme` sync), semantic CSS variables in `index.css`, and a Header + Login theme switcher. | **Critical** |
| **Global Layout & Headings** | Duplicate page titles between sticky Header and page body | Header displayed `<h1>` (`Orders`, `Drivers`, `Settings`, `Users Management`), while `Orders.jsx`, `Drivers.jsx`, and `Settings.jsx` rendered duplicate headings directly underneath. | Let `Header` own the single `<h1>` page title (`Users` matching Sidebar), and standardize page top bars using `.page-toolbar` (subtitle + actions). | **Critical** |
| **Orders** | Missing `Not pinned` fallback in `OrderEditDialog.jsx` | When pickup or drop coordinates were `null`, `OrderEditDialog.jsx` rendered `Number(form.pickup_lat \|\| 0).toFixed(4)` → `(0.0000, 0.0000)`. | Render `"Not pinned"` via `formatCoordSummary()` when `lat == null \|\| lng == null`. | **Critical** |
| **Orders** | Ambiguous `Price` column header in Orders table | Column header said `Price` while rendering `order.total` (pre-tax subtotal). | Rename column header to `Subtotal (Pre-tax)` with explanatory tooltip, preserving existing pricing calculations. | **Critical** |
| **Orders** | Duplicate `History` menu item for Cancelled orders | `OrderRowActions.jsx` rendered a History icon button on every row *and* added a second `History` item inside the `⋮` dropdown for `cancelled` orders. | Remove the redundant `History` menu item from the `⋮` dropdown so History is accessed consistently via the dedicated History icon button. | **Critical** |
| **Orders** | Missing Select All control on tablet/mobile card views | `Orders.jsx` had `Select all orders on this page` only in the desktop table header (`>= 1024px`). | Add a synced `Select all on page` / `Deselect all on page` bar above the `< 1024px` card grid with indeterminate state support. | **High** |
| **Orders** | Edit conflict (`409`) error recovery UX | `OrderEditDialog.jsx` displayed a generic inline error on `409 Conflict`, requiring manual modal close and table refresh. | Render a dedicated `Update Conflict Detected` banner with a one-click `Close & Refresh` recovery button. | **High** |
| **Users** | Confusing `Available` / `Not Available` terminology for User Account Status | `Users.jsx` mixed `Active`/`Inactive` badges with `Mark Not Available`/`Mark Available` tooltips and `Mark User Not Available?` dialogs, colliding with Driver dispatch availability. | Standardize User account status terminology to `Active`/`Inactive` and actions to `Activate User` / `Deactivate User` (`Activate User?` / `Deactivate User?`). | **Critical** |
| **Global Layout** | Inconsistent page padding, toolbar spacing, and dead CSS | Pages used varying paddings (`px-4 py-4 lg:px-7 lg:py-5`, `px-4 py-3`, `16px 24px 20px`, `20px 24px 24px`), plus unused `.dashboard-page` CSS. | Introduce shared `.page-shell`, `.page-toolbar`, `.filter-card`, `.filter-control`, and `.surface-card` primitives in `common.css`. | **High** |
| **Dashboard / Users / Drivers / Audit Log** | Inconsistent KPI / Summary card design | `Dashboard`, `Users`, and `Drivers` placed icon on the right with title above value; `AuditLog` placed a circle icon on the left with value above title. | Replace per-page card components with unified `SummaryCard.jsx` (`tone` variants, tabular figures, dark-mode support). | **High** |
| **Users / Drivers / Audit Log / Orders** | Inconsistent filter toolbars & truncated Audit Log search | `Users` lacked a filter card wrapper; `Drivers` used `h-9` on mobile (`< 40px`); `AuditLog` squeezed 6 controls on one row at `1366px`, truncating the search placeholder. | Wrap all filters in `.filter-card`, enforce `40px` mobile / `38px` desktop heights (`.filter-control` + `.filter-control--search`), and break `AuditLog` filters cleanly below `1536px`. | **High** |
| **Users / Drivers / Audit Log / Orders** | Inconsistent pagination bars | Four separate pagination implementations with varying button heights (`28px`–`32px`), missing `aria-current="page"` in `Drivers`, and inconsistent wording. | Standardize all table footers on shared `PaginationBar.jsx`. | **High** |
| **Dialogs** | Inconsistent dialog footer wrappers & mobile stacking | Callers wrapped footer buttons in ad-hoc `<div>`s with differing gaps and inconsistent mobile full-width stacking. | Standardize `.dialog__footer` mobile `column-reverse` stacking in `common.css` so callers pass buttons directly. | **High** |
| **Header** | Dead Notifications bell button for non-Admin roles | Bell icon rendered for Dispatchers and Drivers with a no-op `onClick`. | Render Notifications bell only for `admin` (matching `/notifications` route access). | **Medium** |
| **Users** | Duplicate email display when `full_name` is null | `User` column repeated `row.email` right next to the `Email` column. | Show muted `Name not set` in `User` column while keeping `Email` in its dedicated column. | **Medium** |
| **Drivers** | Misaligned row action buttons (`36px` vs `32px`) | `Verify`/`Unverify` `Button` (`36px`) sat taller than the `32px` `Pencil` icon button. | Align both to `32px` (`h-8`) with consistent `rounded-lg` border and `Edit Driver` tooltip. | **Medium** |
| **Orders / New Order** | Duplicate `formatMoney` helper, duplicate `Locate Me` button, & inconsistent email label | `NewOrder.jsx` reimplemented `formatMoney` instead of `formatCurrency`, rendered both `Use My Current Location` and `Locate Me`, and `OrderEditDialog.jsx` omitted `(Optional)` on `Customer Email`. | Reuse `formatCurrency`, omit duplicate `Locate Me` in `NewOrder.jsx`, and standardize `Customer Email (Optional)`. | **Medium** |
| **Login** | Hardcoded light surfaces without theme support | `Login.jsx` used hardcoded `bg-white` and light SVG fills. | Connect `Login.jsx` to semantic theme tokens and add a compact top-right Light/Dark toggle. | **Medium** |

---

## 2. Issues Corrected

All **18** identified audit items across Critical, High, and Medium priorities were implemented and verified:
- Light / Dark / System appearance mode (`ThemeContext.jsx`, `themeUtils.js`, `index.css`, `Header.jsx`, `Login.jsx`).
- Single non-duplicated page titles in `Header` + `AppLayout.jsx` + `.page-toolbar`.
- All 5 Orders-specific fixes (`OrderRowActions.jsx`, `OrderEditDialog.jsx` `Not pinned` & `409` conflict recovery, `Orders.jsx` `Subtotal (Pre-tax)` & `< 1024px` `Select all on page`).
- Unified `SummaryCard.jsx`, `PaginationBar.jsx`, `.page-shell`, `.filter-card`, `.filter-control`, and `.dialog__footer` across `Dashboard`, `Orders`, `NewOrder`, `Users`, `Drivers`, `Settings`, and `AuditLog`.
- Standardized User (`Active`/`Inactive`, `Activate User`/`Deactivate User`) vs Driver (`Available`/`Busy`/`Offline`, `Verified`/`Unverified`) terminology.

---

## 3. Shared Components Standardized

- [common.css](file:///d:/Digitos/Project/Swift-Logistics/frontend/src/components/common/common.css): Added `.page-shell`, `.page-toolbar`, `.filter-card`, `.filter-control`, `.filter-control--search`, `.surface-card`, `.summary-grid`, `.summary-card` (Light + Dark tones), `.table-pagination`, `.table-page-btn`, semantic `.dialog` & `.form-control` & `.app-button` tokens, and mobile `.dialog__footer` stacking.
- [SummaryCard.jsx](file:///d:/Digitos/Project/Swift-Logistics/frontend/src/components/common/SummaryCard.jsx): Unified KPI / summary card component across Dashboard, Users, Drivers, and Audit Log.
- [PaginationBar.jsx](file:///d:/Digitos/Project/Swift-Logistics/frontend/src/components/common/PaginationBar.jsx): Unified pagination bar with consistent `Showing X–Y of Z <items>`, `aria-current="page"`, optional `Rows per page`, and `>= 34px` mobile touch targets.
- [Header.jsx](file:///d:/Digitos/Project/Swift-Logistics/frontend/src/components/layout/Header.jsx) & [AppLayout.jsx](file:///d:/Digitos/Project/Swift-Logistics/frontend/src/components/layout/AppLayout.jsx): Theme quick-toggle + `Light` / `Dark` / `System` selector in Account Menu, role-gated Notifications bell, and consistent `Users` page title.
- [ThemeContext.jsx](file:///d:/Digitos/Project/Swift-Logistics/frontend/src/context/ThemeContext.jsx) & [themeUtils.js](file:///d:/Digitos/Project/Swift-Logistics/frontend/src/context/themeUtils.js): Theme state management and `prefers-color-scheme` listener.

---

## 4. Naming Convention Changes

| Context | Before | After (Standardized) |
| :--- | :--- | :--- |
| Header Title (`/users`) | `Users Management` | `Users` (matches Sidebar & Breadcrumb) |
| Orders Table Column | `Price` | `Subtotal (Pre-tax)` |
| Order Edit Dialog Title | `Edit Pending Order` | `Edit Order` |
| Order Edit Email Field | `Customer Email` | `Customer Email (Optional)` |
| Order Edit Unpinned Coords | `(0.0000, 0.0000)` | `Not pinned` |
| User Account Actions | `Mark Available` / `Mark Not Available` | `Activate User` / `Deactivate User` |
| User Confirmation Dialog | `Mark User Not Available?` / `Mark User Available?` | `Deactivate User?` / `Activate User?` |
| User Edit Status Select | `Active (Available)` / `Inactive (Not Available)` | `Active` / `Inactive` |
| User Driver Section | `Licence No.` / `Vehicle No.` | `Licence Number` / `Vehicle Number` |
| Drivers Table Column | `Licence No.` | `Licence Number` |
| Drivers Status Filter | `All Status` (in Users) vs `All Statuses` | `All Statuses` everywhere |

---

## 5. Duplicate or Irrelevant UI Elements Removed

1. Removed duplicate `<h2>Orders</h2>` (`Orders.jsx`), duplicate `<h1>Drivers</h1>` (`Drivers.jsx`), and duplicate `<h1>System Settings</h1>` (`Settings.jsx`) beneath the Header `<h1>`.
2. Removed duplicate `"History"` item from the `cancelled` order `⋮` More menu in `OrderRowActions.jsx`.
3. Removed duplicate `Locate Me` button inside the map toolbar on `NewOrder.jsx` (where `Use My Current Location` already sits directly above Pickup Address).
4. Removed duplicate `formatMoney` helper in `NewOrder.jsx` in favor of shared `formatCurrency`.
5. Removed duplicate email rendering in `Users.jsx` `User` column when `full_name` is null (displays `Name not set`, while `Email` column shows the email).
6. Removed dead Notifications bell interaction for Dispatcher/Driver roles in `Header.jsx`.
7. Removed unused `.dashboard-page` rule from `layout.css` and redundant `.dialog__footer` wrapper `<div>`s in `Users.jsx`, `Drivers.jsx`, `Settings.jsx`, and `AuditLog.jsx`.

---

## 6. Spacing and Alignment Improvements

- Unified page container padding across all modules (`20px 28px 24px` desktop, `16px 18px 20px` tablet, `12px 14px 18px` mobile; `16px` section gap).
- Wrapped `Users.jsx` filters in `.filter-card` matching `Orders`, `Drivers`, and `AuditLog`.
- Added `.filter-control--search` (`padding-left: 34px`) so leading search icons never overlap placeholder text.
- Separated `AuditLog` search bar from the 4 dropdowns below `2xl` (`1536px`) so the search placeholder never truncates at `1366×768`.
- Adjusted `Orders.css` `1024px–1440px` column widths and cell padding so all 9 columns (including `⋮` More menu) fit cleanly at `1366×768` without clipping.
- Aligned `Drivers.jsx` `Verify`/`Unverify` button and `Edit` icon button to uniform `32px` height.

---

## 7. Module-Wise Improvements

- **Layout & Theme**: `ThemeProvider`, Light/Dark/System tokens in `index.css`, quick toggle + segmented switcher in `Header.jsx`, aligned `AppLayout.jsx` title.
- **Login**: Theme-aware surfaces/inputs and top-right Light/Dark switcher.
- **Dashboard**: Uses `.page-shell`, `.page-toolbar`, and shared `SummaryCard` (`tone` tokens).
- **Orders & New Order**: Single `.page-toolbar`, `Subtotal (Pre-tax)` header, `< 1024px` `Select all on page` bar, clean `Not pinned` coordinates, `Update Conflict Detected` `409` recovery banner, removed duplicate `History` menu item and duplicate `Locate Me` / `formatMoney`.
- **Users & Drivers**: Unified `.filter-card`, `SummaryCard`, `PaginationBar`, clear `Active`/`Inactive` vs `Available`/`Busy`/`Offline` terminology, aligned row actions.
- **Settings**: Removed duplicate `<h1>`, moved `Read-Only`/`Edit Mode` pill into `.page-toolbar`, converted `Settings.css` to semantic theme tokens.
- **Audit Log**: Unified `SummaryCard` (matching Dashboard/Users/Drivers), non-truncating filter bar, unified `PaginationBar`, theme-aware `Activity Details` modal.

---

## 8. Responsive Improvements

Tested in headless Microsoft Edge across `1920×1080`, `1366×768`, `1024×768`, `768×1024`, `390×844`, and `360×800` with **`overflowX: false`** (`scrollWidth === clientWidth`) on every viewport:
- Added `< 1024px` `Select all on page` bar for Orders card view.
- Enforced `>= 40px` mobile touch targets on `.filter-control` and `.app-button--small` / `--medium`.
- Standardized `.dialog__footer` to stack `column-reverse` with full-width buttons on `<= 600px` viewports.
- Retained existing responsive table/card switching cleanly (note: at `1024×768` with expanded 260px sidebar, the 9-column Orders table scrolls smoothly inside `.data-table-scroll` without causing page-level horizontal overflow).

---

## 9. Accessibility Improvements

- Added `aria-current="page"` consistently across all module pagination bars via `PaginationBar.jsx` (previously missing in `Drivers.jsx`).
- Added `aria-pressed` on `Appearance mode` buttons in `Header.jsx` and descriptive `aria-label` on theme toggle buttons.
- Added `title="Edit Driver"` tooltip/label on `Drivers.jsx` edit icon button and `title` tooltip on `Subtotal (Pre-tax)`.
- Maintained visible `:focus-visible` outlines, keyboard Escape handling, and ARIA `role="alert"` / `role="status"` announcements.

---

## 10. Before-and-After Screenshot Evidence

Captured under `docs/ui-ux-evidence/`:
- **Before (Baseline Light Mode):** `before-login-desktop.png`, `before-dashboard-desktop.png`, `before-orders-desktop.png`, `before-orders-tablet.png`, `before-orders-mobile.png`, `before-new-order-desktop.png`, `before-users-desktop.png`, `before-drivers-desktop.png`, `before-settings-desktop.png`, `before-audit-log-desktop.png`.
- **After (Light Mode — All Modules & 6 Viewports):** `after-login-desktop.png`, `after-dashboard-desktop.png`, `after-orders-large-desktop.png` (`1920×1080`), `after-orders-desktop.png` (`1366×768`), `after-orders-small-desktop.png` (`1024×768`), `after-orders-tablet.png` (`768×1024`), `after-orders-mobile.png` (`390×844`), `after-orders-small-mobile.png` (`360×800`), `after-new-order-desktop.png`, `after-users-desktop.png`, `after-drivers-desktop.png`, `after-settings-desktop.png`, `after-audit-log-desktop.png`.
- **After (Dark Mode):** `after-dashboard-desktop-dark.png`, `after-orders-desktop-dark.png`, `after-settings-desktop-dark.png`.

---

## 11. Test Results

- **Frontend ESLint (`npm run lint`):** Passed (`0` errors, `0` warnings).
- **Frontend Vitest (`npm test -- --run`):** **8 test files passed, 18 tests passed, 0 failed, 0 skipped**.
- **Frontend Production Build (`npm run build`):** Passed (`2363 modules transformed`, built in `2.47s`).
- **Backend Ruff (`python -m ruff check app tests`):** Passed (`All checks passed!`).
- **Backend Pytest (`python -m pytest -v`):** **45 passed, 0 failed, 0 skipped**.

---

## 12. Remaining Issues / Out-of-Scope Notes

- **Unimplemented Milestone 2 Features (Separate Upcoming Tasks):** `Order Details` view (`OR-4` `GET /orders/{id}` + UI) and `CSV Import` (`OR-6`) remain out of scope for this UI/UX pass as planned.
- **Placeholder Routes:** `/live-map`, `/invoices`, `/reports`, `/notifications`, `/job-history`, and `/location` still render `ModulePlaceholder` pending Milestones 3–5.
- **Docker Container Rebuild:** Running Docker containers (`swift-logistics-frontend` on `:8080`) should be rebuilt (`docker compose up -d --build`) when ready to serve the updated production bundle via Nginx.
