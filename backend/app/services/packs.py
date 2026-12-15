"""Server-side pack contents (`supplier_items.pack_qty_base`) and recomputation."""

import uuid
from decimal import Decimal

from fastapi import HTTPException
from sqlmodel import Session, select

from app.models import InventoryItem, PackPreviewEntry, SupplierItem, Unit
from app.services.units import UnitConversionError, pack_qty_base


def compute_pack_qty(
    session: Session,
    item: InventoryItem,
    inner_count: int,
    inner_qty: Decimal,
    inner_unit_id: uuid.UUID,
    unit_override: Unit | None = None,
) -> Decimal:
    inner_unit = (
        unit_override
        if unit_override and unit_override.id == inner_unit_id
        else session.get(Unit, inner_unit_id)
    )
    base_unit = session.get(Unit, item.base_unit_id)
    if inner_unit is None or not inner_unit.is_active:
        raise HTTPException(status_code=422, detail="Pack unit not found or inactive")
    try:
        return pack_qty_base(inner_count, inner_qty, inner_unit, item, base_unit)
    except UnitConversionError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


def recompute_for_unit(
    session: Session, unit: Unit, new_factor: Decimal | None = None, apply: bool = False
) -> list[PackPreviewEntry]:
    """Recalculate packs that use `unit`. With apply=False nothing is changed (preview)."""
    proposed = Unit.model_validate(
        unit, update={"factor_to_base": new_factor or unit.factor_to_base}
    )
    proposed.id = unit.id
    rows = session.exec(
        select(SupplierItem, InventoryItem)
        .join(InventoryItem, InventoryItem.id == SupplierItem.item_id)
        .where(SupplierItem.inner_unit_id == unit.id)
    ).all()
    entries = []
    for si, item in rows:
        new_qty = compute_pack_qty(
            session, item, si.inner_count, si.inner_qty, si.inner_unit_id, proposed
        )
        entries.append(
            PackPreviewEntry(
                supplier_item_id=si.id,
                item_code=item.code,
                item_name=item.name,
                old_pack_qty_base=si.pack_qty_base,
                new_pack_qty_base=new_qty,
            )
        )
        if apply:
            si.pack_qty_base = new_qty
            session.add(si)
    return entries


def recompute_for_item(session: Session, item: InventoryItem) -> None:
    for si in session.exec(
        select(SupplierItem).where(SupplierItem.item_id == item.id)
    ).all():
        si.pack_qty_base = compute_pack_qty(
            session, item, si.inner_count, si.inner_qty, si.inner_unit_id
        )
        session.add(si)
