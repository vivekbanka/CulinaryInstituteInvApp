"""Unit conversion and pack rounding. Plain functions, Decimal arithmetic only.

Base units: mass → g, volume → ml, count → piece. Mass and volume convert only
through an item's density (g per ml); count never converts to mass or volume.
"""

from decimal import ROUND_CEILING, Decimal

from app.models import Dimension, InventoryItem, Unit

DEFAULT_DENSITY = Decimal(1)


class UnitConversionError(ValueError):
    pass


def to_base(
    qty: Decimal,
    unit: Unit,
    target_dimension: Dimension | str,
    density: Decimal | None = None,
) -> Decimal:
    """Convert qty in `unit` to the base unit of `target_dimension`."""
    target = Dimension(target_dimension)
    source = Dimension(unit.dimension)
    base_qty = Decimal(qty) * Decimal(unit.factor_to_base)
    if source == target:
        return base_qty
    d = Decimal(density) if density else DEFAULT_DENSITY
    if source == Dimension.mass and target == Dimension.volume:
        return base_qty / d  # g → ml
    if source == Dimension.volume and target == Dimension.mass:
        return base_qty * d  # ml → g
    raise UnitConversionError(
        f"Can't convert {source.value} ({unit.code}) to {target.value}"
    )


def from_base(qty_base: Decimal, unit: Unit) -> Decimal:
    """Express a base-unit quantity in `unit` (same dimension)."""
    return Decimal(qty_base) / Decimal(unit.factor_to_base)


def pack_qty_base(
    inner_count: int,
    inner_qty: Decimal,
    inner_unit: Unit,
    item: InventoryItem,
    item_base_unit: Unit,
) -> Decimal:
    """Contents of one pack in the item's base unit."""
    per_inner = to_base(
        inner_qty, inner_unit, item_base_unit.dimension, item.density_g_per_ml
    )
    result = Decimal(inner_count) * per_inner
    if result <= 0:
        raise UnitConversionError("Pack contents must be greater than zero")
    return result


def packs_needed(
    need_base: Decimal,
    pack_base: Decimal,
    min_order_packs: Decimal = Decimal(1),
    order_increment: Decimal = Decimal(1),
) -> Decimal:
    """Packs to order: ceil(need ÷ pack) rounded up to the increment, never below the minimum.

    Returns 0 when nothing is needed.
    """
    need_base, pack_base = Decimal(need_base), Decimal(pack_base)
    if need_base <= 0:
        return Decimal(0)
    if pack_base <= 0:
        raise UnitConversionError("Pack contents must be greater than zero")
    inc = Decimal(order_increment)
    steps = (need_base / pack_base / inc).to_integral_value(rounding=ROUND_CEILING)
    packs = steps * inc
    return max(packs, Decimal(min_order_packs)).normalize()


def describe_pack(
    inner_count: int, inner_qty: Decimal, inner_unit_code: str, pack_type_code: str
) -> str:
    """Human label, e.g. 'case 12 × 3 oz', 'bag 50 lb'."""
    qty = f"{Decimal(inner_qty).normalize():f}"
    contents = (
        f"{qty} {inner_unit_code}"
        if inner_count == 1
        else f"{inner_count} × {qty} {inner_unit_code}"
    )
    return f"{pack_type_code} {contents}"
