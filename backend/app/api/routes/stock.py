import uuid
from datetime import date, datetime, time, timedelta
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import col, func, select

from app.api.deps import CurrentUser, SessionDep
from app.api.helpers import commit_or_409
from app.api.listing import paginate
from app.api.permissions import forbidden, has_permission, user_has_permissions
from app.models import (
    InventoryItem,
    Locations,
    ParLevelUpdate,
    StockAdjustmentCreate,
    StockCountCreate,
    StockCountResult,
    StockLevel,
    StockLevelPublic,
    StockLevelsPublic,
    StockTransaction,
    StockTransactionPublic,
    StockTransactionsPublic,
    StockTransfer,
    StockTransferIn,
    StockTransferLine,
    StockTransferLinePublic,
    StockTransferPublic,
    StockTransfersPublic,
    StockTxnType,
    Unit,
    User,
    _now,
)
from app.services.stock import (
    StockError,
    lock_level,
    post_transaction,
    record_stock_count,
    transfer_stock,
)
from app.services.academic import people

router = APIRouter(prefix="/stock", tags=["Stock"])
COUNT = [Depends(has_permission("stock:count"))]
TRANSFER = [Depends(has_permission("stock:transfer"))]

# Which permission may post which transaction type by hand. Others come from
# orders and transfers in later phases.
MANUAL_TYPES = {
    StockTxnType.adjust: "stock:count",
    StockTxnType.waste: "stock:count",
    StockTxnType.opening: "stock:receive",
    StockTxnType.receive: "stock:receive",
}


def _check_item_location(
    session: SessionDep, item_id: uuid.UUID, location_id: uuid.UUID
) -> None:
    item = session.get(InventoryItem, item_id)
    if item is None or not item.is_active:
        raise HTTPException(status_code=422, detail="Item not found or inactive")
    location = session.get(Locations, location_id)
    if location is None or not location.location_is_active:
        raise HTTPException(status_code=422, detail="Location not found or inactive")


def _level_public(session: SessionDep, level: StockLevel) -> StockLevelPublic:
    item = session.get(InventoryItem, level.item_id)
    loc = session.get(Locations, level.location_id)
    unit = session.get(Unit, item.base_unit_id)
    return StockLevelPublic(
        id=level.id,
        item_id=item.id,
        item_code=item.code,
        item_name=item.name,
        base_unit_code=unit.code,
        location_id=loc.location_id,
        location_name=loc.location_name,
        on_hand=level.on_hand,
        par_level=level.par_level,
        below_par=level.par_level is not None and level.on_hand < level.par_level,
        updated_at=level.updated_at,
    )


@router.get("/", response_model=StockLevelsPublic)
def read_stock_levels(
    session: SessionDep,
    _current_user: CurrentUser,
    skip: int = 0,
    limit: int = 100,
    location_id: uuid.UUID | None = None,
    search: str | None = None,
    below_par: bool = False,
) -> Any:
    query = (
        session.query(StockLevel, InventoryItem, Locations, Unit)
        .join(InventoryItem, InventoryItem.id == StockLevel.item_id)
        .join(Locations, Locations.location_id == StockLevel.location_id)
        .join(Unit, Unit.id == InventoryItem.base_unit_id)
        .filter(col(InventoryItem.is_active).is_(True))
    )
    if location_id:
        query = query.filter(StockLevel.location_id == location_id)
    if search:
        term = f"%{search}%"
        query = query.filter(
            col(InventoryItem.name).ilike(term) | col(InventoryItem.code).ilike(term)
        )
    if below_par:
        query = query.filter(
            col(StockLevel.par_level).is_not(None),
            StockLevel.on_hand < StockLevel.par_level,
        )
    query = query.order_by(col(InventoryItem.name), col(Locations.location_name))
    rows, count = paginate(query, skip, limit)
    data = [
        StockLevelPublic(
            id=lvl.id,
            item_id=item.id,
            item_code=item.code,
            item_name=item.name,
            base_unit_code=unit.code,
            location_id=loc.location_id,
            location_name=loc.location_name,
            on_hand=lvl.on_hand,
            par_level=lvl.par_level,
            below_par=lvl.par_level is not None and lvl.on_hand < lvl.par_level,
            updated_at=lvl.updated_at,
        )
        for lvl, item, loc, unit in rows
    ]
    return StockLevelsPublic(data=data, count=count)


