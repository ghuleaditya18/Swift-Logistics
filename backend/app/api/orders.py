from datetime import date
from decimal import Decimal
import json
from typing import Literal
from uuid import UUID

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    UploadFile,
    status,
)
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.datastructures import UploadFile as StarletteUploadFile

from app.core.database import get_db
from app.core.dependencies import require_roles
from app.models.enums import OrderCategory, OrderStatus, UserRole
from app.models.user import User
from app.providers.distance_provider import (
    DistanceService,
    build_distance_service,
    validate_coordinates,
)
from app.providers.geocoding_provider import (
    GeocodingService,
    build_geocoding_service,
)
from app.schemas.orders import (
    AddressSearchResponse,
    AddressSuggestionItem,
    CsvImportConfirmResponse,
    CsvImportPreviewResponse,
    CustomerLookupResponse,
    DriverOptionsResponse,
    LocationConfigResponse,
    OrderArchiveRequest,
    OrderAssignRequest,
    OrderBulkArchiveRequest,
    OrderBulkArchiveResponse,
    OrderCreate,
    OrderDetailResponse,
    OrderEventsResponse,
    OrderListResponse,
    OrderQuoteRequest,
    OrderQuoteResponse,
    OrderResponse,
    OrderStatusTransitionResponse,
    OrderStatusUpdateRequest,
    OrderUpdate,
    ReverseGeocodeResponse,
)
from app.services import assignment_service, order_import_service, orders_service
from app.services.audit_service import extract_request_metadata


router = APIRouter(
    prefix="/orders",
    tags=["Orders"],
)

staff_required = require_roles(UserRole.ADMIN, UserRole.DISPATCHER)
order_access_required = require_roles(
    UserRole.ADMIN,
    UserRole.DISPATCHER,
    UserRole.DRIVER,
)


def get_distance_service() -> DistanceService:
    return build_distance_service()


def get_geocoding_service() -> GeocodingService:
    return build_geocoding_service()


@router.get("", response_model=OrderListResponse)
async def list_orders(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    q: str | None = Query(None, max_length=120),
    status: OrderStatus | None = Query(None),
    driver_id: UUID | None = Query(None),
    from_date: date | None = Query(None),
    to_date: date | None = Query(None),
    category: OrderCategory | None = Query(None),
    archived: bool = Query(False),
    sort_by: str = Query("created_at", max_length=32),
    sort_order: Literal["asc", "desc"] = Query("desc"),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(order_access_required),
):
    return await orders_service.list_orders(
        db=db,
        actor=current_user,
        page=page,
        page_size=page_size,
        q=q,
        status=status,
        driver_id=driver_id,
        from_date=from_date,
        to_date=to_date,
        category=category,
        archived=archived,
        sort_by=sort_by,
        sort_order=sort_order,
    )


@router.get("/drivers", response_model=DriverOptionsResponse)
async def list_order_drivers(
    only_assignable: bool = Query(False),
    include_inactive: bool = Query(False),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(staff_required),
):
    return await orders_service.list_driver_options(
        db=db,
        only_assignable=only_assignable,
        include_inactive=include_inactive,
    )


@router.post("/quote", response_model=OrderQuoteResponse)
async def quote_order(
    payload: OrderQuoteRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(staff_required),
    distance_service: DistanceService = Depends(get_distance_service),
):
    return await orders_service.get_order_quote(
        db=db,
        payload=payload,
        distance_service=distance_service,
    )


@router.get("/customers/lookup", response_model=CustomerLookupResponse)
async def lookup_customer(
    phone: str = Query(..., min_length=4, max_length=25),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(staff_required),
):
    return await orders_service.lookup_customer_by_phone(
        db=db,
        raw_phone=phone,
    )


@router.get("/locations/config", response_model=LocationConfigResponse)
async def get_location_config(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(staff_required),
):
    return await orders_service.get_location_config(db=db)


@router.get("/locations/search", response_model=AddressSearchResponse)
async def search_locations(
    q: str = Query(..., min_length=2, max_length=200),
    limit: int = Query(5, ge=1, le=10),
    mode: Literal["autocomplete", "search"] = Query("autocomplete"),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(staff_required),
    geocoding_service: GeocodingService = Depends(get_geocoding_service),
):
    cfg = await orders_service.get_location_config(db=db)
    result = await geocoding_service.search_addresses(
        q,
        limit=limit,
        country_codes=cfg.region_codes,
        mode=mode,
    )
    return AddressSearchResponse(
        configured=result.configured,
        provider=result.provider,
        suggestions=[
            AddressSuggestionItem(
                address=item.address,
                lat=item.lat,
                lng=item.lng,
                place_id=item.place_id,
                primary_text=item.primary_text,
                secondary_text=item.secondary_text,
            )
            for item in result.suggestions
        ],
        message=result.message,
    )


