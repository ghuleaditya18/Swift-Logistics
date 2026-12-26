# Swift Logistics OMS — Daily Development Documentation (Day 12)

---

## Section 1 – Development Overview

| Field | Details |
| :--- | :--- |
| **Project Name** | Swift Logistics – Order Management System (OMS) |
| **Development Date** | 2026-12-26 (Day 12) |
| **Git Branch** | `swift-oms` |
| **Implementation Commit** | `50031cb2e334f71dc0ba5a722118664577ae4611` (`50031cb`) |
| **Technology Stack** | FastAPI, Python 3.11, SQLAlchemy 2.x (`asyncio` + `asyncpg`), Alembic, PostgreSQL 15, APScheduler 3.x, React 19, Vite, Tailwind CSS, Vitest, Docker Compose |

### Summary of Completed Work

Day 12 delivered full backend, worker, database, and frontend engineering across Phases 1–4 for driver lifecycle hardening, deterministic concurrent assignment, scheduled automation, and outbox-driven notification dispatch:

1. **Phase 1 — Database Schema and Data Integrity Foundations:** Added driver idle tracking (`drivers.idle_since`), order failure timestamping (`orders.failed_at`), a PostgreSQL partial unique index (`uq_orders_active_driver`) preventing duplicate active assignments, and supporting partial/composite indexes under Alembic migration `80a656973144`.
2. **Phase 2 — Driver Management Hardening (DR-1):** Closed active-order bypasses across both Drivers and Users APIs, enforced deterministic `Order -> User -> Driver` row locking, prevented inactive or offline drivers from becoming `available` on order transitions, and upgraded `Drivers.jsx` with Account Status filtering, deactivation confirmation, HTTP `409` handling, and responsive Parity.
3. **Phase 3 — Driver Assignment & Concurrency Locking (DR-2):** Centralized manual and automatic assignment inside `assignment_service.py`, added `POST /api/v1/orders/{order_id}/assign`, implemented Haversine proximity ranking for `< 10 min` locations with `idle_since` longest-idle fallback, preserved `Order -> User -> Driver` + `SKIP LOCKED` concurrency guards, updated `OrderStatusDialog.jsx` & orders views, and verified parallel contention with real PostgreSQL connections.
4. **Phase 4 — Scheduled Jobs & Notification Dispatch:** Deployed an isolated Docker background worker (`swift-logistics-worker`) running UTC APScheduler intervals (`5m`, `30m`, `2h`, `6h`, `30s` notification poll), protected by session-level PostgreSQL advisory locks (`pg_try_advisory_lock`), transactional notification outbox queuing (`c4d9e2f1a708`), `FakeNotificationProvider` with `1 + 3` retries via `FOR UPDATE SKIP LOCKED`, staff notification APIs, and the responsive `/notifications` management UI (accessible to Admin and Dispatcher).

---

## Section 2 – Phase 1: Database Schema and Data Integrity

### New Tracking Columns

- **`drivers.idle_since` (`TIMESTAMPTZ`, nullable):** Defined in `backend/app/models/driver.py` and exposed on `DriverResponse`. Populated with the current UTC timestamp whenever an active driver transitions to `available` (via verification, manual status toggle, or order release/completion), cleared to `NULL` when entering `busy` or `offline` (or when deactivated), and preserved on unrelated profile edits. Historical `available` drivers retained `idle_since = NULL` rather than fabricated idle timestamps; general `updated_at` is never substituted.
- **`orders.failed_at` (`TIMESTAMPTZ`, nullable):** Defined in `backend/app/models/order.py` and exposed on `OrderResponse`. Recorded on `in_transit -> failed` transitions and cleared (`None`) when `failed -> pending` retry executes so subsequent failures receive an accurate timestamp without altering `retry_count` limits (`<= 3`). Historical backfill in migration `80a656973144` copied `MAX(order_events.event_at)` only for existing `failed` orders with recorded `new_status = 'failed'` events.

