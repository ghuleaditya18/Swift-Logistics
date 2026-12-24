from __future__ import annotations

import csv
from dataclasses import dataclass
from decimal import Decimal
import hashlib
import io
import re
import uuid

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import OrderStatus, UserRole
from app.models.order import Order
from app.models.user import User
from app.providers.distance_provider import DistanceService, build_distance_service
from app.schemas.orders import (
    CsvImportConfirmResponse,
    CsvImportPreviewResponse,
    CsvImportRowPreview,
    CsvImportRowResult,
    OrderCreate,
    OrderResponse,
)
from app.schemas.settings import normalize_phone_number
from app.services.audit_service import record_audit_log
from app.services.orders_service import (
    _round_money,
    persist_new_order_in_session,
)
from app.services.pricing_service import (
    MONEY_QUANT,
    PricingBreakdown,
    calculate_order_pricing,
)
from app.services.settings_service import get_settings


MAX_CSV_FILE_BYTES = 2 * 1024 * 1024  # 2 MB
MAX_CSV_IMPORT_ROWS = 500

REQUIRED_CSV_HEADERS = (
    "customer_name",
    "customer_phone",
    "pickup_address",
    "pickup_lat",
    "pickup_lng",
    "drop_address",
    "drop_lat",
    "drop_lng",
    "category",
    "description",
    "weight_kg",
)

OPTIONAL_CSV_HEADERS = (
    "customer_email",
    "instructions",
)

ALLOWED_CSV_MIME_TYPES = frozenset(
    {
        "",
        "text/csv",
        "application/csv",
        "application/vnd.ms-excel",
        "text/plain",
        "application/octet-stream",
    }
)

WHITESPACE_RE = re.compile(r"\s+")


def _norm_text(value: str | None) -> str:
    if not value:
        return ""
    return WHITESPACE_RE.sub(" ", value.strip()).lower()


def _build_dedup_fingerprint(
    *,
    normalized_phone: str,
    pickup_address: str,
    drop_address: str,
    category_value: str,
    weight_kg: Decimal,
    description: str,
) -> tuple[str, str, str, str, str, str]:
    weight_norm = str(weight_kg.quantize(MONEY_QUANT))
    return (
        normalized_phone,
        _norm_text(pickup_address),
        _norm_text(drop_address),
        category_value.lower(),
        weight_norm,
        _norm_text(description),
    )


def _format_pydantic_errors(exc: ValidationError) -> list[str]:
    messages: list[str] = []
    for err in exc.errors():
        loc = [
            str(part)
            for part in err.get("loc", ())
            if str(part) not in ("__root__",)
        ]
        field_name = ".".join(loc) if loc else "row"
        msg = str(err.get("msg", "Invalid value."))
        if msg.startswith("Value error, "):
            msg = msg[len("Value error, ") :]
        messages.append(f"{field_name}: {msg}")
    return messages or ["Invalid row values."]


def _validate_csv_upload(
    *,
    filename: str | None,
    content_type: str | None,
    raw_bytes: bytes,
) -> tuple[str, str, str]:
    clean_name = (filename or "").strip()
    if not clean_name or not clean_name.lower().endswith(".csv"):
        raise HTTPException(
            status_code=422,
            detail="Only .csv files are accepted for bulk order import.",
        )

    clean_mime = (content_type or "").split(";", 1)[0].strip().lower()
    if clean_mime not in ALLOWED_CSV_MIME_TYPES:
        raise HTTPException(
            status_code=422,
            detail=f"Unsupported file MIME type '{clean_mime}' for CSV import.",
        )

    if len(raw_bytes) > MAX_CSV_FILE_BYTES:
        raise HTTPException(
            status_code=422,
            detail=(
                f"CSV file exceeds the maximum allowed size of "
                f"{MAX_CSV_FILE_BYTES // (1024 * 1024)} MB."
            ),
        )

    if not raw_bytes or not raw_bytes.strip():
        raise HTTPException(
            status_code=422,
            detail="Uploaded CSV file is empty.",
        )

    if (
        b"\x00" in raw_bytes
        or raw_bytes.startswith(b"PK\x03\x04")
        or raw_bytes.startswith(b"%PDF")
    ):
        raise HTTPException(
            status_code=422,
            detail="Uploaded file content is not a valid plain-text CSV.",
        )

    try:
        decoded = raw_bytes.decode("utf-8-sig", errors="strict")
    except UnicodeDecodeError as exc:
        raise HTTPException(
            status_code=422,
            detail="CSV file must be valid UTF-8 encoded text.",
        ) from exc

    checksum = hashlib.sha256(raw_bytes).hexdigest()
    return clean_name, checksum, decoded


