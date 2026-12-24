import csv
import hashlib
import io
import math
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import AsyncSessionLocal
from app.models.customer import Customer, CustomerStatus
from app.models.system import ImportJob, Setting
from app.models.user import User
from app.schemas.customer import CustomerCreateRequest
from app.schemas.customer_import import (
    ALLOWED_CUSTOMER_IMPORT_FIELDS,
    ImportJobListResponse,
    ImportJobResponse,
    ImportPreviewResponse,
    ImportRowError,
)
from app.services.audit_service import record_audit_log
from app.utils.phone import normalize_phone_number

PREVIEW_ROW_LIMIT = 20
PREVIEW_ERROR_LIMIT = 100
PROGRESS_BATCH_SIZE = 250

HEADER_ALIASES = {
    "name": "name",
    "full_name": "name",
    "customer_name": "name",
    "customer": "name",
    "phone": "phone",
    "phone_number": "phone",
    "mobile": "phone",
    "contact": "phone",
    "email": "email",
    "email_address": "email",
    "company": "company",
    "company_name": "company",
    "organization": "company",
    "source": "source",
    "lead_source": "source",
    "status": "status",
    "priority": "priority",
    "opted_out": "opted_out",
    "opt_out": "opted_out",
}


def _storage_dir() -> Path:
    path = Path(settings.IMPORT_STORAGE_DIR).resolve()
    path.mkdir(parents=True, exist_ok=True)
    return path


def _source_csv_path(import_id: UUID) -> Path:
    return _storage_dir() / f"{import_id}.csv"


def _error_csv_path(import_id: UUID) -> Path:
    return _storage_dir() / f"{import_id}_errors.csv"


def _safe_file_name(file_name: str | None) -> str:
    if not file_name:
        return "customers.csv"
    return Path(file_name).name[:255] or "customers.csv"


def _parse_bool(raw: str | None) -> bool:
    if raw is None or not raw.strip():
        return False
    lowered = raw.strip().lower()
    if lowered in {"true", "1", "yes", "y"}:
        return True
    if lowered in {"false", "0", "no", "n"}:
        return False
    raise ValueError(f"Invalid boolean value '{raw}' for opted_out")


def _suggest_column_mapping(headers: list[str]) -> dict[str, str]:
    mapping: dict[str, str] = {}
    used_fields: set[str] = set()
    for header in headers:
        normalized = header.strip().lower().replace(" ", "_").replace("-", "_")
        target = HEADER_ALIASES.get(normalized)
        if target and target not in used_fields:
            mapping[target] = header
            used_fields.add(target)
    return mapping


def _decode_csv_rows(content: bytes) -> tuple[list[str], list[dict[str, str]]]:
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise HTTPException(
            status_code=422, detail="CSV file must be UTF-8 encoded"
        ) from exc

    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise HTTPException(status_code=422, detail="CSV file has no header row")

    headers = [h.strip() for h in reader.fieldnames if h and h.strip()]
    if not headers:
        raise HTTPException(status_code=422, detail="CSV file has no valid headers")

    rows: list[dict[str, str]] = []
    for raw_row in reader:
        cleaned = {
            (k.strip() if k else ""): (v.strip() if isinstance(v, str) else "")
            for k, v in raw_row.items()
            if k is not None and k.strip()
        }
        if any(cleaned.values()):
            rows.append(cleaned)
        if len(rows) > settings.MAX_IMPORT_ROWS:
            raise HTTPException(
                status_code=422,
                detail=f"CSV exceeds maximum limit of {settings.MAX_IMPORT_ROWS} rows",
            )

    if not rows:
        raise HTTPException(status_code=422, detail="CSV file contains no data rows")

    return headers, rows


def _validate_column_mapping(
    column_mapping: dict[str, str], headers: list[str]
) -> dict[str, str]:
    cleaned: dict[str, str] = {}
    header_set = set(headers)
    for crm_field, csv_header in column_mapping.items():
        if crm_field not in ALLOWED_CUSTOMER_IMPORT_FIELDS:
            raise HTTPException(
                status_code=422,
                detail=f"Unsupported CRM field in mapping: '{crm_field}'",
            )
        if not csv_header or not csv_header.strip():
            continue
        header_name = csv_header.strip()
        if header_name not in header_set:
            raise HTTPException(
                status_code=422,
                detail=f"Mapped CSV column '{header_name}' not found in file headers",
            )
        cleaned[crm_field] = header_name

    if "name" not in cleaned or "phone" not in cleaned:
        raise HTTPException(
            status_code=422,
            detail="Column mapping must include required fields: 'name' and 'phone'",
        )
    return cleaned


