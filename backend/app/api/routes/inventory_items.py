import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import col, select

from app.api.deps import CurrentUser, SessionDep
from app.api.helpers import commit_or_409, get_or_404
from app.api.listing import apply_search, apply_sorting, paginate
from app.api.permissions import has_any_permission, has_permission
from app.models import (
    InventoryItem,
    InventoryItemCreate,
    InventoryItemPublic,
    InventoryItemsPublic,
    InventoryItemUpdate,
    ItemLevelRule,
    ItemLevelsUpdate,
    ItemSubCategory,
    Message,
    PackType,
    SupplierItem,
    SupplierItemCreate,
    SupplierItemPrice,
    SupplierItemPriceCreate,
    SupplierItemPricePublic,
    SupplierItemPricesPublic,
    SupplierItemPublic,
    SupplierItemsPublic,
    SupplierItemUpdate,
    Suppliers,
    Unit,
)
from app.services.academic import item_levels, set_item_levels
from app.services.packs import compute_pack_qty, recompute_for_item
from app.services.prices import PriceError, add_price, price_on
from app.services.units import describe_pack

router = APIRouter(tags=["InventoryItem"])
WRITE = [Depends(has_permission("master_data:write"))]
PRICES = [Depends(has_permission("prices:write"))]
LEVELS = [Depends(has_any_permission(["master_data:write", "academic:write"]))]


def _item_public(session: SessionDep, item: InventoryItem) -> InventoryItemPublic:
    unit = session.get(Unit, item.base_unit_id)
    return InventoryItemPublic.model_validate(
        item,
        update={
            "base_unit_code": unit.code if unit else None,
            "levels": item_levels(session, [item.id])[item.id],
        },
    )


def _supplier_item_public(session: SessionDep, si: SupplierItem) -> SupplierItemPublic:
    unit = session.get(Unit, si.inner_unit_id)
    pack = session.get(PackType, si.pack_type_id)
    display = (
        describe_pack(si.inner_count, si.inner_qty, unit.code, pack.code)
        if unit and pack
        else None
    )
    return SupplierItemPublic.model_validate(
        si, update={"pack_display": display, "current_price": price_on(session, si.id)}
    )


# --- Items ---------------------------------------------------------------------
@router.get("/inventory-items/", response_model=InventoryItemsPublic)
def read_inventory_items(
    session: SessionDep,
    _current_user: CurrentUser,
    skip: int = 0,
    limit: int = 100,
    search: str | None = None,
    item_subcategory_id: uuid.UUID | None = None,
    include_inactive: bool = False,
    level: int | None = None,
    sortBy: str | None = "name",
    sortOrder: str = "asc",
) -> Any:
    query = session.query(InventoryItem)
    if not include_inactive:
        query = query.filter(col(InventoryItem.is_active).is_(True))
    if item_subcategory_id:
        query = query.filter(InventoryItem.item_subcategory_id == item_subcategory_id)
    if level is not None:
        # Allowed at this course level: no active rules (every level) or a rule for it.
        ruled = select(ItemLevelRule.item_id).where(
            col(ItemLevelRule.is_active).is_(True)
        )
        allowed = select(ItemLevelRule.item_id).where(
            col(ItemLevelRule.is_active).is_(True), ItemLevelRule.level == level
        )
        query = query.filter(
            col(InventoryItem.id).not_in(ruled) | col(InventoryItem.id).in_(allowed)
        )
    query = apply_search(query, search, InventoryItem.code, InventoryItem.name)
    query = apply_sorting(query, InventoryItem, sortBy, sortOrder)
    items, count = paginate(query, skip, limit)
    units = {u.id: u.code for u in session.exec(select(Unit))}
    levels = item_levels(session, [i.id for i in items])
    data = [
        InventoryItemPublic.model_validate(
            i,
            update={
                "base_unit_code": units.get(i.base_unit_id),
                "levels": levels[i.id],
            },
        )
        for i in items
    ]
    return InventoryItemsPublic(data=data, count=count)


@router.get("/inventory-items/{id}", response_model=InventoryItemPublic)
def read_inventory_item(
    session: SessionDep, _current_user: CurrentUser, id: uuid.UUID
) -> Any:
    return _item_public(session, get_or_404(session, InventoryItem, id, "Item"))