def _parse_csv_rows(
    decoded_text: str,
) -> tuple[list[str], list[tuple[int, dict[str, str], list[str]]]]:
    try:
        reader = csv.reader(io.StringIO(decoded_text, newline=""))
        raw_rows = list(reader)
    except csv.Error as exc:
        raise HTTPException(
            status_code=422,
            detail=f"Malformed CSV syntax: {exc}",
        ) from exc

    non_empty_rows = [
        (idx, row)
        for idx, row in enumerate(raw_rows, start=1)
        if any(cell.strip() for cell in row)
    ]
    if not non_empty_rows:
        raise HTTPException(
            status_code=422,
            detail="Uploaded CSV file contains no data.",
        )

    _, header_cells = non_empty_rows[0]
    headers = [cell.strip().lower() for cell in header_cells]
    if any(not h for h in headers):
        raise HTTPException(
            status_code=422,
            detail="CSV header row contains empty column names.",
        )

    seen_headers: set[str] = set()
    duplicates: list[str] = []
    for h in headers:
        if h in seen_headers and h not in duplicates:
            duplicates.append(h)
        seen_headers.add(h)
    if duplicates:
        raise HTTPException(
            status_code=422,
            detail=f"Duplicate CSV header columns found: {', '.join(duplicates)}.",
        )

    missing_headers = [h for h in REQUIRED_CSV_HEADERS if h not in seen_headers]
    if missing_headers:
        raise HTTPException(
            status_code=422,
            detail=(
                "Missing required CSV columns: "
                + ", ".join(missing_headers)
                + "."
            ),
        )

    data_rows = non_empty_rows[1:]
    if not data_rows:
        raise HTTPException(
            status_code=422,
            detail="CSV file contains headers only and no order rows.",
        )

    if len(data_rows) > MAX_CSV_IMPORT_ROWS:
        raise HTTPException(
            status_code=422,
            detail=(
                f"CSV import supports a maximum of {MAX_CSV_IMPORT_ROWS} orders "
                f"per upload (received {len(data_rows)} rows)."
            ),
        )

    parsed_rows: list[tuple[int, dict[str, str], list[str]]] = []
    for csv_line_num, cells in data_rows:
        row_errors: list[str] = []
        if len(cells) > len(headers):
            row_errors.append(
                f"Row has {len(cells)} columns but header defines {len(headers)}."
            )
        row_dict: dict[str, str] = {}
        for col_idx, header in enumerate(headers):
            val = cells[col_idx].strip() if col_idx < len(cells) else ""
            row_dict[header] = val
        parsed_rows.append((csv_line_num, row_dict, row_errors))

    return headers, parsed_rows


@dataclass
class _EvaluatedImportRow:
    row_number: int
    status: str  # "valid" | "invalid" | "duplicate"
    payload: OrderCreate | None = None
    normalized_phone: str | None = None
    fingerprint: tuple[str, str, str, str, str, str] | None = None
    pricing: PricingBreakdown | None = None
    raw_name: str | None = None
    raw_phone: str | None = None
    raw_email: str | None = None
    raw_pickup: str | None = None
    raw_drop: str | None = None
    raw_category: str | None = None
    raw_weight: Decimal | None = None
    errors: list[str] | None = None
    duplicate_of: str | None = None


