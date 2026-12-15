"""Purchase orders (Phase 5). Plain functions; callers commit.

A purchase order is one supplier's share of the approved orders of a semester week,
across programs. Its lines are the order lines that point to it, so packs, pack
contents and prices stay the ones frozen on the order.

Flow: draft → sent, or draft → cancelled (lines are released for a new draft).
When every supplier line of an approved order is on a sent purchase order, the order
moves to `ordered` by itself.
"""

import uuid
from collections import defaultdict
from datetime import datetime
from decimal import Decimal

from sqlmodel import Session, col, select

from app.models import (
    Order,
    OrderLine,
    OrderStatus,
    PurchaseOrder,
    PurchaseOrderStatus,
    SupplierItem,
)


class PurchasingError(ValueError):
    pass


def _now() -> datetime:
    return datetime.now()


def po_lines(session: Session, po_ids: list[uuid.UUID]) -> list[OrderLine]:
    if not po_ids:
        return []
    return list(
        session.exec(
            select(OrderLine).where(
                col(OrderLine.purchase_order_id).in_(po_ids),
                col(OrderLine.is_active).is_(True),
            )
        ).all()
    )


def generate(
    session: Session, semester_id: uuid.UUID, week_no: int, user_id: uuid.UUID
) -> tuple[list[PurchaseOrder], int, int]:
    """Put every unassigned line (packs > 0) of the week's approved orders on its
    supplier's draft purchase order, creating drafts as needed.
    Returns (purchase orders touched, lines assigned, lines without a supplier)."""
    orders = session.exec(
        select(Order).where(
            Order.semester_id == semester_id,
            Order.week_no == week_no,
            Order.status == OrderStatus.purchasing_approved,
        )
    ).all()
    if not orders:
        raise PurchasingError("No orders approved for purchasing in this week")
    lines = session.exec(
        select(OrderLine).where(
            col(OrderLine.order_id).in_([o.id for o in orders]),
            col(OrderLine.is_active).is_(True),
            col(OrderLine.purchase_order_id).is_(None),
            OrderLine.packs > 0,
        )
    ).all()
    no_supplier = [ln for ln in lines if ln.supplier_item_id is None]
    with_supplier = [ln for ln in lines if ln.supplier_item_id is not None]
    supplier_of = {
        si.id: si.supplier_id
        for si in session.exec(
            select(SupplierItem).where(
                col(SupplierItem.id).in_(
                    {ln.supplier_item_id for ln in with_supplier} or {uuid.uuid4()}
                )
            )
        ).all()
    }
    by_supplier: dict[uuid.UUID, list[OrderLine]] = defaultdict(list)
    for ln in with_supplier:
        by_supplier[supplier_of[ln.supplier_item_id]].append(ln)  # type: ignore[index]

    touched: list[PurchaseOrder] = []
    now = _now()
    for supplier_id, group in by_supplier.items():
        po = session.exec(
            select(PurchaseOrder)
            .where(
                PurchaseOrder.supplier_id == supplier_id,
                PurchaseOrder.semester_id == semester_id,
                PurchaseOrder.week_no == week_no,
                PurchaseOrder.status == PurchaseOrderStatus.draft,
            )
            .with_for_update()
        ).first()
        if po is None:
            po = PurchaseOrder(
                supplier_id=supplier_id,
                semester_id=semester_id,
                week_no=week_no,
                created_by_id=user_id,
                updated_by_id=user_id,
            )
            session.add(po)
            session.flush()
        for ln in group:
            ln.purchase_order_id = po.id
            ln.updated_at, ln.updated_by_id = now, user_id
            session.add(ln)
        touched.append(po)
    session.flush()
    return touched, len(with_supplier), len(no_supplier)


def _ensure_draft(po: PurchaseOrder, action: str) -> None:
    if po.status != PurchaseOrderStatus.draft:
        status = getattr(po.status, "value", po.status)
        raise PurchasingError(f"Only draft purchase orders can be {action} ({status})")