@router.get("/locations/reverse", response_model=ReverseGeocodeResponse)
async def reverse_geocode_location(
    lat: Decimal = Query(...),
    lon: Decimal = Query(...),
    current_user: User = Depends(staff_required),
    geocoding_service: GeocodingService = Depends(get_geocoding_service),
):
    try:
        v_lat, v_lon = validate_coordinates(lat, lon, label="location")
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    result = await geocoding_service.reverse_geocode(v_lat, v_lon)
    return ReverseGeocodeResponse(
        found=result.found,
        address=result.address,
        lat=result.lat,
        lng=result.lng,
        place_id=result.place_id,
        provider=result.provider,
        message=result.message,
    )


async def _read_csv_upload_bytes(file: UploadFile) -> bytes:
    return await file.read(order_import_service.MAX_CSV_FILE_BYTES + 1)


@router.post(
    "/import/preview",
    response_model=CsvImportPreviewResponse,
)
async def preview_orders_csv_import(
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(staff_required),
    distance_service: DistanceService = Depends(get_distance_service),
):
    raw_bytes = await _read_csv_upload_bytes(file)
    return await order_import_service.preview_csv_import(
        db=db,
        filename=file.filename,
        content_type=file.content_type,
        raw_bytes=raw_bytes,
        actor=current_user,
        distance_service=distance_service,
    )


@router.post(
    "/import/confirm",
    response_model=CsvImportConfirmResponse,
)
async def confirm_orders_csv_import(
    request: Request,
    file: UploadFile = File(...),
    expected_checksum: str | None = Form(default=None),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(staff_required),
    distance_service: DistanceService = Depends(get_distance_service),
):
    raw_bytes = await _read_csv_upload_bytes(file)
    ip_address, request_id = extract_request_metadata(request)
    return await order_import_service.confirm_csv_import(
        db=db,
        filename=file.filename,
        content_type=file.content_type,
        raw_bytes=raw_bytes,
        actor=current_user,
        expected_checksum=expected_checksum,
        distance_service=distance_service,
        ip_address=ip_address,
        request_id=request_id,
    )


@router.post(
    "/import",
    response_model=CsvImportPreviewResponse | CsvImportConfirmResponse,
)
async def import_orders_csv(
    request: Request,
    file: UploadFile = File(...),
    dry_run: bool = Query(True),
    expected_checksum: str | None = Form(default=None),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(staff_required),
    distance_service: DistanceService = Depends(get_distance_service),
):
    raw_bytes = await _read_csv_upload_bytes(file)
    if dry_run:
        return await order_import_service.preview_csv_import(
            db=db,
            filename=file.filename,
            content_type=file.content_type,
            raw_bytes=raw_bytes,
            actor=current_user,
            distance_service=distance_service,
        )
    ip_address, request_id = extract_request_metadata(request)
    return await order_import_service.confirm_csv_import(
        db=db,
        filename=file.filename,
        content_type=file.content_type,
        raw_bytes=raw_bytes,
        actor=current_user,
        expected_checksum=expected_checksum,
        distance_service=distance_service,
        ip_address=ip_address,
        request_id=request_id,
    )


