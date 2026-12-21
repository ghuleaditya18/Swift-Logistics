from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import require_roles
from app.models.enums import UserRole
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
    CustomerLookupResponse,
    LocationConfigResponse,
    OrderCreate,
    OrderListResponse,
    OrderQuoteRequest,
    OrderQuoteResponse,
    OrderResponse,
    ReverseGeocodeResponse,
)
from app.services import orders_service
from app.services.audit_service import extract_request_metadata


router = APIRouter(
    prefix="/orders",
    tags=["Orders"],
)

staff_required = require_roles(UserRole.ADMIN, UserRole.DISPATCHER)


def get_distance_service() -> DistanceService:
    return build_distance_service()


def get_geocoding_service() -> GeocodingService:
    return build_geocoding_service()


@router.get("", response_model=OrderListResponse)
async def list_orders(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(staff_required),
):
    return await orders_service.list_orders(
        db=db,
        page=page,
        page_size=page_size,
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