@router.put("/par-level", response_model=StockLevelPublic, dependencies=COUNT)
def set_par_level(
    session: SessionDep, _current_user: CurrentUser, par_in: ParLevelUpdate
) -> Any:
    _check_item_location(session, par_in.item_id, par_in.location_id)
    level = lock_level(session, par_in.item_id, par_in.location_id)
    level.par_level = par_in.par_level
    level.updated_at = _now()
    session.add(level)
    commit_or_409(session)
    session.refresh(level)
    return _level_public(session, level)


def _txn_rows(session: SessionDep, stmt: Any) -> list[StockTransactionPublic]:
    """Turn (txn, item, unit, location, user) rows into readable history rows."""
    out = []
    for txn, item, unit, loc, user in session.exec(stmt).all():
        out.append(
            StockTransactionPublic(
                **txn.model_dump(),
                item_code=item.code,
                item_name=item.name,
                base_unit_code=unit.code,
                location_name=loc.location_name,
                created_by_name=(user.full_name or user.email) if user else None,
            )
        )
    return out


def _txn_select() -> Any:
    return (
        select(StockTransaction, InventoryItem, Unit, Locations, User)
        .join(InventoryItem, col(InventoryItem.id) == StockTransaction.item_id)
        .join(Unit, col(Unit.id) == InventoryItem.base_unit_id)
        .join(Locations, col(Locations.location_id) == StockTransaction.location_id)
        .outerjoin(User, col(User.id) == StockTransaction.created_by_id)
    )


def _day_start(d: date) -> datetime:
    # created_at is stored as naive server-local time (models._now)
    return datetime.combine(d, time.min)


@router.get("/transactions", response_model=StockTransactionsPublic)
def read_transactions(
    session: SessionDep,
    _current_user: CurrentUser,
    skip: int = 0,
    limit: int = 100,
    item_id: uuid.UUID | None = None,
    location_id: uuid.UUID | None = None,
    txn_type: StockTxnType | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
) -> Any:
    """Stock history, newest first. date_from and date_to are inclusive."""
    conds = [
        StockTransaction.item_id == item_id if item_id else None,
        StockTransaction.location_id == location_id if location_id else None,
        StockTransaction.txn_type == txn_type if txn_type else None,
        col(StockTransaction.created_at) >= _day_start(date_from)
        if date_from
        else None,
        col(StockTransaction.created_at) < _day_start(date_to + timedelta(days=1))
        if date_to
        else None,
    ]
    stmt = _txn_select()
    count_stmt = select(func.count()).select_from(StockTransaction)
    for cond in conds:
        if cond is not None:
            stmt, count_stmt = stmt.where(cond), count_stmt.where(cond)
    stmt = (
        stmt.order_by(col(StockTransaction.created_at).desc())
        .offset(max(skip, 0))
        .limit(min(max(limit, 0), 500))
    )
    return StockTransactionsPublic(
        data=_txn_rows(session, stmt), count=session.exec(count_stmt).one()
    )


@router.post("/adjustments", response_model=StockTransactionPublic)
def create_adjustment(
    session: SessionDep, current_user: CurrentUser, adj_in: StockAdjustmentCreate
) -> Any:
    needed = MANUAL_TYPES.get(adj_in.txn_type)
    if needed is None:
        raise HTTPException(
            status_code=422, detail=f"{adj_in.txn_type.value} can't be posted by hand"
        )
    if not user_has_permissions(session, current_user, [needed]):
        raise forbidden()
    _check_item_location(session, adj_in.item_id, adj_in.location_id)
    try:
        txn = post_transaction(
            session,
            item_id=adj_in.item_id,
            location_id=adj_in.location_id,
            qty=adj_in.qty,
            txn_type=adj_in.txn_type,
            user_id=current_user.id,
            ref_type="manual",
            note=adj_in.note,
        )
    except StockError as exc:
        session.rollback()
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    commit_or_409(session)
    session.refresh(txn)
    return _txn_rows(session, _txn_select().where(StockTransaction.id == txn.id))[0]


# Spot counts post straight away, with no review: Admin only. Monthly counts go
# through stock audits (routes/stock_audits.py).
SPOT_COUNT = [Depends(has_permission("stock:audit_approve"))]