def mark_orders_ordered(
    session: Session, order_ids: set[uuid.UUID], user_id: uuid.UUID
) -> None:
    """Approved orders whose supplier lines are all on sent POs become `ordered`."""
    for order in session.exec(
        select(Order).where(
            col(Order.id).in_(order_ids or {uuid.uuid4()}),
            Order.status == OrderStatus.purchasing_approved,
        )
    ).all():
        pending = session.exec(
            select(OrderLine.id)
            .outerjoin(
                PurchaseOrder, col(PurchaseOrder.id) == OrderLine.purchase_order_id
            )
            .where(
                OrderLine.order_id == order.id,
                col(OrderLine.is_active).is_(True),
                col(OrderLine.supplier_item_id).is_not(None),
                OrderLine.packs > 0,
                (col(PurchaseOrder.id).is_(None))
                | (PurchaseOrder.status != PurchaseOrderStatus.sent),
            )
        ).first()
        if pending is None:
            now = _now()
            order.status = OrderStatus.ordered
            order.ordered_at, order.ordered_by_id = now, user_id
            order.updated_at, order.updated_by_id = now, user_id
            session.add(order)


def send(session: Session, po: PurchaseOrder, user_id: uuid.UUID) -> None:
    _ensure_draft(po, "sent")
    lines = po_lines(session, [po.id])
    if not lines:
        raise PurchasingError("The purchase order has no lines")
    now = _now()
    po.status = PurchaseOrderStatus.sent
    po.sent_at, po.sent_by_id = now, user_id
    po.updated_at, po.updated_by_id = now, user_id
    session.add(po)
    session.flush()
    mark_orders_ordered(session, {ln.order_id for ln in lines}, user_id)


def cancel(session: Session, po: PurchaseOrder, user_id: uuid.UUID) -> None:
    """Cancel a draft: its lines are released and can go on a new draft."""
    _ensure_draft(po, "cancelled")
    release_lines(session, po_lines(session, [po.id]), user_id)
    po.status = PurchaseOrderStatus.cancelled
    po.updated_at, po.updated_by_id = _now(), user_id
    session.add(po)


def release_lines(session: Session, lines: list[OrderLine], user_id: uuid.UUID) -> None:
    now = _now()
    for ln in lines:
        ln.purchase_order_id = None
        ln.updated_at, ln.updated_by_id = now, user_id
        session.add(ln)


def release_order(session: Session, order: Order, user_id: uuid.UUID) -> None:
    """Called when an order is cancelled: take its lines off draft POs (drafts left
    empty are cancelled). Refused if any line is on a sent PO."""
    lines = list(
        session.exec(
            select(OrderLine).where(
                OrderLine.order_id == order.id,
                col(OrderLine.purchase_order_id).is_not(None),
            )
        ).all()
    )
    if not lines:
        return
    pos = {
        po.id: po
        for po in session.exec(
            select(PurchaseOrder).where(
                col(PurchaseOrder.id).in_({ln.purchase_order_id for ln in lines})
            )
        ).all()
    }
    if any(po.status == PurchaseOrderStatus.sent for po in pos.values()):
        raise PurchasingError(
            "Purchase orders for this order were already sent to suppliers"
        )
    release_lines(session, lines, user_id)
    session.flush()
    for po in pos.values():
        if po.status == PurchaseOrderStatus.draft and not po_lines(session, [po.id]):
            po.status = PurchaseOrderStatus.cancelled
            po.updated_at, po.updated_by_id = _now(), user_id
            session.add(po)


def po_total(lines: list[OrderLine]) -> Decimal:
    return sum(
        (
            Decimal(ln.unit_price_snapshot) * Decimal(ln.packs)
            for ln in lines
            if ln.unit_price_snapshot is not None
        ),
        start=Decimal(0),
    )