@router.post(
    "",
    response_model=OrderResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_order(
    payload: OrderCreate,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(staff_required),
    distance_service: DistanceService = Depends(get_distance_service),
):
    ip_address, request_id = extract_request_metadata(request)
    return await orders_service.create_order(
        db=db,
        payload=payload,
        actor=current_user,
        distance_service=distance_service,
        ip_address=ip_address,
        request_id=request_id,
    )


async def _parse_status_update_request(
    request: Request,
) -> tuple[
    OrderStatusUpdateRequest,
    bytes | None,
    str | None,
    str | None,
]:
    content_type = (request.headers.get("content-type") or "").lower()
    proof_bytes: bytes | None = None
    proof_filename: str | None = None
    proof_content_type: str | None = None

    if "multipart/form-data" in content_type or (
        "application/x-www-form-urlencoded" in content_type
    ):
        form = await request.form()
        raw_data: dict[str, object] = {}
        for key in (
            "status",
            "reason",
            "driver_id",
            "receiver_name",
            "proof_type",
            "lat",
            "lng",
            "expected_version",
        ):
            val = form.get(key)
            if val is not None and not isinstance(val, UploadFile):
                text_val = str(val).strip()
                if text_val != "":
                    raw_data[key] = text_val

        upload = form.get("proof_file") or form.get("file")
        if isinstance(upload, StarletteUploadFile):
            proof_filename = upload.filename
            proof_content_type = upload.content_type
            proof_bytes = await upload.read(
                orders_service.MAX_PROOF_FILE_BYTES + 1
            )
    else:
        raw_body = await request.body()
        if not raw_body:
            raw_data = {}
        else:
            try:
                parsed = json.loads(raw_body)
            except ValueError as exc:
                raise HTTPException(
                    status_code=400,
                    detail="Malformed JSON request body.",
                ) from exc
            if not isinstance(parsed, dict):
                raise HTTPException(
                    status_code=400,
                    detail="Request body must be a JSON object.",
                )
            raw_data = parsed

    try:
        payload = OrderStatusUpdateRequest.model_validate(raw_data)
    except ValidationError as exc:
        raise RequestValidationError(exc.errors()) from exc

    return payload, proof_bytes, proof_filename, proof_content_type


@router.post(
    "/{order_id}/assign",
    response_model=OrderStatusTransitionResponse,
)
async def assign_order_driver(
    order_id: UUID,
    payload: OrderAssignRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(staff_required),
):
    ip_address, request_id = extract_request_metadata(request)
    return await assignment_service.assign_driver(
        db=db,
        order_id=order_id,
        payload=payload,
        actor=current_user,
        ip_address=ip_address,
        request_id=request_id,
    )


@router.post(
    "/{order_id}/status",
    response_model=OrderStatusTransitionResponse,
)
async def update_order_status(
    order_id: UUID,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(order_access_required),
):
    payload, proof_bytes, proof_filename, proof_content_type = (
        await _parse_status_update_request(request)
    )
    ip_address, request_id = extract_request_metadata(request)
    return await orders_service.transition_order_status(
        db=db,
        order_id=order_id,
        payload=payload,
        actor=current_user,
        proof_bytes=proof_bytes,
        proof_filename=proof_filename,
        proof_content_type=proof_content_type,
        ip_address=ip_address,
        request_id=request_id,
    )


@router.post(
    "/bulk-archive",
    response_model=OrderBulkArchiveResponse,
)
async def bulk_archive_orders(
    payload: OrderBulkArchiveRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(staff_required),
):
    ip_address, request_id = extract_request_metadata(request)
    return await orders_service.bulk_archive_orders(
        db=db,
        payload=payload,
        actor=current_user,
        ip_address=ip_address,
        request_id=request_id,
    )


@router.patch(
    "/{order_id}",
    response_model=OrderResponse,
)
async def update_order(
    order_id: UUID,
    payload: OrderUpdate,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(staff_required),
    distance_service: DistanceService = Depends(get_distance_service),
):
    ip_address, request_id = extract_request_metadata(request)
    return await orders_service.update_order(
        db=db,
        order_id=order_id,
        payload=payload,
        actor=current_user,
        distance_service=distance_service,
        ip_address=ip_address,
        request_id=request_id,
    )


@router.post(
    "/{order_id}/archive",
    response_model=OrderResponse,
)
async def archive_order(
    order_id: UUID,
    request: Request,
    payload: OrderArchiveRequest | None = None,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(staff_required),
):
    ip_address, request_id = extract_request_metadata(request)
    return await orders_service.archive_order(
        db=db,
        order_id=order_id,
        payload=payload,
        actor=current_user,
        ip_address=ip_address,
        request_id=request_id,
    )


@router.post(
    "/{order_id}/restore",
    response_model=OrderResponse,
)
async def restore_order(
    order_id: UUID,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(staff_required),
):
    ip_address, request_id = extract_request_metadata(request)
    return await orders_service.restore_order(
        db=db,
        order_id=order_id,
        actor=current_user,
        ip_address=ip_address,
        request_id=request_id,
    )


@router.get(
    "/{order_id}",
    response_model=OrderDetailResponse,
)
async def get_order_detail(
    order_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(order_access_required),
):
    return await orders_service.get_order_detail(
        db=db,
        order_id=order_id,
        actor=current_user,
    )


@router.get(
    "/{order_id}/events",
    response_model=OrderEventsResponse,
)
async def get_order_events(
    order_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(order_access_required),
):
    return await orders_service.list_order_events(
        db=db,
        order_id=order_id,
        actor=current_user,
    )


@router.get("/{order_id}/proof")
async def get_order_proof(
    order_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(staff_required),
):
    file_path, media_type, download_name = (
        await orders_service.get_order_proof_file(
            db=db,
            order_id=order_id,
            actor=current_user,
        )
    )
    return FileResponse(
        path=file_path,
        media_type=media_type,
        headers={
            "Content-Disposition": f'inline; filename="{download_name}"',
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )
