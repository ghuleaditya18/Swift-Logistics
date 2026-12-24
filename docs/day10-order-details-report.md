# Swift Logistics – OMS: Day 10 Completion Report (OR-4)

**Feature:** Order Details, Pending-Order Editing & Mandatory Optimistic Concurrency Conflict Recovery
**Branch:** `swift-oms`
**Date:** December 24, 2026

---

## 1. Implemented Functionality

- **Order Details Backend API (`GET /api/v1/orders/{order_id}`):**
  - Single joined PostgreSQL query fetching `Order`, assigned `Driver` & `User`, `archived_by` `User`, `Invoice`, `Proof`, and chronological `OrderEvent` history via shared `_fetch_order_event_items`.
  - Enforces authoritative pricing rules: uses persisted `Invoice` subtotal, tax rate, tax, and final total when invoiced (`is_estimate = false`, `pricing_source = "invoice"`), or calculates estimated tax & final total from live `Settings` via `ROUND_HALF_UP` when no invoice exists yet (`is_estimate = true`, `pricing_source = "estimated_from_settings"`). Preserves `orders.total` as the pre-tax subtotal.
  - Exposes safe Proof metadata (`receiver_name`, `proof_type`, `lat`, `lng`, `delivered_at`, `has_file`, `file_extension`) while stripping internal `file_path`.
- **Mandatory Optimistic Concurrency Hardening:**
  - Updated `OrderUpdate` schema in [orders.py](file:///d:/Digitos/Project/Swift-Logistics/backend/app/schemas/orders.py) so `expected_version: int = Field(ge=1)` is required. Omitting `expected_version` returns HTTP `422`; stale versions return HTTP `409` while preserving `SELECT ... FOR UPDATE` row locking and incrementing `order.version` on valid edits.
- **Order Details Frontend View (`/orders/:id`):**
  - Added [OrderDetails.jsx](file:///d:/Digitos/Project/Swift-Logistics/frontend/src/pages/orders/OrderDetails.jsx) organized into 7 clear sections: Order Overview (with tracking code copy), Customer Information, Pickup & Drop Information (with read-only [LocationPinMap.jsx](file:///d:/Digitos/Project/Swift-Logistics/frontend/src/components/orders/LocationPinMap.jsx)), Driver Information, Pricing Breakdown, Delivery Proof & Invoice, and Order History Timeline (via shared [OrderTimeline.jsx](file:///d:/Digitos/Project/Swift-Logistics/frontend/src/components/orders/OrderTimeline.jsx)).
  - Added `View Details` action buttons across desktop table rows and responsive cards in [OrderRowActions.jsx](file:///d:/Digitos/Project/Swift-Logistics/frontend/src/components/orders/OrderRowActions.jsx) and clickable Order `#` links in [Orders.jsx](file:///d:/Digitos/Project/Swift-Logistics/frontend/src/pages/orders/Orders.jsx).
  - Context-aware toolbar enables `Edit Order` exclusively for non-archived `pending` staff orders and exposes RBAC-filtered status transitions, archive, and restore actions.
- **Conflict Recovery UI (`OrderEditDialog.jsx`):**
  - Enhanced `409 Conflict` banner in [OrderEditDialog.jsx](file:///d:/Digitos/Project/Swift-Logistics/frontend/src/components/orders/OrderEditDialog.jsx) with **Reload Latest** (fetches latest server order, updates local `version` and form fields without auto-resubmitting, and locks saving if no longer pending) alongside **Close & Refresh**.

---

## 2. Files Created & Modified

- **Backend:**
  - [orders.py](file:///d:/Digitos/Project/Swift-Logistics/backend/app/schemas/orders.py) (`OrderUpdate`, `OrderDetailResponse`, `OrderDriverDetail`, `OrderPricingBreakdown`, `OrderProofDetail`, `OrderInvoiceDetail`)
  - [orders_service.py](file:///d:/Digitos/Project/Swift-Logistics/backend/app/services/orders_service.py) (`_fetch_order_event_items`, `get_order_detail`, `update_order`)
  - [orders.py](file:///d:/Digitos/Project/Swift-Logistics/backend/app/api/orders.py) (`GET /api/v1/orders/{order_id}`)
  - [test_orders_detail.py](file:///d:/Digitos/Project/Swift-Logistics/backend/tests/test_orders_detail.py) & [test_orders_edit_and_archive.py](file:///d:/Digitos/Project/Swift-Logistics/backend/tests/test_orders_edit_and_archive.py)
- **Frontend:**
  - [orders.js](file:///d:/Digitos/Project/Swift-Logistics/frontend/src/api/orders.js), [App.jsx](file:///d:/Digitos/Project/Swift-Logistics/frontend/src/App.jsx), [AppLayout.jsx](file:///d:/Digitos/Project/Swift-Logistics/frontend/src/components/layout/AppLayout.jsx)
  - [OrderDetails.jsx](file:///d:/Digitos/Project/Swift-Logistics/frontend/src/pages/orders/OrderDetails.jsx), [OrderDetails.test.jsx](file:///d:/Digitos/Project/Swift-Logistics/frontend/src/pages/orders/OrderDetails.test.jsx)
  - [OrderTimeline.jsx](file:///d:/Digitos/Project/Swift-Logistics/frontend/src/components/orders/OrderTimeline.jsx), [OrderHistoryDialog.jsx](file:///d:/Digitos/Project/Swift-Logistics/frontend/src/components/orders/OrderHistoryDialog.jsx)
  - [LocationPinMap.jsx](file:///d:/Digitos/Project/Swift-Logistics/frontend/src/components/orders/LocationPinMap.jsx), [OrderEditDialog.jsx](file:///d:/Digitos/Project/Swift-Logistics/frontend/src/components/orders/OrderEditDialog.jsx), [OrderRowActions.jsx](file:///d:/Digitos/Project/Swift-Logistics/frontend/src/components/orders/OrderRowActions.jsx), [Orders.jsx](file:///d:/Digitos/Project/Swift-Logistics/frontend/src/pages/orders/Orders.jsx)

---

## 3. Security & Permission Handling

- `GET /api/v1/orders/{order_id}` enforces authentication (`401`), Admin/Dispatcher full visibility, Driver ownership restriction (`403` when unassigned or assigned to another driver), and non-existent lookup (`404`).
- `PATCH /api/v1/orders/{order_id}` remains restricted to `admin` and `dispatcher` (`403` for drivers), rejects missing `expected_version` (`422`), rejects non-pending or archived orders (`409`), and prevents silent overwrites (`409`).
- Proof file paths on disk are never returned in API responses.

---

## 4. Verification Results

- **Backend Ruff (`python -m ruff check app tests`):** Passed (`All checks passed!`).
- **Backend Day 10 Pytest (`tests/test_orders_detail.py`, `tests/test_orders_edit_and_archive.py`):** **5 passed, 0 failed** (`17.19s`).
- **Frontend ESLint (`npm run lint`):** Passed (`0` errors, `0` warnings).
- **Frontend Vitest (`npm test -- --run`):** **9 test files passed, 22 tests passed, 0 failed** (`13.95s`).
- **Frontend Production Build (`npm run build`):** Passed (`2,365` modules built in `1.25s`).

---

## 5. Status & Limitations

- **Final Status:** **Complete (OR-4)**.
- Remaining Milestone 2 requirement: Day 11 Bulk CSV Import (`OR-6`).
