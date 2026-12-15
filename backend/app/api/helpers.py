"""Small shared helpers for routes."""

from typing import Any, TypeVar

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session

T = TypeVar("T")

# Constraint name -> message shown to the user on a 409.
CONSTRAINT_MESSAGES = {
    "uq_units_code": "A unit with this code already exists",
    "uq_pack_types_code": "A pack type with this code already exists",
    "uq_unit_aliases_alias": "This alias already exists",
    "ck_unit_aliases_one_target": "An alias must point to exactly one unit or one pack type",
    "uq_inventory_items_code": "An item with this code already exists",
    "uq_supplier_items_supplier_item": "This supplier is already linked to the item",
    "uq_supplier_items_one_primary": "The item already has a priority-1 supplier",
    "uq_suppliers_code": "A supplier with this code already exists",
    "uq_prices_one_current": "The supplier item already has a current price",
}


def get_or_404(session: Session, model: type[T], obj_id: Any, label: str) -> T:
    obj = session.get(model, obj_id)
    if obj is None:
        raise HTTPException(status_code=404, detail=f"{label} not found")
    return obj


def commit_or_409(session: Session) -> None:
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        name = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
        detail = CONSTRAINT_MESSAGES.get(
            name or "", "The change conflicts with existing data"
        )
        raise HTTPException(status_code=409, detail=detail) from exc