async def _evaluate_csv_import(
    db: AsyncSession,
    *,
    filename: str | None,
    content_type: str | None,
    raw_bytes: bytes,
    distance_service: DistanceService | None = None,
) -> tuple[str, str, str, object, list[_EvaluatedImportRow]]:
    clean_name, checksum, decoded = _validate_csv_upload(
        filename=filename,
        content_type=content_type,
        raw_bytes=raw_bytes,
    )
    _, parsed_rows = _parse_csv_rows(decoded)
    settings_row = await get_settings(db)
    svc = distance_service or build_distance_service()

    evaluated: list[_EvaluatedImportRow] = []
    candidate_phones: set[str] = set()

    # Phase 1: Validate syntax, normalization, and OrderCreate schema per row
    for row_number, row_dict, structural_errors in parsed_rows:
        raw_name = row_dict.get("customer_name") or None
        raw_phone = row_dict.get("customer_phone") or None
        raw_email = row_dict.get("customer_email") or None
        raw_pickup = row_dict.get("pickup_address") or None
        raw_drop = row_dict.get("drop_address") or None
        raw_cat = (row_dict.get("category") or "").strip().lower() or None

        parsed_weight: Decimal | None = None
        if row_dict.get("weight_kg"):
            try:
                parsed_weight = Decimal(row_dict["weight_kg"])
            except Exception:
                parsed_weight = None

        row_errors: list[str] = list(structural_errors)
        normalized_phone: str | None = None

        if not row_dict.get("customer_phone"):
            row_errors.append("customer_phone: Customer phone is required.")
        else:
            try:
                normalized_phone = normalize_phone_number(
                    row_dict["customer_phone"],
                    default_country_code=settings_row.country_code,
                )
            except ValueError as exc:
                row_errors.append(f"customer_phone: {exc}")

        candidate_payload = {
            "customer_name": row_dict.get("customer_name", ""),
            "customer_phone": normalized_phone or row_dict.get("customer_phone", ""),
            "customer_email": row_dict.get("customer_email") or None,
            "pickup_address": row_dict.get("pickup_address", ""),
            "pickup_lat": row_dict.get("pickup_lat", ""),
            "pickup_lng": row_dict.get("pickup_lng", ""),
            "drop_address": row_dict.get("drop_address", ""),
            "drop_lat": row_dict.get("drop_lat", ""),
            "drop_lng": row_dict.get("drop_lng", ""),
            "category": raw_cat or "",
            "description": row_dict.get("description", ""),
            "weight_kg": row_dict.get("weight_kg", ""),
            "instructions": row_dict.get("instructions") or None,
        }

        validated_obj: OrderCreate | None = None
        try:
            validated_obj = OrderCreate.model_validate(candidate_payload)
        except ValidationError as exc:
            row_errors.extend(_format_pydantic_errors(exc))

        if row_errors or validated_obj is None or not normalized_phone:
            evaluated.append(
                _EvaluatedImportRow(
                    row_number=row_number,
                    status="invalid",
                    raw_name=raw_name,
                    raw_phone=normalized_phone or raw_phone,
                    raw_email=raw_email,
                    raw_pickup=raw_pickup,
                    raw_drop=raw_drop,
                    raw_category=raw_cat,
                    raw_weight=parsed_weight,
                    errors=list(dict.fromkeys(row_errors)),
                )
            )
            continue

        fp = _build_dedup_fingerprint(
            normalized_phone=normalized_phone,
            pickup_address=validated_obj.pickup_address,
            drop_address=validated_obj.drop_address,
            category_value=validated_obj.category.value,
            weight_kg=validated_obj.weight_kg,
            description=validated_obj.description,
        )
        candidate_phones.add(normalized_phone)
        evaluated.append(
            _EvaluatedImportRow(
                row_number=row_number,
                status="valid",
                payload=validated_obj,
                normalized_phone=normalized_phone,
                fingerprint=fp,
                raw_name=validated_obj.customer_name,
                raw_phone=normalized_phone,
                raw_email=validated_obj.customer_email,
                raw_pickup=validated_obj.pickup_address,
                raw_drop=validated_obj.drop_address,
                raw_category=validated_obj.category.value,
                raw_weight=validated_obj.weight_kg,
                errors=[],
            )
        )

    # Phase 2: Query existing active non-cancelled DB orders once for duplicates
    existing_fingerprints: dict[tuple[str, str, str, str, str, str], str] = {}
    if candidate_phones:
        existing_rows = (
            await db.execute(
                select(
                    Order.number,
                    Order.customer_phone,
                    Order.pickup_address,
                    Order.drop_address,
                    Order.category,
                    Order.weight_kg,
                    Order.description,
                ).where(
                    Order.customer_phone.in_(candidate_phones),
                    Order.archived_at.is_(None),
                    Order.status != OrderStatus.CANCELLED,
                )
            )
        ).all()
        for (
            ord_num,
            ord_phone,
            ord_pickup,
            ord_drop,
            ord_cat,
            ord_weight,
            ord_desc,
        ) in existing_rows:
            fp = _build_dedup_fingerprint(
                normalized_phone=ord_phone,
                pickup_address=ord_pickup,
                drop_address=ord_drop,
                category_value=ord_cat.value,
                weight_kg=Decimal(ord_weight),
                description=ord_desc,
            )
            existing_fingerprints.setdefault(fp, ord_num)

    # Phase 3: Within-CSV + DB deduplication + distance/pricing calculation
    seen_csv_fingerprints: dict[tuple[str, str, str, str, str, str], int] = {}
    distance_cache: dict[tuple[str, str, str, str], Decimal] = {}

    for item in evaluated:
        if item.status != "valid" or item.fingerprint is None or item.payload is None:
            continue

        if item.fingerprint in existing_fingerprints:
            existing_num = existing_fingerprints[item.fingerprint]
            item.status = "duplicate"
            item.duplicate_of = existing_num
            item.errors = [
                f"Matches existing active order {existing_num} with identical "
                "customer phone, addresses, category, weight, and description."
            ]
            continue

        if item.fingerprint in seen_csv_fingerprints:
            first_row = seen_csv_fingerprints[item.fingerprint]
            item.status = "duplicate"
            item.duplicate_of = f"Row {first_row}"
            item.errors = [
                f"Duplicate of Row {first_row} in this CSV file."
            ]
            continue

        seen_csv_fingerprints[item.fingerprint] = item.row_number

        coord_key = (
            str(item.payload.pickup_lat),
            str(item.payload.pickup_lng),
            str(item.payload.drop_lat),
            str(item.payload.drop_lng),
        )
        try:
            distance_km = distance_cache.get(coord_key)
            if distance_km is None:
                dist_result = await svc.calculate_distance(
                    item.payload.pickup_lat,
                    item.payload.pickup_lng,
                    item.payload.drop_lat,
                    item.payload.drop_lng,
                )
                distance_km = dist_result.distance_km
                distance_cache[coord_key] = distance_km

            item.pricing = calculate_order_pricing(
                distance_km=distance_km,
                weight_kg=item.payload.weight_kg,
                settings_row=settings_row,
            )
        except Exception as exc:
            item.status = "invalid"
            item.errors = [f"Unable to calculate distance/pricing: {exc}"]

    return clean_name, checksum, settings_row.currency_code, settings_row, evaluated


