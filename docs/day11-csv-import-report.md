# Swift Logistics – OMS: Day 11 Completion Report (OR-6)

**Feature:** Bulk CSV Order Import (Preview, Validation, Duplicate Detection, Per-Row Transaction Isolation & Confirmation)
**Branch:** `swift-oms`
**Date:** December 24, 2026

---

## 1. Implemented Functionality

- **Two-Step Server-Validated CSV Import Pipeline:**
  - `POST /api/v1/orders/import/preview` (plus SRS alias `POST /api/v1/orders/import?dry_run=true`): Parses, decodes, normalizes, validates, checks duplicates, and estimates pricing via `DistanceService` and `PricingService` without persisting any orders.
  - `POST /api/v1/orders/import/confirm` (plus `dry_run=false`): Independently re-parses, re-validates (and optionally verifies SHA-256 `expected_checksum`), re-checks live database duplicates, and persists valid non-duplicate rows inside isolated per-row SQLAlchemy savepoints (`db.begin_nested()`).
- **Partial Failure Isolation:**
  - Invalid rows or per-row persistence failures never roll back unrelated valid rows. Every created order persists atomically with an initial `OrderEvent` (`pending`) and `AuditLog` (`CREATE`), followed by a batch `CSV_IMPORT` `AuditLog` summary.
- **CSV Import Frontend Dialog (`OrderCsvImportDialog.jsx`):**
  - Added role-gated **CSV Import** action button to [Orders.jsx](file:///d:/Digitos/Project/Swift-Logistics/frontend/src/pages/orders/Orders.jsx) (visible only to `admin` and `dispatcher`).
  - Implemented 3-stage modal workflow in [OrderCsvImportDialog.jsx](file:///d:/Digitos/Project/Swift-Logistics/frontend/src/components/orders/OrderCsvImportDialog.jsx):
    1. **Select CSV:** Drag-and-drop or file picker (`.csv`, max 2 MB, max 500 rows), file metadata preview, and client-side sample CSV template download.
    2. **Preview & Validate:** Summary counts (Total, Valid, Invalid, Duplicate), pre-tax & tax-inclusive totals, and row-by-row validation/duplicate details.
    3. **Import Results:** Per-row outcomes (`Imported` with generated `Order #`, `Duplicate`, `Invalid`, `Failed`), automatic filtered Orders list refresh, and toast feedback.

---

## 2. Files Created & Modified

- **Backend:**
  - [orders.py](file:///d:/Digitos/Project/Swift-Logistics/backend/app/schemas/orders.py) (`CsvImportRowPreview`, `CsvImportPreviewResponse`, `CsvImportRowResult`, `CsvImportConfirmResponse`)
  - [orders_service.py](file:///d:/Digitos/Project/Swift-Logistics/backend/app/services/orders_service.py) (extracted shared `persist_new_order_in_session` helper reused by `create_order` and CSV import)
  - [order_import_service.py](file:///d:/Digitos/Project/Swift-Logistics/backend/app/services/order_import_service.py) (`preview_csv_import`, `confirm_csv_import`)
  - [orders.py](file:///d:/Digitos/Project/Swift-Logistics/backend/app/api/orders.py) (`/orders/import/preview`, `/orders/import/confirm`, `/orders/import`)
  - [test_orders_csv_import.py](file:///d:/Digitos/Project/Swift-Logistics/backend/tests/test_orders_csv_import.py)
- **Frontend:**
  - [orders.js](file:///d:/Digitos/Project/Swift-Logistics/frontend/src/api/orders.js) (`previewOrdersCsv`, `confirmOrdersCsv`)
  - [OrderCsvImportDialog.jsx](file:///d:/Digitos/Project/Swift-Logistics/frontend/src/components/orders/OrderCsvImportDialog.jsx)
  - [Orders.jsx](file:///d:/Digitos/Project/Swift-Logistics/frontend/src/pages/orders/Orders.jsx)
  - [OrderCsvImportDialog.test.jsx](file:///d:/Digitos/Project/Swift-Logistics/frontend/src/components/orders/OrderCsvImportDialog.test.jsx)

---

## 3. Validation Rules, Security & Permissions

- **RBAC:** Restricted to `admin` and `dispatcher` (`401` unauthenticated, `403` for `driver`).
- **Upload & Content Validation (`422`):**
  - `.csv` extension required; rejects binary content (`\x00`, `%PDF`, `PK\x03\x04`), non-CSV MIME types, invalid UTF-8 encoding, empty or header-only files, malformed CSV syntax, duplicate/missing required headers, file sizes `> 2 MB`, and `> 500` rows.
  - Required headers: `customer_name`, `customer_phone`, `pickup_address`, `pickup_lat`, `pickup_lng`, `drop_address`, `drop_lat`, `drop_lng`, `category`, `description`, `weight_kg`. Optional: `customer_email`, `instructions`.
  - Every row reuses `normalize_phone_number`, `OrderCreate.model_validate`, `DistanceService`, and `calculate_order_pricing`.
- **Duplicate Detection:**
  - Uses normalized fingerprint `(customer_phone, pickup_address, drop_address, category, weight_kg, description)` across both intra-CSV rows and active (`archived_at IS NULL`, `status != 'cancelled'`) PostgreSQL orders, re-checked inside per-row savepoints on confirm.
- **Data Privacy:** No uploaded files are written to disk and no customer PII or raw CSV contents are logged.

---

## 4. Verification Results

- **Backend Ruff (`python -m ruff check app tests`):** Passed (`All checks passed!`).
- **Backend Full Pytest (`python -m pytest -v`):** **50 passed, 0 failed, 0 skipped** (`75.96s`), including all 3 multi-scenario suites in `test_orders_csv_import.py`.
- **Frontend ESLint (`npm run lint`):** Passed (`0` errors, `0` warnings).
- **Frontend Vitest (`npm test -- --run`):** **10 test files passed, 25 tests passed, 0 failed** (`19.91s`).
- **Frontend Build (`npm run build`):** Passed (`2,366` modules built in `1.45s`).
- **Live Docker Preview Check (`POST /api/v1/orders/import/preview`):** Returned HTTP `200` (`total_rows: 2`, `valid_count: 1`, `invalid_count: 1`, `estimated_subtotal: 21.16`, `estimated_final_total: 24.97`).
- **Screenshot Evidence:** [after-orders-milestone2.png](file:///d:/Digitos/Project/Swift-Logistics/docs/ui-ux-evidence/after-orders-milestone2.png), [after-csv-import-dialog.png](file:///d:/Digitos/Project/Swift-Logistics/docs/ui-ux-evidence/after-csv-import-dialog.png).

---

## 5. Status

- **Final Status:** **Complete (OR-6)**.
