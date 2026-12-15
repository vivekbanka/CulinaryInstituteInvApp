"""Supplier price history: prices are never overwritten. Adding a price closes the
current one on the new price's start date, in the caller's transaction."""

import uuid
from datetime import date
from decimal import Decimal

from sqlmodel import Session, col, or_, select

from app.models import SupplierItem, SupplierItemPrice


class PriceError(ValueError):
    pass


def add_price(
    session: Session,
    *,
    supplier_item_id: uuid.UUID,
    unit_price: Decimal,
    effective_from: date,
    user_id: uuid.UUID | None,
) -> SupplierItemPrice:
    # Lock the supplier item so two price changes can't interleave.
    session.exec(
        select(SupplierItem)
        .where(SupplierItem.id == supplier_item_id)
        .with_for_update()
    ).one()
    current = session.exec(
        select(SupplierItemPrice).where(
            SupplierItemPrice.supplier_item_id == supplier_item_id,
            col(SupplierItemPrice.effective_to).is_(None),
        )
    ).first()
    if current:
        if effective_from <= current.effective_from:
            raise PriceError(
                f"New price must start after the current price's start date ({current.effective_from.isoformat()})"
            )
        current.effective_to = effective_from
        current.updated_by_id = user_id
        session.add(current)
        session.flush()
    price = SupplierItemPrice(
        supplier_item_id=supplier_item_id,
        unit_price=unit_price,
        effective_from=effective_from,
        created_by_id=user_id,
    )
    session.add(price)
    return price


def price_on(
    session: Session, supplier_item_id: uuid.UUID, on: date | None = None
) -> Decimal | None:
    on = on or date.today()
    row = session.exec(
        select(SupplierItemPrice).where(
            SupplierItemPrice.supplier_item_id == supplier_item_id,
            SupplierItemPrice.effective_from <= on,
            or_(
                col(SupplierItemPrice.effective_to).is_(None),
                SupplierItemPrice.effective_to > on,
            ),
        )
    ).first()
    return row.unit_price if row else None