### PostgreSQL Partial Unique Index (`uq_orders_active_driver`)

The database prevents any single driver from holding multiple active orders (`assigned` or `in_transit`) regardless of application-layer race conditions:

```sql
CREATE UNIQUE INDEX uq_orders_active_driver
ON orders (driver_id)
WHERE driver_id IS NOT NULL AND status IN ('assigned', 'in_transit');
```

- Because PostgreSQL excludes `NULL` values and completed/cancelled/pending statuses (`pending`, `delivered`, `failed`, `cancelled`) from the partial index predicate, drivers can accumulate arbitrary historical orders while remaining strictly limited to **at most one** active order (`assigned` or `in_transit`).
- Any concurrent or direct SQL attempt to assign a second active order raises PostgreSQL `IntegrityError`, which service handlers convert cleanly into HTTP `409`.
- Pre-upgrade validation inside `80a656973144` inspects existing rows and aborts cleanly with `RuntimeError` if duplicate active assignments exist rather than silently mutating records.

### Supporting Indexes & Integrity Modules

| Table | Index | Purpose |
| :--- | :--- | :--- |
| `orders` | `uq_orders_active_driver` | Partial unique guard (`driver_id IS NOT NULL AND status IN ('assigned', 'in_transit')`) |
| `orders` | `ix_orders_pending_created_at` | Oldest-first auto-dispatch (`created_at WHERE status = 'pending' AND archived_at IS NULL`) |
| `orders` | `ix_orders_in_transit_picked_up_at` | 24h stale-transit scan (`picked_up_at WHERE status = 'in_transit' AND archived_at IS NULL`) |
| `orders` | `ix_orders_failed_retry_failed_at` | 48h failed-retry scan (`failed_at, retry_count WHERE status = 'failed' AND archived_at IS NULL`) |
| `drivers` | `ix_drivers_status_verified_last_seen` | Eligible driver fresh-location lookup (`status, is_verified, last_seen_at`) |
| `drivers` | `ix_drivers_status_verified_idle_since` | Longest-idle fallback lookup (`status, is_verified, idle_since`) |
| `invoices` | `ix_invoices_unpaid_reminder` | Unpaid reminder scan (`created_at, last_reminded_at, reminder_count WHERE paid_at IS NULL`) |

**Relevant Modules & Tests:** `backend/app/models/driver.py`, `backend/app/models/order.py`, `backend/app/models/invoice.py`, `backend/app/services/drivers_service.py`, `backend/app/services/orders_service.py`, and `backend/tests/test_phase1_schema_integrity.py`.

---

## Section 3 – Phase 2: Driver Management (DR-1)

### Driver Lifecycle, Validation & Roles

- **Registration & Editing:** Driver accounts are created with `role="driver"` via `POST /api/v1/users` (unique `licence_no`, `VehicleType` enum, normalized `vehicle_no`, admin-only) and edited via `PATCH /api/v1/drivers/{driver_id}` (`admin` required) or `PATCH /api/v1/users/{user_id}`.
- **Availability States (`available`, `busy`, `offline`):** `available` and `offline` are manageable on active non-busy accounts; `busy` is controlled exclusively by order assignment logic (`PATCH /api/v1/drivers/{driver_id}` rejects manual `status="busy"` updates and locks the status control in the UI whenever an order is active). Unverified drivers can be stored and edited, while remaining ineligible for assignment.

### Active-Order Protections Across Drivers & Users APIs

An active order is defined as `status IN ('assigned', 'in_transit')`. Before allowing destructive or disqualifying mutations, services call `ensure_no_active_order_for_driver()` under locks and return HTTP `409` if an active assignment exists:

