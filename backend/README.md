# Swift Logistics - CRM Backend

## Technology Stack
- Python 3.11
- FastAPI
- PostgreSQL 15
- SQLAlchemy
- Alembic
- Faker

## Day 2 - Database Implementation
- Created 21 CRM database models.
- Implemented UUID primary keys and timestamps.
- Configured foreign keys, indexes and constraints.
- Implemented asynchronous Alembic migrations.
- Generated 20,000 customers and 100,000 activities.
- Created Admin, Manager and Agent demo users.

## Database Migration

Run from the backend directory:

```bash
alembic upgrade head
```

## Seed Data

For local development only:

```bash
python -m scripts.seed
```

## Testing

```bash
ruff check .
python -m pytest -v
alembic check
```

## Testing Results
- Ruff linting passed.
- Both existing API tests passed.
- Database schema synchronization verified.
- Seed data counts verified.

## Day 5 - Settings & Audit Log Decisions
- **Settings Storage**: Reused the existing `settings` JSONB table with five section keys (`company_details`, `regional_settings`, `categories`, `priority_limits`, `complaint_service_times`). Missing keys are initialized idempotently via PostgreSQL `ON CONFLICT DO NOTHING`.
- **Settings Access**: Both `GET /api/settings` and `PATCH /api/settings` are restricted to `admin` (`403` for `manager` and `agent`), matching the frontend Settings route restriction.
- **Audit Log Design**: Reused the existing `audit_log` table via `app/services/audit_service.py`. Audit records are staged inside the caller's active database transaction (no separate commit) and recursively strip sensitive keys (`password`, `token`, `secret`, `jwt`, etc.). No edit/delete endpoints exist for audit records.
- **Audit Log RBAC**: `admin` and `manager` can query team audit logs via `GET /api/audit-logs` with pagination and filters (`user_id`, `user_email`, `action`, `entity_type`, `date_from`, `date_to`). `agent` requests are strictly scoped to their own `user_id` (`403` when requesting another user's records), and the Audit Log navigation link is shown only to `admin` and `manager`.

## Day 6 - Customer Create & Update API Decisions
- **Phone Normalization**: Implemented `app/utils/phone.py::normalize_phone_number` using `regional_settings.default_country_code` (default `+91`). Strips spaces, hyphens, parentheses, and dots, converts leading `00` to `+`, strips trunk `0`, handles country-code-prefixed numbers without `+`, and validates strict E.164 (`+[1-9][0-9]{7,14}`). Duplicate active non-merged phone numbers return `409 Conflict` via pre-check and `uq_active_customer_phone` integrity guard.
- **Optimistic Concurrency Control**: `PATCH /api/customers/{customer_id}` requires `version` (`>= 1`) and validates both `customer.version == payload.version` and SQLAlchemy's `version_id_col` (`StaleDataError` -> rollback + `409 Conflict`).
- **Customer RBAC**: `admin` and `manager` can create/update any customer and assign `owner_id` or `priority_override`. `agent` can create customers owned by self and update only their own/unassigned customers (`403` on other owners, reassignment, or priority override).

## Pending Work
- Customer listing/search/detail UI, Lead, Activity, Follow-Up, Complaint, and Campaign APIs & UI modules.
- Comprehensive database constraint testing.
- OMS database integration verification.