@router.post(
    "/inventory-items/", response_model=InventoryItemPublic, dependencies=WRITE
)
def create_inventory_item(
    session: SessionDep, current_user: CurrentUser, item_in: InventoryItemCreate
) -> Any:
    base = session.get(Unit, item_in.base_unit_id)
    if base is None or not base.is_system:
        raise HTTPException(status_code=422, detail="Base unit must be g, ml or piece")
    if item_in.item_subcategory_id and not session.get(
        ItemSubCategory, item_in.item_subcategory_id
    ):
        raise HTTPException(status_code=422, detail="Subcategory not found")
    item = InventoryItem.model_validate(
        item_in, update={"created_by_id": current_user.id}
    )
    session.add(item)
    commit_or_409(session)
    session.refresh(item)
    return _item_public(session, item)


@router.put(
    "/inventory-items/{id}", response_model=InventoryItemPublic, dependencies=WRITE
)
def update_inventory_item(
    session: SessionDep,
    current_user: CurrentUser,
    id: uuid.UUID,
    item_in: InventoryItemUpdate,
) -> Any:
    item = get_or_404(session, InventoryItem, id, "Item")
    data = item_in.model_dump(exclude_unset=True)
    if data.get("item_subcategory_id") and not session.get(
        ItemSubCategory, data["item_subcategory_id"]
    ):
        raise HTTPException(status_code=422, detail="Subcategory not found")
    item.sqlmodel_update(
        data, update={"updated_at": datetime.now(), "updated_by_id": current_user.id}
    )
    session.add(item)
    if "density_g_per_ml" in data:
        recompute_for_item(session, item)  # same transaction
    commit_or_409(session)
    session.refresh(item)
    return _item_public(session, item)


@router.post(
    "/inventory-items/{id}/deactivate", response_model=Message, dependencies=WRITE
)
def deactivate_inventory_item(
    session: SessionDep, current_user: CurrentUser, id: uuid.UUID
) -> Any:
    item = get_or_404(session, InventoryItem, id, "Item")
    item.is_active = False
    item.updated_at, item.updated_by_id = datetime.now(), current_user.id
    session.add(item)
    commit_or_409(session)
    return Message(message="Item deactivated")


@router.post(
    "/inventory-items/{id}/activate", response_model=Message, dependencies=WRITE
)
def activate_inventory_item(
    session: SessionDep, current_user: CurrentUser, id: uuid.UUID
) -> Any:
    item = get_or_404(session, InventoryItem, id, "Item")
    item.is_active = True
    item.updated_at, item.updated_by_id = datetime.now(), current_user.id
    session.add(item)
    commit_or_409(session)
    return Message(message="Item activated")


@router.put(
    "/inventory-items/{id}/levels",
    response_model=InventoryItemPublic,
    dependencies=LEVELS,
)
def update_item_levels(
    session: SessionDep,
    current_user: CurrentUser,
    id: uuid.UUID,
    body: ItemLevelsUpdate,
) -> Any:
    """Set the course levels allowed to order this item (Cuisine "levels allowed").
    An empty list means every level."""
    item = get_or_404(session, InventoryItem, id, "Item")
    set_item_levels(session, item.id, body.levels, current_user.id)
    commit_or_409(session)
    return _item_public(session, item)


# --- Supplier items (packs) ------------------------------------------------------
@router.get("/inventory-items/{id}/supplier-items", response_model=SupplierItemsPublic)
def read_item_supplier_items(
    session: SessionDep,
    _current_user: CurrentUser,
    id: uuid.UUID,
    include_inactive: bool = False,
) -> Any:
    get_or_404(session, InventoryItem, id, "Item")
    stmt = select(SupplierItem).where(SupplierItem.item_id == id)
    if not include_inactive:
        stmt = stmt.where(col(SupplierItem.is_active).is_(True))
    rows = session.exec(
        stmt.order_by(col(SupplierItem.priority), col(SupplierItem.created_at))
    ).all()
    return SupplierItemsPublic(
        data=[_supplier_item_public(session, si) for si in rows], count=len(rows)
    )


def _check_pack_refs(
    session: SessionDep, supplier_id: uuid.UUID | None, pack_type_id: uuid.UUID | None
) -> None:
    if supplier_id is not None:
        supplier = session.get(Suppliers, supplier_id)
        if supplier is None or not supplier.is_active:
            raise HTTPException(
                status_code=422, detail="Supplier not found or inactive"
            )
    if pack_type_id is not None:
        pack = session.get(PackType, pack_type_id)
        if pack is None or not pack.is_active:
            raise HTTPException(
                status_code=422, detail="Pack type not found or inactive"
            )


