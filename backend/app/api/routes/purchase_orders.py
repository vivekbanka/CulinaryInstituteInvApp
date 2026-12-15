"""Purchase orders per supplier (Phase 5), built from the week's approved orders.
Admin only: `orders:approve_purchasing` acts; `stock:receive` may also read."""

import re
import uuid
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, HTTPException, Response
from sqlmodel import col, func, select

from app.api.deps import CurrentUser, SessionDep
from app.api.helpers import commit_or_409, get_or_404
from app.api.permissions import forbidden, get_user_permissions
from app.models import (
    InventoryItem,
    Locations,
    Order,
    OrderLine,
    Program,
    PurchaseOrder,
    PurchaseOrderDetail,
    PurchaseOrderGenerateIn,
    PurchaseOrderGenerateResult,
    PurchaseOrderLinePublic,
    PurchaseOrderPublic,
    PurchaseOrdersPublic,
    PurchaseOrderStatus,
    PurchaseOrderUpdate,
    Semesters,
    SupplierItem,
    Suppliers,
    User,
    _now,
)
from app.services.order_export import build_purchase_order_workbook
from app.services.purchasing import (
    PurchasingError,
    cancel,
    generate,
    po_lines,
    po_total,
    send,
)

router = APIRouter(prefix="/purchase-orders", tags=["PurchaseOrder"])
ACT = "orders:approve_purchasing"
READ = {ACT, "stock:receive"}


def _require(session: SessionDep, user: User, perms: set[str]) -> None:
    if user.is_superuser:
        return
    if not perms & get_user_permissions(session, user):
        raise forbidden()


def _publics(
    session: SessionDep, pos: list[PurchaseOrder]
) -> list[PurchaseOrderPublic]:
    if not pos:
        return []
    lines = po_lines(session, [p.id for p in pos])
    by_po: dict[uuid.UUID, list[OrderLine]] = {p.id: [] for p in pos}
    for ln in lines:
        by_po[ln.purchase_order_id].append(ln)  # type: ignore[index]
    suppliers = {
        s.supplier_id: s
        for s in session.exec(
            select(Suppliers).where(
                col(Suppliers.supplier_id).in_({p.supplier_id for p in pos})
            )
        ).all()
    }
    semesters = {
        s.semester_id: s.semester_name
        for s in session.exec(
            select(Semesters).where(
                col(Semesters.semester_id).in_({p.semester_id for p in pos})
            )
        ).all()
    }
    out = []
    for p in pos:
        mine = by_po[p.id]
        supplier = suppliers.get(p.supplier_id)
        out.append(
            PurchaseOrderPublic(
                id=p.id,
                number=p.number or 0,
                supplier_id=p.supplier_id,
                supplier_name=supplier.supplier_name if supplier else "",
                supplier_code=supplier.code if supplier else None,
                semester_id=p.semester_id,
                semester_name=semesters.get(p.semester_id, ""),
                week_no=p.week_no,
                status=p.status,
                expected_date=p.expected_date,
                sent_at=p.sent_at,
                note=p.note,
                created_at=p.created_at,
                line_count=len(mine),
                total_cost=po_total(mine),
                fully_received=bool(mine)
                and all(Decimal(ln.received_packs) >= Decimal(ln.packs) for ln in mine),
            )
        )
    return out


def _detail(session: SessionDep, po: PurchaseOrder) -> PurchaseOrderDetail:
    base = _publics(session, [po])[0]
    lines = po_lines(session, [po.id])
    items = {
        i.id: i
        for i in session.exec(
            select(InventoryItem).where(
                col(InventoryItem.id).in_(
                    {ln.item_id for ln in lines} or {uuid.uuid4()}
                )
            )
        ).all()
    }
    skus = {
        si.id: si.supplier_sku
        for si in session.exec(
            select(SupplierItem).where(
                col(SupplierItem.id).in_(
                    {ln.supplier_item_id for ln in lines if ln.supplier_item_id}
                    or {uuid.uuid4()}
                )
            )
        ).all()
    }
    locations = {
        loc.location_id: loc.location_name
        for loc in session.exec(select(Locations)).all()
    }
    orders = {
        o.id: o.program_id
        for o in session.exec(
            select(Order).where(
                col(Order.id).in_({ln.order_id for ln in lines} or {uuid.uuid4()})
            )
        ).all()
    }
    programs = {p.id: p.name for p in session.exec(select(Program)).all()}
    supplier = session.get(Suppliers, po.supplier_id)
    out = [
        PurchaseOrderLinePublic(
            order_line_id=ln.id,
            order_id=ln.order_id,
            program_name=programs.get(orders.get(ln.order_id), ""),  # type: ignore[arg-type]
            item_code=items[ln.item_id].code,
            item_name=items[ln.item_id].name,
            location_name=locations.get(ln.location_id, ""),
            supplier_sku=skus.get(ln.supplier_item_id) if ln.supplier_item_id else None,
            pack_label=ln.pack_label,
            packs=ln.packs,
            received_packs=ln.received_packs,
            unit_price=ln.unit_price_snapshot,
            line_cost=Decimal(ln.unit_price_snapshot) * Decimal(ln.packs)
            if ln.unit_price_snapshot is not None
            else None,
        )
        for ln in lines
    ]
    out.sort(key=lambda x: (x.location_name, x.item_name.lower()))
    return PurchaseOrderDetail(
        **base.model_dump(),
        lines=out,
        supplier_email=supplier.email if supplier else None,
        supplier_phone=supplier.phone_number if supplier else None,
        supplier_contact=supplier.contact_person if supplier else None,
    )