| Endpoint | Protected Operations | Conflict Response |
| :--- | :--- | :--- |
| `PATCH /api/v1/drivers/{driver_id}` | Switching `is_active=false`, switching `status=offline`, or setting `is_verified=false` while holding an active order; manually setting `busy` or marking inactive user `available` | HTTP `409` |
| `PATCH /api/v1/users/{user_id}` | Deactivating a driver (`is_active=false`) or changing `role` away from `driver` while holding an active order | HTTP `409` |
| `PATCH /api/v1/users/{user_id}/deactivate` | Deactivating a driver account with an `assigned` or `in_transit` order | HTTP `409` |
| `DELETE /api/v1/users/{user_id}` | Deleting a driver account with an active order | HTTP `409` |

### Transaction Locking & Availability Corrections

- **Deterministic Lock Hierarchy (`Order -> User -> Driver`):** Both `orders_service` and `drivers_service`/`users_service` share `lock_user_and_driver()` (`backend/app/services/drivers_service.py`), which locks `User` (`FOR UPDATE`) and then `Driver` (`FOR UPDATE`). Assignment workflows lock `Order` first (`Order -> User -> Driver`); user/driver management endpoints never lock `Order` (querying existence only after locking `User` + `Driver`). Acyclic lock order eliminates cross-service deadlocks and guarantees concurrent deactivation vs. assignment serializes cleanly (deactivation also invokes `auth_service.revoke_user_refresh_tokens()`, sets `status=offline`, and clears `idle_since`).
- **Availability State Fixes (`release_driver_from_order()` / `set_driver_availability_status()`):** Releasing an order (`assigned -> pending`, `in_transit -> delivered`, `in_transit -> failed`, `assigned -> cancelled`) transitions `busy -> available` (updating `idle_since`) **only** when `user.is_active` is `True`. Deactivated or already `offline` drivers stay `offline`.

### Drivers Frontend Improvements & Tests

- **`frontend/src/pages/drivers/Drivers.jsx`:** Added `Account Status` (`is_active`) filter, consistent `"Account Inactive"` badges on desktop and mobile cards, confirmation dialog for activation/deactivation surfacing HTTP `409` active-order conflicts, duplicate-submit locking (`verifyingId`), read-only `Busy (Active Order)` edit lock, admin-gated action visibility, and a clean headerless toolbar title (`AppLayout.jsx` sets `"/drivers": ""`).
- **Tests:** `backend/tests/test_phase2_driver_management.py` (13 DR-1 scenarios including 4-iteration concurrent assignment vs. deactivation races) and `frontend/src/pages/drivers/Drivers.test.jsx` (5 tests).

---

## Section 4 – Phase 3: Driver Assignment (DR-2)

### Unified Assignment Architecture & API

All assignment business rules are centralized in `backend/app/services/assignment_service.py`:

```http
POST /api/v1/orders/{order_id}/assign
POST /api/v1/orders/{order_id}/status   (with status="assigned", driver_id=...)
```

- **RBAC:** Restricted to `admin` and `dispatcher` (`403` for `driver`).
- **Request Schema (`OrderAssignRequest`):** Accepts `mode` (`"manual"` or `"automatic"`), `driver_id` (required for `manual`, rejected for `automatic`), optional `expected_version`, and optional `reason`.
- **Shared Atomic Mutation:** Validates `pending` & non-archived state and `expected_version`, updates `order.status = assigned`, `order.driver_id`, `order.assigned_at`, increments `order.version`, sets `driver.status = busy`, clears `driver.idle_since = None`, creates `OrderEvent`, `AuditLog`, and (Phase 4) notification outbox records before committing. Conflicts map to HTTP `409`.

### Automatic Driver Selection & Fallback Policy

Eligible candidates satisfy all four criteria: active user account (`users.is_active = True`), verified driver (`drivers.is_verified = True`), `drivers.status = 'available'`, and no active order.

1. **Priority 1 — Fresh Location Proximity (`last_seen_at < 10 minutes`):**
   - Candidates with valid coordinates updated within the last 10 minutes are ranked in-process using Haversine straight-line distance (km) from `(driver.last_lat, driver.last_lng)` to `(order.pickup_lat, order.pickup_lng)` without issuing per-candidate Geoapify HTTP requests. Ties break deterministically using idle-order keys.