@router.post(
    "/inventory-items/{id}/supplier-items",
    response_model=SupplierItemPublic,
    dependencies=WRITE,
)
def create_supplier_item(
    session: SessionDep,
    current_user: CurrentUser,
    id: uuid.UUID,
    si_in: SupplierItemCreate,
) -> Any:
    item = get_or_404(session, InventoryItem, id, "Item")
    _check_pack_refs(session, si_in.supplier_id, si_in.pack_type_id)
    qty = compute_pack_qty(
        session, item, si_in.inner_count, si_in.inner_qty, si_in.inner_unit_id
    )
    si = SupplierItem.model_validate(
        si_in,
        update={
            "item_id": item.id,
            "pack_qty_base": qty,
            "created_by_id": current_user.id,
        },
    )
    if not si.pack_label:
        unit, pack = (
            session.get(Unit, si.inner_unit_id),
            session.get(PackType, si.pack_type_id),
        )
        si.pack_label = describe_pack(
            si.inner_count, si.inner_qty, unit.code, pack.code
        )
    session.add(si)
    commit_or_409(session)
    session.refresh(si)
    return _supplier_item_public(session, si)


@router.put(
    "/supplier-items/{id}", response_model=SupplierItemPublic, dependencies=WRITE
)
def update_supplier_item(
    session: SessionDep,
    current_user: CurrentUser,
    id: uuid.UUID,
    si_in: SupplierItemUpdate,
) -> Any:
    si = get_or_404(session, SupplierItem, id, "Supplier item")
    data = si_in.model_dump(exclude_unset=True)
    _check_pack_refs(session, None, data.get("pack_type_id"))
    si.sqlmodel_update(
        data, update={"updated_at": datetime.now(), "updated_by_id": current_user.id}
    )
    if {"inner_count", "inner_qty", "inner_unit_id"} & data.keys():
        item = session.get(InventoryItem, si.item_id)
        si.pack_qty_base = compute_pack_qty(
            session, item, si.inner_count, si.inner_qty, si.inner_unit_id
        )
    session.add(si)
    commit_or_409(session)
    session.refresh(si)
    return _supplier_item_public(session, si)


@router.post(
    "/supplier-items/{id}/deactivate", response_model=Message, dependencies=WRITE
)
def deactivate_supplier_item(
    session: SessionDep, current_user: CurrentUser, id: uuid.UUID
) -> Any:
    si = get_or_404(session, SupplierItem, id, "Supplier item")
    si.is_active = False
    si.updated_at, si.updated_by_id = datetime.now(), current_user.id
    session.add(si)
    commit_or_409(session)
    return Message(message="Supplier item deactivated")


@router.post(
    "/supplier-items/{id}/activate", response_model=Message, dependencies=WRITE
)
def activate_supplier_item(
    session: SessionDep, current_user: CurrentUser, id: uuid.UUID
) -> Any:
    si = get_or_404(session, SupplierItem, id, "Supplier item")
    si.is_active = True
    si.updated_at, si.updated_by_id = datetime.now(), current_user.id
    session.add(si)
    commit_or_409(session)
    return Message(message="Supplier item activated")


# --- Prices (history) ---------------------------------------------------------------
@router.get("/supplier-items/{id}/prices", response_model=SupplierItemPricesPublic)
def read_prices(session: SessionDep, _current_user: CurrentUser, id: uuid.UUID) -> Any:
    get_or_404(session, SupplierItem, id, "Supplier item")
    rows = session.exec(
        select(SupplierItemPrice)
        .where(SupplierItemPrice.supplier_item_id == id)
        .order_by(col(SupplierItemPrice.effective_from).desc())
    ).all()
    return SupplierItemPricesPublic(data=rows, count=len(rows))


@router.post(
    "/supplier-items/{id}/prices",
    response_model=SupplierItemPricePublic,
    dependencies=PRICES,
)
def create_price(
    session: SessionDep,
    current_user: CurrentUser,
    id: uuid.UUID,
    price_in: SupplierItemPriceCreate,
) -> Any:
    get_or_404(session, SupplierItem, id, "Supplier item")
    try:
        price = add_price(
            session,
            supplier_item_id=id,
            unit_price=price_in.unit_price,
            effective_from=price_in.effective_from,
            user_id=current_user.id,
        )
    except PriceError as exc:
        session.rollback()
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    commit_or_409(session)
    session.refresh(price)
    return price