@router.post("/counts", response_model=StockCountResult, dependencies=SPOT_COUNT)
def create_stock_count(
    session: SessionDep, current_user: CurrentUser, count_in: StockCountCreate
) -> Any:
    for line in count_in.lines:
        _check_item_location(session, line.item_id, count_in.location_id)
    try:
        count, adjusted, unchanged = record_stock_count(
            session,
            location_id=count_in.location_id,
            lines=count_in.lines,
            user_id=current_user.id,
            note=count_in.note,
        )
    except StockError as exc:
        session.rollback()
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    commit_or_409(session)
    return StockCountResult(
        stock_count_id=count.id, adjusted=adjusted, unchanged=unchanged
    )


# --- transfers between locations (Phase 5) -------------------------------------------------
def _transfer_publics(
    session: SessionDep, transfers: list[StockTransfer]
) -> list[StockTransferPublic]:
    if not transfers:
        return []
    lines = session.exec(
        select(StockTransferLine).where(
            col(StockTransferLine.transfer_id).in_([t.id for t in transfers])
        )
    ).all()
    items = {
        i.id: i
        for i in session.exec(
            select(InventoryItem).where(
                col(InventoryItem.id).in_({ln.item_id for ln in lines} or {uuid.uuid4()})
            )
        ).all()
    }
    units = {u.id: u.code for u in session.exec(select(Unit)).all()}
    locations = {
        loc.location_id: loc.location_name
        for loc in session.exec(select(Locations)).all()
    }
    refs = people(session, [t.created_by_id for t in transfers if t.created_by_id])
    by_transfer: dict[uuid.UUID, list[StockTransferLinePublic]] = {
        t.id: [] for t in transfers
    }
    for ln in lines:
        item = items[ln.item_id]
        by_transfer[ln.transfer_id].append(
            StockTransferLinePublic(
                item_id=item.id,
                item_code=item.code,
                item_name=item.name,
                base_unit_code=units.get(item.base_unit_id, ""),
                qty=ln.qty,
            )
        )
    return [
        StockTransferPublic(
            id=t.id,
            from_location_name=locations.get(t.from_location_id, ""),
            to_location_name=locations.get(t.to_location_id, ""),
            note=t.note,
            created_at=t.created_at,
            created_by=refs.get(t.created_by_id) if t.created_by_id else None,
            lines=sorted(by_transfer[t.id], key=lambda x: x.item_name.lower()),
        )
        for t in transfers
    ]


@router.get("/transfers", response_model=StockTransfersPublic)
def read_transfers(
    session: SessionDep,
    _current_user: CurrentUser,
    skip: int = 0,
    limit: int = 50,
    location_id: uuid.UUID | None = None,
) -> Any:
    """Transfers between locations, newest first (from or to `location_id`)."""
    stmt = select(StockTransfer)
    count_stmt = select(func.count()).select_from(StockTransfer)
    if location_id:
        cond = (StockTransfer.from_location_id == location_id) | (
            StockTransfer.to_location_id == location_id
        )
        stmt, count_stmt = stmt.where(cond), count_stmt.where(cond)
    rows = session.exec(
        stmt.order_by(col(StockTransfer.created_at).desc())
        .offset(max(skip, 0))
        .limit(min(max(limit, 0), 500))
    ).all()
    return StockTransfersPublic(
        data=_transfer_publics(session, list(rows)),
        count=session.exec(count_stmt).one(),
    )


@router.post("/transfers", response_model=StockTransferPublic, dependencies=TRANSFER)
def create_transfer(
    session: SessionDep, current_user: CurrentUser, body: StockTransferIn
) -> Any:
    """Move stock from one location to another (e.g. North → South) in one step."""
    for ln in body.lines:
        _check_item_location(session, ln.item_id, body.from_location_id)
    _check_item_location(session, body.lines[0].item_id, body.to_location_id)
    try:
        transfer = transfer_stock(
            session,
            from_location_id=body.from_location_id,
            to_location_id=body.to_location_id,
            lines=[(ln.item_id, ln.qty) for ln in body.lines],
            user_id=current_user.id,
            note=body.note.strip() if body.note else None,
        )
    except StockError as exc:
        session.rollback()
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    commit_or_409(session)
    session.refresh(transfer)
    return _transfer_publics(session, [transfer])[0]