2. **Priority 2 — Longest-Idle Fallback (`idle_since`):**
   - When no eligible candidate has a fresh location, candidates are sorted by `idle_since IS NOT NULL` first (`NULLS LAST`), earliest `idle_since` ascending, `driver.created_at` ascending, and `driver.id` string tie-breaker (`updated_at` is never used).
   - **Current Data Limitation:** Existing driver records in `swift_logistics` have `last_lat = NULL`, `last_lng = NULL`, `last_seen_at = NULL`, and historical pre-Phase-1 drivers start with `idle_since = NULL`. Until driver mobile location reporting (`LV-1`) populates location timestamps, automatic assignment cleanly executes Priority 2 fallback using tracked `idle_since` values as drivers complete trips (and deterministic legacy ordering for `NULL`).

### Concurrency Locking & Frontend Assignment Workflow

- **Locking & Conflict Handling:** Manual assignment locks `Order -> User -> Driver` with blocking `FOR UPDATE`. Automatic assignment locks `Order` then iterates candidate drivers using `lock_user_and_driver(..., skip_locked=True)`, skipping drivers claimed by parallel dispatchers and revalidating eligibility after acquiring locks. PostgreSQL partial unique index `uq_orders_active_driver`, `IntegrityError`, and SQLSTATE `40P01`/`40001` roll back atomically and return HTTP `409` with no partial `OrderEvent` or `AuditLog` persistence.
- **Frontend (`OrderStatusDialog.jsx`, `Orders.jsx`, `OrderDetails.jsx`, `api/orders.js`):** Added Manual Selection / Auto Assign tabs inside the assignment dialog with eligible count indicators, Light/Dark/System theme compatibility, duplicate-click prevention, HTTP `409` conflict alerts, and state refresh upon completion.
- **Tests:** `backend/tests/test_phase3_driver_assignment.py` (genuine parallel `asyncio.gather` PostgreSQL tests with separate sessions verifying `[200, 409]` contention outcomes, `uq_orders_active_driver` enforcement, and atomic rollback) plus `frontend/src/pages/orders/Orders.test.jsx`.

---

## Section 5 – Phase 4: Scheduled Jobs and Notifications

### Background Worker & Advisory Locking

- **Docker Service (`docker-compose.yml`):** Dedicated `worker` container (`swift-logistics-worker`, command `python -m app.worker`, `stop_grace_period: 15s`) reuses the backend image cleanly so APScheduler never spawns duplicate copies inside API Uvicorn workers. Healthcheck checks `/tmp/swift_worker_heartbeat` freshness (`< 60s`).
- **Scheduler (`backend/app/worker.py`):** Uses `AsyncIOScheduler(timezone=timezone.utc)` with `coalesce=True`, `max_instances=1`, `misfire_grace_time=120`, deferred initial execution (`IntervalTrigger` skips bulk startup burst), `_run_isolated_job()` exception isolation, and `shutdown_worker_gracefully()` signal handling (`scheduler.shutdown(wait=True)` + `asyncio.sleep(0)` + DB pool close).
- **Advisory Locks (`backend/app/services/scheduler_jobs_service.py`):** `advisory_lock_session()` opens a dedicated `AUTOCOMMIT` PostgreSQL connection per job using `SELECT pg_try_advisory_lock(:lock_id)` and releases via `asyncio.shield` in `finally:`. Contended runs skip immediately (`skipped_locked=True`). Lock IDs: `410001` (auto-dispatch), `410002` (stale transit), `410003` (failed retry), `410004` (invoice reminders), `410005` (notification dispatch).

### All Four Scheduled Jobs

| Job | Schedule (UTC) | Selection Criteria & Rules | Mutation & Safeguards |
| :--- | :--- | :--- | :--- |
| **1. Automatic Dispatch** (`run_auto_dispatch_job`) | Every `5` minutes | Exits immediately unless `settings.auto_dispatch_enabled = True`; verifies at least one eligible driver exists; pages unarchived `pending` orders (`created_at ASC`) in bounded batches (`25`) | Reuses `assignment_service.assign_driver(..., mode="automatic", is_system=True)`; stops immediately when drivers are exhausted; ignores 409 conflicts safely |
| **2. Stale Transit Failure** (`run_stale_transit_failure_job`) | Every `30` minutes | Unarchived `in_transit` orders with `picked_up_at < now_utc - 24h` | Locks with `FOR UPDATE SKIP LOCKED`, revalidates timestamp, delegates to `transition_order_status(..., FAILED, is_system=True)`, sets `failed_at`, releases eligible driver via `release_driver_from_order`, records event/audit/outbox |
| **3. Failed-Order Retry** (`run_failed_order_retry_job`) | Every `2` hours | Unarchived `failed` orders with `failed_at >= now_utc - 48h` and `retry_count < 3` | Locks & revalidates, delegates to `transition_order_status(..., PENDING, is_system=True)`, increments `retry_count` once, clears `failed_at`, preserves failure events, never auto-assigns inside Job 3 |
| **4. Unpaid Invoice Reminders** (`run_unpaid_invoice_reminder_job`) | Every `6` hours | Invoices with `paid_at IS NULL`, `created_at < now_utc - 30d`, `(last_reminded_at IS NULL OR last_reminded_at < now_utc - 7d)`, `reminder_count < 3` | Locks invoice (`FOR UPDATE SKIP LOCKED`), revalidates, queues 1 reminder (`email` preferred, `sms` fallback if email absent), increments `reminder_count`, sets `last_reminded_at`, records `AuditLog` (`module="Invoices", action="REMINDER"`) |

### Notification Outbox, Provider, Retry Policy & UI

- **Transactional Outbox & Deduplication (`notifications_service.py`):** When `settings.notifications_enabled` is `True`, `queue_order_notification_in_session()` inserts `pending` rows in the same database transaction as `assign_driver()` (`assigned`) and `transition_order_status()` (`assigned`, `in_transit`, `delivered`, `failed`), covering both `email` and `sms` channels when contact fields exist. Duplicate queuing for the same business event or invoice reminder is prevented at PostgreSQL level by `INSERT ... ON CONFLICT (event_key) DO NOTHING` on `uq_notifications_event_key`.
- **Fake Provider vs. Real Transport (`backend/app/providers/notification_provider.py`):** `FakeNotificationProvider` (`NOTIFICATION_PROVIDER="fake"`) implements the replaceable async `NotificationProvider` protocol, logging simulated outcomes (`sent`, `temporary_failure`, `permanent_failure`) without contacting SMTP gateways, SMS providers, or external customers. Real email/SMS integrations can replace it behind `get_notification_provider()` without altering worker or outbox logic.
- **Retry Handling (`process_pending_notifications`):** Claims due pending notifications using `FOR UPDATE SKIP LOCKED` held across delivery (`next_retry_at IS NULL OR next_retry_at <= now_utc`). Configured for **`1` initial attempt + up to `3` retries (`4` max attempts)** (`NOTIFICATION_MAX_RETRIES=3`, `NOTIFICATION_RETRY_DELAY_SECONDS=60`). Temporary failures increment `attempts` and advance `next_retry_at`; exhaustion or `permanent_failure` sets `status='failed'` and persists `error`. Skips cleanly when `notifications_enabled = False`.
- **Notification API & Frontend (`backend/app/api/notifications.py`, `Notifications.jsx`):**
  - `GET /api/v1/notifications` (Admin & Dispatcher): Paginated listing, summary KPI counts, `status`/`channel` filters, and `search` across recipient, subject, order number, and customer name.
  - `GET /api/v1/notifications/{notification_id}` (Admin & Dispatcher): Detailed payload inspection including body, attempts, error, `sent_at`, and `next_retry_at`.
  - `POST /api/v1/notifications/{notification_id}/resend` (Admin & Dispatcher): Acquires `FOR UPDATE`, rejects non-`failed` notifications with HTTP `409`, resets `status='pending'`, `attempts=0`, `error=None`, `sent_at=None`, `next_retry_at=None`, and logs `AuditLog` (`module="Notifications", action="RESEND"`).
  - `/notifications` UI enabled for `admin` and `dispatcher` (`App.jsx`, `useAuth.js`, `Sidebar.jsx`, `Header.jsx`), featuring a compact (`md:w-80`) search input, status/channel filters, desktop `DataTable` + mobile cards, detail modal, and resend confirmation dialog.