async def _get_default_country_code(db: AsyncSession) -> str:
    value = await db.scalar(
        select(Setting.value).where(Setting.key == "regional_settings")
    )
    if isinstance(value, dict):
        code = value.get("default_country_code")
        if isinstance(code, str) and code.strip():
            return code.strip()
    return "+91"


async def _load_active_phones(db: AsyncSession) -> set[str]:
    rows = (
        await db.execute(
            select(Customer.phone).where(
                Customer.status == CustomerStatus.ACTIVE,
                Customer.merged_into_id.is_(None),
            )
        )
    ).scalars().all()
    return set(rows)


def _validate_row(
    row: dict[str, str],
    mapping: dict[str, str],
    default_cc: str,
    existing_phones: set[str],
    seen_in_file: set[str],
) -> tuple[CustomerCreateRequest | None, str | None, str | None]:
    raw_name = row.get(mapping.get("name", ""), "")
    raw_phone = row.get(mapping.get("phone", ""), "")

    data: dict[str, Any] = {
        "name": raw_name,
        "phone": raw_phone,
    }

    if "email" in mapping and row.get(mapping["email"], ""):
        data["email"] = row[mapping["email"]]
    if "company" in mapping and row.get(mapping["company"], ""):
        data["company"] = row[mapping["company"]]
    if "source" in mapping and row.get(mapping["source"], ""):
        data["source"] = row[mapping["source"]].lower()
    if "status" in mapping and row.get(mapping["status"], ""):
        data["status"] = row[mapping["status"]].lower()
    if "priority" in mapping and row.get(mapping["priority"], ""):
        data["priority"] = row[mapping["priority"]].lower()
    if "opted_out" in mapping and row.get(mapping["opted_out"], ""):
        try:
            data["opted_out"] = _parse_bool(row[mapping["opted_out"]])
        except ValueError as exc:
            return None, None, str(exc)

    try:
        validated = CustomerCreateRequest.model_validate(data)
    except ValidationError as exc:
        messages = [err.get("msg", "Invalid value") for err in exc.errors()]
        return None, None, "; ".join(messages)

    try:
        normalized_phone = normalize_phone_number(validated.phone, default_cc)
    except ValueError as exc:
        return None, None, str(exc)

    if normalized_phone in seen_in_file:
        return None, normalized_phone, "Duplicate phone number within CSV file"
    if (
        validated.status == CustomerStatus.ACTIVE
        and normalized_phone in existing_phones
    ):
        return (
            None,
            normalized_phone,
            "Duplicate phone number: active customer already exists",
        )

    return validated, normalized_phone, None


def _to_job_response(job: ImportJob) -> ImportJobResponse:
    error_available = False
    if job.error_file:
        error_available = Path(job.error_file).is_file()
    return ImportJobResponse(
        id=job.id,
        file_name=job.file_name,
        file_hash=job.file_hash,
        status=job.status,
        total_rows=job.total_rows,
        processed_rows=job.processed_rows,
        success_rows=job.success_rows,
        failed_rows=job.failed_rows,
        column_mapping=job.column_mapping or {},
        error_file_available=error_available,
        created_by=job.created_by,
        created_at=job.created_at,
        updated_at=job.updated_at,
    )