async def preview_csv_import(
    db: AsyncSession,
    *,
    filename: str | None,
    content_type: str | None,
    raw_bytes: bytes,
    actor: User,
    distance_service: DistanceService | None = None,
) -> CsvImportPreviewResponse:
    if actor.role not in (UserRole.ADMIN, UserRole.DISPATCHER):
        raise HTTPException(
            status_code=403,
            detail="Only Admin and Dispatcher users can preview CSV imports.",
        )

    clean_name, checksum, currency_code, _, evaluated = await _evaluate_csv_import(
        db,
        filename=filename,
        content_type=content_type,
        raw_bytes=raw_bytes,
        distance_service=distance_service,
    )

    valid_count = sum(1 for item in evaluated if item.status == "valid")
    invalid_count = sum(1 for item in evaluated if item.status == "invalid")
    duplicate_count = sum(1 for item in evaluated if item.status == "duplicate")

    est_subtotal = _round_money(
        sum(
            (item.pricing.subtotal for item in evaluated if item.pricing is not None),
            Decimal("0.00"),
        )
    )
    est_tax = _round_money(
        sum(
            (item.pricing.tax for item in evaluated if item.pricing is not None),
            Decimal("0.00"),
        )
    )
    est_final_total = _round_money(
        sum(
            (
                item.pricing.final_total
                for item in evaluated
                if item.pricing is not None
            ),
            Decimal("0.00"),
        )
    )

    rows_out = [
        CsvImportRowPreview(
            row_number=item.row_number,
            status=item.status,
            customer_name=item.raw_name,
            customer_phone=item.raw_phone,
            customer_email=item.raw_email,
            pickup_address=item.raw_pickup,
            drop_address=item.raw_drop,
            category=item.raw_category,
            weight_kg=item.raw_weight,
            distance_km=item.pricing.distance_km if item.pricing else None,
            subtotal=item.pricing.subtotal if item.pricing else None,
            tax=item.pricing.tax if item.pricing else None,
            final_total=item.pricing.final_total if item.pricing else None,
            currency_code=currency_code if item.pricing else None,
            errors=item.errors or [],
            duplicate_of=item.duplicate_of,
        )
        for item in evaluated
    ]

    return CsvImportPreviewResponse(
        filename=clean_name,
        checksum=checksum,
        total_rows=len(evaluated),
        valid_count=valid_count,
        invalid_count=invalid_count,
        duplicate_count=duplicate_count,
        estimated_subtotal=est_subtotal,
        estimated_tax=est_tax,
        estimated_final_total=est_final_total,
        currency_code=currency_code,
        rows=rows_out,
    )