def _load(session: SessionDep, id: uuid.UUID) -> PurchaseOrder:
    return get_or_404(session, PurchaseOrder, id, "Purchase order")


@router.get("/", response_model=PurchaseOrdersPublic)
def read_purchase_orders(
    session: SessionDep,
    current_user: CurrentUser,
    skip: int = 0,
    limit: int = 50,
    semester_id: uuid.UUID | None = None,
    week_no: int | None = None,
    supplier_id: uuid.UUID | None = None,
    status: PurchaseOrderStatus | None = None,
    include_cancelled: bool = False,
) -> Any:
    _require(session, current_user, READ)
    conds = [
        PurchaseOrder.semester_id == semester_id if semester_id else None,
        PurchaseOrder.week_no == week_no if week_no else None,
        PurchaseOrder.supplier_id == supplier_id if supplier_id else None,
        PurchaseOrder.status == status if status else None,
        PurchaseOrder.status != PurchaseOrderStatus.cancelled
        if not include_cancelled and status is None
        else None,
    ]
    stmt = select(PurchaseOrder)
    count_stmt = select(func.count()).select_from(PurchaseOrder)
    for cond in conds:
        if cond is not None:
            stmt, count_stmt = stmt.where(cond), count_stmt.where(cond)
    rows = session.exec(
        stmt.order_by(col(PurchaseOrder.number).desc())
        .offset(max(skip, 0))
        .limit(min(max(limit, 0), 500))
    ).all()
    return PurchaseOrdersPublic(
        data=_publics(session, list(rows)), count=session.exec(count_stmt).one()
    )


@router.post("/generate", response_model=PurchaseOrderGenerateResult)
def generate_purchase_orders(
    session: SessionDep, current_user: CurrentUser, body: PurchaseOrderGenerateIn
) -> Any:
    """Split the week's approved orders (all programs) into one draft purchase order
    per supplier. Lines already on a purchase order are left alone; re-running picks
    up lines released by a cancelled draft."""
    _require(session, current_user, {ACT})
    try:
        pos, assigned, without = generate(
            session, body.semester_id, body.week_no, current_user.id
        )
    except PurchasingError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    commit_or_409(session)
    for po in pos:
        session.refresh(po)
    return PurchaseOrderGenerateResult(
        purchase_orders=_publics(session, pos),
        lines_assigned=assigned,
        lines_without_supplier=without,
    )


@router.get("/{id}", response_model=PurchaseOrderDetail)
def read_purchase_order(
    session: SessionDep, current_user: CurrentUser, id: uuid.UUID
) -> Any:
    _require(session, current_user, READ)
    return _detail(session, _load(session, id))


@router.put("/{id}", response_model=PurchaseOrderDetail)
def update_purchase_order(
    session: SessionDep,
    current_user: CurrentUser,
    id: uuid.UUID,
    body: PurchaseOrderUpdate,
) -> Any:
    """Delivery date and note (allowed until the purchase order is cancelled)."""
    _require(session, current_user, {ACT})
    po = _load(session, id)
    if po.status == PurchaseOrderStatus.cancelled:
        raise HTTPException(status_code=400, detail="The purchase order is cancelled")
    po.expected_date = body.expected_date
    po.note = body.note.strip() if body.note else None
    po.updated_at, po.updated_by_id = _now(), current_user.id
    session.add(po)
    commit_or_409(session)
    return _detail(session, po)


def _act(session: SessionDep, user: User, id: uuid.UUID, action: str) -> Any:
    _require(session, user, {ACT})
    po = _load(session, id)
    try:
        (send if action == "send" else cancel)(session, po, user.id)
    except PurchasingError as exc:
        session.rollback()
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    commit_or_409(session)
    return _detail(session, po)


@router.post("/{id}/send", response_model=PurchaseOrderDetail)
def send_purchase_order(
    session: SessionDep, current_user: CurrentUser, id: uuid.UUID
) -> Any:
    """Mark as sent to the supplier. Orders whose lines are all on sent purchase
    orders become `ordered`."""
    return _act(session, current_user, id, "send")


@router.post("/{id}/cancel", response_model=PurchaseOrderDetail)
def cancel_purchase_order(
    session: SessionDep, current_user: CurrentUser, id: uuid.UUID
) -> Any:
    return _act(session, current_user, id, "cancel")


@router.get(
    "/{id}/export",
    response_class=Response,
    responses={
        200: {
            "content": {
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": {}
            }
        }
    },
)
def export_purchase_order(
    session: SessionDep, current_user: CurrentUser, id: uuid.UUID
) -> Response:
    _require(session, current_user, READ)
    detail = _detail(session, _load(session, id))
    name = re.sub(
        r"[^A-Za-z0-9._-]+",
        "-",
        f"PO-{detail.number}-{detail.supplier_code or detail.supplier_name}",
    ).strip("-")
    return Response(
        content=build_purchase_order_workbook(detail),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{name}.xlsx"'},
    )