async def create_import_preview(
    db: AsyncSession,
    *,
    file_name: str | None,
    content: bytes,
    actor_user: User,
) -> ImportPreviewResponse:
    """Persist CSV safely, validate all rows, and return preview + mapping."""
    safe_name = _safe_file_name(file_name)
    if not safe_name.lower().endswith(".csv"):
        raise HTTPException(status_code=422, detail="Only .csv files are supported")

    headers, rows = _decode_csv_rows(content)
    file_hash = hashlib.sha256(content).hexdigest()

    previous_import_id = await db.scalar(
        select(ImportJob.id)
        .where(ImportJob.file_hash == file_hash)
        .order_by(ImportJob.created_at.desc())
        .limit(1)
    )

    import_id = uuid4()
    csv_path = _source_csv_path(import_id)
    csv_path.write_bytes(content)

    suggested_mapping = _suggest_column_mapping(headers)
    default_cc = await _get_default_country_code(db)
    existing_phones = await _load_active_phones(db)

    seen_in_file: set[str] = set()
    valid_count = 0
    invalid_count = 0
    row_errors: list[ImportRowError] = []

    has_required_mapping = "name" in suggested_mapping and "phone" in suggested_mapping
    if has_required_mapping:
        for index, row in enumerate(rows, start=2):
            validated, normalized_phone, err = _validate_row(
                row,
                suggested_mapping,
                default_cc,
                existing_phones,
                seen_in_file,
            )
            if err:
                invalid_count += 1
                if len(row_errors) < PREVIEW_ERROR_LIMIT:
                    row_errors.append(
                        ImportRowError(row_number=index, error=err, data=row)
                    )
            else:
                valid_count += 1
                if normalized_phone:
                    seen_in_file.add(normalized_phone)
    else:
        invalid_count = len(rows)
        row_errors.append(
            ImportRowError(
                row_number=1,
                error="Could not auto-map required columns 'name' and 'phone'. "
                "Please map them before starting the import.",
                data={},
            )
        )

    job = ImportJob(
        id=import_id,
        file_name=safe_name,
        file_hash=file_hash,
        status="pending",
        total_rows=len(rows),
        processed_rows=0,
        success_rows=0,
        failed_rows=0,
        column_mapping=suggested_mapping,
        error_file=None,
        created_by=actor_user.id,
    )
    db.add(job)
    await db.commit()

    return ImportPreviewResponse(
        import_id=import_id,
        file_name=safe_name,
        file_hash=file_hash,
        headers=headers,
        suggested_mapping=suggested_mapping,
        available_fields=list(ALLOWED_CUSTOMER_IMPORT_FIELDS),
        total_rows=len(rows),
        valid_rows=valid_count,
        invalid_rows=invalid_count,
        preview_rows=rows[:PREVIEW_ROW_LIMIT],
        row_errors=row_errors,
        errors_truncated=invalid_count > PREVIEW_ERROR_LIMIT,
        duplicate_file_warning=previous_import_id is not None,
        previous_import_id=previous_import_id,
    )