---

## Section 6 – Database Migrations

| Revision | Down Revision | File | Summary of Changes |
| :--- | :--- | :--- | :--- |
| `80a656973144` | `b7e4d2a1c803` | `backend/alembic/versions/80a656973144_add_driver_idle_order_failed_and_indexes.py` | Verifies zero duplicate active driver assignments; adds `drivers.idle_since` and `orders.failed_at`; backfills `failed_at` strictly from `OrderEvent` history; adds partial unique index `uq_orders_active_driver` plus 6 supporting indexes on `drivers`, `orders`, and `invoices`. |
| `c4d9e2f1a708` | `80a656973144` | `backend/alembic/versions/c4d9e2f1a708_add_notification_outbox_columns.py` | Adds `notifications.event_key` (`VARCHAR(160)`, nullable) and `notifications.next_retry_at` (`TIMESTAMPTZ`, nullable); creates partial unique index `uq_notifications_event_key` (`WHERE event_key IS NOT NULL`) and partial index `ix_notifications_pending_retry` (`WHERE status = 'pending'`). |

**Final Alembic State:** `c4d9e2f1a708 (head)` (verified for both `alembic current` and `alembic heads`, plus clean `upgrade -> downgrade -> upgrade` round-trip verification on isolated PostgreSQL databases).

---

## Section 7 – Entity Relationship Diagram

The diagram below reflects the implemented SQLAlchemy models and PostgreSQL foreign-key constraints in `backend/app/models/`:

```mermaid
erDiagram
    USERS ||--o| DRIVERS : "has profile"
    USERS ||--o{ REFRESH_TOKENS : "holds"
    USERS |o--o{ ORDERS : "archives"
    USERS |o--o{ ORDER_EVENTS : "triggers"
    USERS |o--o{ AUDIT_LOG : "actors"

    DRIVERS |o--o{ ORDERS : "assigned to"
    DRIVERS ||--o{ LOCATION_POINTS : "records"

    ORDERS ||--o{ ORDER_EVENTS : "logs"
    ORDERS ||--o{ LOCATION_POINTS : "tracks"
    ORDERS ||--o| PROOFS : "verified by"
    ORDERS ||--o| INVOICES : "billed by"
    ORDERS ||--o{ NOTIFICATIONS : "queues"
    ORDERS ||--o| RATINGS : "rated by"

    USERS {
        uuid id PK
        string email UK
        string full_name
        user_role role
        boolean is_active
        int failed_login_attempts
        timestamptz locked_until
    }

    DRIVERS {
        uuid id PK
        uuid user_id FK
        string licence_no UK
        vehicle_type vehicle_type
        string vehicle_no
        driver_status status
        boolean is_verified
        numeric last_lat
        numeric last_lng
        timestamptz last_seen_at
        timestamptz idle_since
    }

    ORDERS {
        uuid id PK
        string number UK
        string tracking_code UK
        order_status status
        uuid driver_id FK
        int retry_count
        timestamptz assigned_at
        timestamptz picked_up_at
        timestamptz delivered_at
        timestamptz failed_at
        int version
        timestamptz archived_at
        uuid archived_by_id FK
    }

    ORDER_EVENTS {
        uuid id PK
        uuid order_id FK
        order_status old_status
        order_status new_status
        uuid user_id FK
        text reason
        timestamptz event_at
    }

    LOCATION_POINTS {
        uuid id PK
        uuid driver_id FK
        uuid order_id FK
        numeric lat
        numeric lng
        numeric accuracy
        timestamptz recorded_at
    }

    PROOFS {
        uuid id PK
        uuid order_id FK
        string receiver_name
        string file_path
        proof_type proof_type
        numeric lat
        numeric lng
        timestamptz delivered_at
    }

    INVOICES {
        uuid id PK
        string number UK
        uuid order_id FK
        numeric subtotal
        numeric tax_rate
        numeric tax
        numeric total
        timestamptz paid_at
        int reminder_count
        timestamptz last_reminded_at
    }

    NOTIFICATIONS {
        uuid id PK
        uuid order_id FK
        string channel
        string recipient
        string subject
        string event_key UK
        string status
        int attempts
        text error
        timestamptz sent_at
        timestamptz next_retry_at
    }

    RATINGS {
        uuid id PK
        uuid order_id FK
        smallint rating
    }

    REFRESH_TOKENS {
        uuid id PK
        uuid user_id FK
        string token_hash UK
        timestamptz expires_at
        timestamptz revoked_at
    }

    AUDIT_LOG {
        uuid id PK
        uuid user_id FK
        string actor_email
        string actor_role
        string module
        string action
        string entity_type
        uuid entity_id
        jsonb old_values
        jsonb new_values
    }

    SETTINGS {
        uuid id PK
        smallint singleton_key UK
        boolean auto_dispatch_enabled
        boolean notifications_enabled
        boolean tracking_enabled
        numeric tax_rate
        string currency_code
        string time_zone
    }
```

### Architecture & Relationship Walkthrough

- **Users, Drivers, and Security (`USERS`, `DRIVERS`, `REFRESH_TOKENS`, `AUDIT_LOG`):** Staff (`admin`, `dispatcher`) and drivers authenticate via `USERS` with token rotation backed by `REFRESH_TOKENS` (`CASCADE`). Only `driver` accounts carry an optional 1:1 `DRIVERS` record (`drivers.user_id` is unique `NOT NULL`). All mutations write immutable history to `AUDIT_LOG` with nullable `user_id` (`SET NULL`) so system/worker actions (`actor_role="system"`) preserve full traceability.
- **Order Assignment & State Lifecycle (`ORDERS`, `ORDER_EVENTS`, `PROOFS`, `LOCATION_POINTS`, `RATINGS`):** An order begins `pending` with `driver_id = NULL` and may link to a driver (`SET NULL`); `uq_orders_active_driver` guarantees at most one active (`assigned` / `in_transit`) order per `DRIVERS` row at any instant. Every status change logs an `ORDER_EVENTS` row (`CASCADE`). Completion (`delivered`) creates one `PROOFS` record (`order_id` unique) and one `INVOICES` record (`order_id` unique, `ON DELETE RESTRICT`), while `LOCATION_POINTS` and `RATINGS` support upcoming tracking and feedback milestones.
- **Invoices & Notifications (`INVOICES`, `NOTIFICATIONS`, `SETTINGS`):** `SETTINGS` operates as a standalone singleton (`singleton_key = 1`) controlling runtime flags (`auto_dispatch_enabled`, `notifications_enabled`, `tax_rate`, pricing). Order state changes and unpaid invoice reminders (`> 30` days old, `<= 3` reminders, `7`-day cooldown) atomically queue `NOTIFICATIONS` linked to `ORDERS` (`CASCADE`) and deduplicated by `event_key`.

---

## Section 8 – Testing and Verification

All automated suites, E2E checks, and live infrastructure checks passed prior to commit `50031cb` (no code changes were made during documentation consolidation; two minor UI-only adjustments applied cleanly before commit `50031cb` were re-verified with the full frontend test/lint/build and Docker rebuild pipeline):