async def confirm_csv_import(
    db: AsyncSession,
    *,
    filename: str | None,
    content_type: str | None,
    raw_bytes: bytes,
    actor: User,
    expected_checksum: str | None = None,
    distance_service: DistanceService | None = None,
    ip_address: str | None = None,
    request_id: str | None = None,
) -> CsvImportConfirmResponse:
    if actor.role not in (UserRole.ADMIN, UserRole.DISPATCHER):
        raise HTTPException(
            status_code=403,
            detail="Only Admin and Dispatcher users can import orders.",
        )

    clean_name, checksum, currency_code, settings_row, evaluated = (
        await _evaluate_csv_import(
            db,
            filename=filename,
            content_type=content_type,
            raw_bytes=raw_bytes,
            distance_service=distance_service,
        )
    )

    if expected_checksum and expected_checksum.strip().lower() != checksum:
        raise HTTPException(
            status_code=422,
            detail=(
                "Uploaded CSV file changed since preview. "
                "Please re-run preview before confirming import."
            ),
        )

    valid_count = sum(1 for item in evaluated if item.status == "valid")
    invalid_count = sum(1 for item in evaluated if item.status == "invalid")
    duplicate_count = sum(1 for item in evaluated if item.status == "duplicate")

    imported_orders: list[OrderResponse] = []
    row_results: list[CsvImportRowResult] = []
    imported_count = 0
    failed_count = 0
    skipped_duplicate_count = duplicate_count

    for item in evaluated:
        if item.status == "invalid":
            failed_count += 1
            row_results.append(
                CsvImportRowResult(
                    row_number=item.row_number,
                    status="invalid",
                    customer_name=item.raw_name,
                    customer_phone=item.raw_phone,
                    errors=item.errors or ["Invalid order row."],
                )
            )
            continue

        if item.status == "duplicate":
            row_results.append(
                CsvImportRowResult(
                    row_number=item.row_number,
                    status="duplicate",
                    customer_name=item.raw_name,
                    customer_phone=item.raw_phone,
                    errors=item.errors or ["Duplicate order row."],
                    duplicate_of=item.duplicate_of,
                )
            )
            continue

        assert item.payload is not None
        assert item.normalized_phone is not None
        assert item.pricing is not None
        assert item.fingerprint is not None

        try:
            async with db.begin_nested():
                # Re-verify duplicate inside isolated savepoint before persisting
                concurrent_candidates = (
                    await db.execute(
                        select(
                            Order.number,
                            Order.customer_phone,
                            Order.pickup_address,
                            Order.drop_address,
                            Order.category,
                            Order.weight_kg,
                            Order.description,
                        ).where(
                            Order.customer_phone == item.normalized_phone,
                            Order.archived_at.is_(None),
                            Order.status != OrderStatus.CANCELLED,
                        )
                    )
                ).all()
                matched_existing_num = None
                for (
                    ord_num,
                    ord_phone,
                    ord_pickup,
                    ord_drop,
                    ord_cat,
                    ord_weight,
                    ord_desc,
                ) in concurrent_candidates:
                    if (
                        _build_dedup_fingerprint(
                            normalized_phone=ord_phone,
                            pickup_address=ord_pickup,
                            drop_address=ord_drop,
                            category_value=ord_cat.value,
                            weight_kg=Decimal(ord_weight),
                            description=ord_desc,
                        )
                        == item.fingerprint
                    ):
                        matched_existing_num = ord_num
                        break

                if matched_existing_num is not None:
                    raise HTTPException(
                        status_code=409,
                        detail=(
                            f"Concurrent duplicate detected: matches active order "
                            f"{matched_existing_num}."
                        ),
                    )

                created_order = await persist_new_order_in_session(
                    db,
                    payload=item.payload,
                    normalized_phone=item.normalized_phone,
                    pricing=item.pricing,
                    settings_row=settings_row,
                    actor=actor,
                    event_reason=f"Order imported from CSV ({clean_name}).",
                    audit_description_prefix="CSV imported order",
                    ip_address=ip_address,
                    request_id=request_id,
                )
                await db.flush()

            order_resp = OrderResponse.model_validate(created_order).model_copy(
                update={
                    "tax_rate": item.pricing.tax_rate,
                    "tax": item.pricing.tax,
                    "final_total": item.pricing.final_total,
                }
            )
            imported_orders.append(order_resp)
            imported_count += 1
            row_results.append(
                CsvImportRowResult(
                    row_number=item.row_number,
                    status="imported",
                    order_id=created_order.id,
                    order_number=created_order.number,
                    tracking_code=created_order.tracking_code,
                    customer_name=created_order.customer_name,
                    customer_phone=created_order.customer_phone,
                    subtotal=item.pricing.subtotal,
                    final_total=item.pricing.final_total,
                )
            )
        except HTTPException as exc:
            if exc.status_code == 409 and "Concurrent duplicate" in str(exc.detail):
                skipped_duplicate_count += 1
                row_results.append(
                    CsvImportRowResult(
                        row_number=item.row_number,
                        status="duplicate",
                        customer_name=item.raw_name,
                        customer_phone=item.raw_phone,
                        errors=[str(exc.detail)],
                    )
                )
            else:
                failed_count += 1
                row_results.append(
                    CsvImportRowResult(
                        row_number=item.row_number,
                        status="failed",
                        customer_name=item.raw_name,
                        customer_phone=item.raw_phone,
                        errors=[str(exc.detail)],
                    )
                )
        except IntegrityError:
            failed_count += 1
            row_results.append(
                CsvImportRowResult(
                    row_number=item.row_number,
                    status="failed",
                    customer_name=item.raw_name,
                    customer_phone=item.raw_phone,
                    errors=["Database conflict while creating order."],
                )
            )
        except Exception as exc:
            failed_count += 1
            row_results.append(
                CsvImportRowResult(
                    row_number=item.row_number,
                    status="failed",
                    customer_name=item.raw_name,
                    customer_phone=item.raw_phone,
                    errors=[f"Failed to import row: {exc}"],
                )
            )

    await record_audit_log(
        db,
        actor=actor,
        module="Orders",
        action="CSV_IMPORT",
        entity_type="order_import",
        entity_id=uuid.UUID(checksum[:32]),
        description=(
            f"CSV import processed {len(evaluated)} rows from {clean_name}: "
            f"{imported_count} imported, {skipped_duplicate_count} duplicate, "
            f"{failed_count} failed/invalid."
        ),
        old_values=None,
        new_values={
            "filename": clean_name,
            "checksum": checksum[:16],
            "total_rows": len(evaluated),
            "imported_count": imported_count,
            "duplicate_count": skipped_duplicate_count,
            "failed_count": failed_count,
        },
        ip_address=ip_address,
        request_id=request_id,
    )
    await db.commit()

    return CsvImportConfirmResponse(
        filename=clean_name,
        checksum=checksum,
        total_rows=len(evaluated),
        valid_count=valid_count,
        invalid_count=invalid_count,
        duplicate_count=duplicate_count,
        imported_count=imported_count,
        failed_count=failed_count,
        skipped_duplicate_count=skipped_duplicate_count,
        currency_code=currency_code,
        imported_orders=imported_orders,
        row_results=row_results,
    )
