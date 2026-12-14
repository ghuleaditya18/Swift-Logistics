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

## Pending Work
- JWT authentication.
- Role-based access control.
- CRM API development.
- Comprehensive database constraint testing.
- OMS database integration verification.
