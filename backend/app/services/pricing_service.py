from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.settings import Settings
from app.services.settings_service import get_settings


MONEY_QUANT = Decimal("0.01")
TAX_RATE_QUANT = Decimal("0.0001")


def _round_money(value: Decimal) -> Decimal:
    return value.quantize(MONEY_QUANT, rounding=ROUND_HALF_UP)


@dataclass(frozen=True, slots=True)
class PricingBreakdown:
    currency_code: str
    distance_km: Decimal
    base_amount: Decimal
    rate_per_km: Decimal
    distance_amount: Decimal
    free_weight_kg: Decimal
    weight_kg: Decimal
    rate_per_kg: Decimal
    weight_amount: Decimal
    subtotal: Decimal
    tax_rate: Decimal
    tax: Decimal
    final_total: Decimal


def validate_pricing_settings(settings_row: Settings) -> None:
    non_negative = (
        ("base_amount", settings_row.base_amount),
        ("rate_per_km", settings_row.rate_per_km),
        ("free_weight_kg", settings_row.free_weight_kg),
        ("rate_per_kg", settings_row.rate_per_kg),
    )
    for field_name, raw_val in non_negative:
        if raw_val is None or Decimal(raw_val) < Decimal("0"):
            raise ValueError(f"Settings field '{field_name}' must be non-negative.")

    tax_rate = settings_row.tax_rate
    if (
        tax_rate is None
        or Decimal(tax_rate) < Decimal("0")
        or Decimal(tax_rate) > Decimal("1")
    ):
        raise ValueError("Settings field 'tax_rate' must be between 0 and 1.")


def calculate_order_pricing(
    *,
    distance_km: Decimal | float | str,
    weight_kg: Decimal | float | str,
    settings_row: Settings,
) -> PricingBreakdown:
    """Compute Decimal ROUND_HALF_UP order pricing from database Settings."""
    validate_pricing_settings(settings_row)

    dist = Decimal(str(distance_km)).quantize(MONEY_QUANT, rounding=ROUND_HALF_UP)
    weight = Decimal(str(weight_kg)).quantize(MONEY_QUANT, rounding=ROUND_HALF_UP)

    if not dist.is_finite() or dist < Decimal("0"):
        raise ValueError("Distance must be a non-negative finite number.")
    if not weight.is_finite() or weight <= Decimal("0"):
        raise ValueError("Weight must be greater than zero.")

    base_amount = _round_money(Decimal(settings_row.base_amount))
    rate_per_km = _round_money(Decimal(settings_row.rate_per_km))
    free_weight_kg = _round_money(Decimal(settings_row.free_weight_kg))
    rate_per_kg = _round_money(Decimal(settings_row.rate_per_kg))
    tax_rate = Decimal(settings_row.tax_rate).quantize(
        TAX_RATE_QUANT, rounding=ROUND_HALF_UP
    )

    distance_amount = _round_money(dist * rate_per_km)
    extra_weight = max(Decimal("0.00"), weight - free_weight_kg)
    weight_amount = _round_money(extra_weight * rate_per_kg)

    subtotal = _round_money(base_amount + distance_amount + weight_amount)
    tax = _round_money(subtotal * tax_rate)
    final_total = _round_money(subtotal + tax)

    return PricingBreakdown(
        currency_code=settings_row.currency_code,
        distance_km=dist,
        base_amount=base_amount,
        rate_per_km=rate_per_km,
        distance_amount=distance_amount,
        free_weight_kg=free_weight_kg,
        weight_kg=weight,
        rate_per_kg=rate_per_kg,
        weight_amount=weight_amount,
        subtotal=subtotal,
        tax_rate=tax_rate,
        tax=tax,
        final_total=final_total,
    )


async def quote_order_pricing(
    db: AsyncSession,
    *,
    distance_km: Decimal | float | str,
    weight_kg: Decimal | float | str,
) -> PricingBreakdown:
    settings_row = await get_settings(db)
    return calculate_order_pricing(
        distance_km=distance_km,
        weight_kg=weight_kg,
        settings_row=settings_row,
    )