| Layer | Check / Suite | Verified Outcome |
| :--- | :--- | :--- |
| **Backend Tests** | `POSTGRES_DB=swift_logistics_test python -m pytest -v` (isolated PostgreSQL restored from pre-Phase 1 dump + upgraded to `c4d9e2f1a708`) | **69 passed, 0 failed** (`135.43s`) |
| **Backend Linter** | `python -m ruff check app tests` | **Passed** (`0` errors) |
| **Frontend Tests** | `npm test -- --run` (Vitest across 13 files) | **39 passed, 0 failed** (including `Drivers.test.jsx`, `Orders.test.jsx`, `Notifications.test.jsx`) |
| **Frontend Linter** | `npm run lint` (ESLint) | **Passed** (`0` errors) |
| **Frontend Build** | `npm run build` (Vite) | **Passed** (`2,368` modules bundled) |
| **E2E & Boundary Verification** | Isolated PostgreSQL verification (`verify_e2e_phases1_4.py`) covering assignment lifecycle, `24h` / `48h` / `retry<3` / `30d` / `7d` job boundaries, notification retry exhaustion & staff resend | **PASS** across all sections |
| **PostgreSQL Session Concurrency** | Genuine parallel connections verifying concurrent dispatcher assignment (`[200, 409]`), `pg_try_advisory_lock` exclusion, `FOR UPDATE SKIP LOCKED` notification processing, and concurrent invoice reminders | **PASS** (zero duplicate assignments, reminders, or sends) |
| **Alembic Verification** | `alembic current`, `alembic heads`, plus isolated `upgrade -> downgrade 80a656973144 -> upgrade` | **PASS** (`c4d9e2f1a708 (head)`) |
| **Infrastructure Health** | `docker compose ps`, `GET http://127.0.0.1:8000/health`, `GET http://127.0.0.1:8080/`, `docker compose logs worker` | `db`, `backend`, `worker` healthy; frontend serving HTTP `200`; worker scheduling cleanly in UTC |

---

## Section 9 – Final Database Status

Verified on main PostgreSQL database `swift_logistics` after all integration and regression runs completed (all temporary test databases dropped cleanly):

| Table / Setting | Verified Value |
| :--- | :--- |
| `users` | `56` |
| `drivers` | `53` |
| `orders` | `10,001` |
| `invoices` | `0` |
| `notifications` | `4` |
| `audit_log` | `30` |
| `settings` | `1` (`auto_dispatch_enabled = false`, `notifications_enabled = true`) |

**Database Audit Note:** The delta relative to pre-Phase-1 counts (`+1` order, `+4` notifications, `+4` audit log records) was investigated read-only and traced via container API logs (`172.18.0.1` Docker host gateway) and database timestamps to authenticated admin UI operations performed before final verification began—not to any isolated verification script or automated test suite. All automated test suites ran strictly against isolated temporary databases.

---

## Section 10 – Pending Work

| Item | Status | Notes |
| :--- | :--- | :--- |
| **Manual Application Inspection** | Pending | UI/UX walkthrough of DR-1, DR-2, and `/notifications` by project stakeholders prior to Phase 5 |
| **Driver Phone Screens (DR-3)** | Future Milestone | Driver mobile job views (`My Jobs`, active job status controls, availability toggle) |
| **Proof of Delivery UI/Flows (DR-4)** | Future Milestone | Dedicated driver mobile camera/signature capture workflow (backend PoD API transition already in place) |
| **Live Location Tracking (LV-1 onwards)** | Future Milestone | Driver location ping endpoint (`last_lat`, `last_lng`, `last_seen_at`, `location_points`), WebSockets, and `Live Map` |
| **Public Tracking** | Future Milestone | Public unauthenticated tracking lookup endpoint and page using `tracking_code` |
| **Driver Performance Analytics** | Future Milestone | Delivery SLA, `ratings` metrics, and performance reporting dashboards |
| **Real Email / SMS Provider Integration** | Future Milestone | Replace `FakeNotificationProvider` with SMTP / Twilio transport implementation behind `NotificationProvider` |