async def prepare_import_start(
    db: AsyncSession,
    *,
    import_id: UUID,
    column_mapping: dict[str, str],
    actor_user: User,
) -> ImportJobResponse:
    """Validate mapping and move import job to processing before background run."""
    job = await db.get(ImportJob, import_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Import job not found")

    if job.status not in {"pending"}:
        raise HTTPException(
            status_code=409,
            detail=f"Import job cannot be started from status '{job.status}'",
        )

    csv_path = _source_csv_path(import_id)
    if not csv_path.is_file():
        raise HTTPException(
            status_code=404, detail="Uploaded CSV file is no longer available"
        )

    headers, rows = _decode_csv_rows(csv_path.read_bytes())
    validated_mapping = _validate_column_mapping(column_mapping, headers)

    job.column_mapping = validated_mapping
    job.total_rows = len(rows)
    job.status = "processing"

    await record_audit_log(
        db,
        user_id=actor_user.id,
        action="customer.import_started",
        entity_type="import_job",
        entity_id=job.id,
        old_values={"status": "pending"},
        new_values={
            "status": "processing",
            "file_name": job.file_name,
            "total_rows": job.total_rows,
            "column_mapping": validated_mapping,
        },
    )

    await db.commit()
    await db.refresh(job)
    return _to_job_response(job)


def _write_error_csv(
    error_path: Path, headers: list[str], error_records: list[dict[str, str]]
) -> None:
    output_headers = ["row_number", "error_reason", *headers]
    with error_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(
            handle, fieldnames=output_headers, extrasaction="ignore"
        )
        writer.writeheader()
        for record in error_records:
            writer.writerow(record)


async def run_import_job(import_id: UUID, actor_user_id: UUID) -> None:
    """Background worker using its own AsyncSessionLocal to import valid CSV rows."""
    async with AsyncSessionLocal() as db:
        job = await db.get(ImportJob, import_id)
        if job is None:
            return

        csv_path = _source_csv_path(import_id)
        try:
            headers, rows = _decode_csv_rows(csv_path.read_bytes())
            mapping = dict(job.column_mapping or {})
            default_cc = await _get_default_country_code(db)
            existing_phones = await _load_active_phones(db)
            seen_in_file: set[str] = set()

            processed = 0
            succeeded = 0
            failed = 0
            error_records: list[dict[str, str]] = []

            for index, row in enumerate(rows, start=2):
                processed += 1
                validated, normalized_phone, err = _validate_row(
                    row, mapping, default_cc, existing_phones, seen_in_file
                )
                if err or validated is None or normalized_phone is None:
                    failed += 1
                    error_records.append(
                        {
                            "row_number": str(index),
                            "error_reason": err or "Invalid row",
                            **row,
                        }
                    )
                else:
                    customer = Customer(
                        id=uuid4(),
                        name=validated.name,
                        phone=normalized_phone,
                        email=validated.email,
                        company=validated.company,
                        source=validated.source,
                        status=validated.status,
                        priority=validated.priority,
                        priority_override=False,
                        owner_id=actor_user_id,
                        opted_out=validated.opted_out,
                        version=1,
                    )
                    try:
                        async with db.begin_nested():
                            db.add(customer)
                            await db.flush()
                        succeeded += 1
                        seen_in_file.add(normalized_phone)
                        if validated.status == CustomerStatus.ACTIVE:
                            existing_phones.add(normalized_phone)
                    except IntegrityError:
                        failed += 1
                        error_records.append(
                            {
                                "row_number": str(index),
                                "error_reason": "Duplicate phone number in database",
                                **row,
                            }
                        )

                if processed % PROGRESS_BATCH_SIZE == 0:
                    job.processed_rows = processed
                    job.success_rows = succeeded
                    job.failed_rows = failed
                    await db.commit()

            error_file_path: str | None = None
            if error_records:
                err_path = _error_csv_path(import_id)
                _write_error_csv(err_path, headers, error_records)
                error_file_path = str(err_path)

            job.processed_rows = processed
            job.success_rows = succeeded
            job.failed_rows = failed
            job.error_file = error_file_path
            job.status = "completed" if failed == 0 else "completed_with_errors"

            await record_audit_log(
                db,
                user_id=actor_user_id,
                action="customer.import_completed",
                entity_type="import_job",
                entity_id=job.id,
                old_values={"status": "processing"},
                new_values={
                    "status": job.status,
                    "processed_rows": processed,
                    "success_rows": succeeded,
                    "failed_rows": failed,
                },
            )
            await db.commit()
        except Exception:
            await db.rollback()
            job = await db.get(ImportJob, import_id)
            if job is not None:
                job.status = "failed"
                await db.commit()


async def list_import_jobs(
    db: AsyncSession, *, page: int = 1, page_size: int = 20
) -> ImportJobListResponse:
    total = int(await db.scalar(select(func.count()).select_from(ImportJob)) or 0)
    pages = max(1, math.ceil(total / page_size)) if total > 0 else 1
    offset = (page - 1) * page_size

    jobs = (
        await db.execute(
            select(ImportJob)
            .order_by(ImportJob.created_at.desc(), ImportJob.id.desc())
            .offset(offset)
            .limit(page_size)
        )
    ).scalars().all()

    return ImportJobListResponse(
        items=[_to_job_response(job) for job in jobs],
        total=total,
        page=page,
        page_size=page_size,
        pages=pages,
    )


async def get_import_job(db: AsyncSession, import_id: UUID) -> ImportJobResponse:
    job = await db.get(ImportJob, import_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Import job not found")
    return _to_job_response(job)


async def get_import_error_file_path(db: AsyncSession, import_id: UUID) -> Path:
    job = await db.get(ImportJob, import_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Import job not found")
    if not job.error_file:
        raise HTTPException(
            status_code=404, detail="No error CSV exists for this import job"
        )
    path = Path(job.error_file).resolve()
    if not path.is_file() or path.parent != _storage_dir():
        raise HTTPException(status_code=404, detail="Error CSV file not found")
    return path
