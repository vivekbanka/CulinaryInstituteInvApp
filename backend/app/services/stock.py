"""Stock ledger. Every change goes through post_transaction, which locks the
stock_levels row, updates the balance and appends a stock_transactions row in the
caller's database transaction (the caller commits)."""

import uuid
from decimal import Decimal

from sqlalchemy.dialects.postgresql import insert
from sqlmodel import Session, select

from app.models import (
    StockCount,
    StockCountLine,
    StockLevel,
    StockTransaction,
    StockTransfer,
    StockTransferLine,
    StockTxnType,
    _now,
)

OUTFLOWS = {StockTxnType.consume, StockTxnType.transfer_out, StockTxnType.waste}
INFLOWS = {StockTxnType.opening, StockTxnType.receive, StockTxnType.transfer_in}


class StockError(ValueError):
    pass


def lock_level(
    session: Session, item_id: uuid.UUID, location_id: uuid.UUID
) -> StockLevel:
    session.execute(
        insert(StockLevel)
        .values(
            id=uuid.uuid4(),
            item_id=item_id,
            location_id=location_id,
            on_hand=0,
            updated_at=_now(),
        )
        .on_conflict_do_nothing(constraint="uq_stock_levels_item_location")
    )
    return session.exec(
        select(StockLevel)
        .where(StockLevel.item_id == item_id, StockLevel.location_id == location_id)
        .with_for_update()
    ).one()


def post_transaction(
    session: Session,
    *,
    item_id: uuid.UUID,
    location_id: uuid.UUID,
    qty: Decimal,
    txn_type: StockTxnType,
    user_id: uuid.UUID | None,
    ref_type: str | None = None,
    ref_id: uuid.UUID | None = None,
    note: str | None = None,
) -> StockTransaction:
    qty = Decimal(qty)
    txn_type = StockTxnType(txn_type)
    if qty == 0:
        raise StockError("Quantity can't be zero")
    if txn_type in OUTFLOWS and qty > 0:
        raise StockError(f"{txn_type.value} must be a negative quantity")
    if txn_type in INFLOWS and qty < 0:
        raise StockError(f"{txn_type.value} must be a positive quantity")
    level = lock_level(session, item_id, location_id)
    new_balance = Decimal(level.on_hand) + qty
    if new_balance < 0:
        raise StockError(
            f"Not enough stock: on hand {Decimal(level.on_hand).normalize():f}, change {qty.normalize():f}"
        )
    level.on_hand = new_balance
    level.updated_at = _now()
    txn = StockTransaction(
        item_id=item_id,
        location_id=location_id,
        qty=qty,
        balance_after=new_balance,
        txn_type=txn_type,
        ref_type=ref_type,
        ref_id=ref_id,
        note=note,
        created_by_id=user_id,
    )
    session.add(level)
    session.add(txn)
    return txn


def record_stock_count(
    session: Session,
    *,
    location_id: uuid.UUID,
    lines: list[StockCountLine],
    user_id: uuid.UUID | None,
    note: str | None = None,
) -> tuple[StockCount, int, int]:
    """Set on-hand to the counted quantities by posting `adjust` transactions."""
    item_ids = [line.item_id for line in lines]
    if len(item_ids) != len(set(item_ids)):
        raise StockError("Each item can appear only once in a count")
    count = StockCount(location_id=location_id, note=note, created_by_id=user_id)
    session.add(count)
    session.flush()
    adjusted = unchanged = 0
    for line in lines:
        level = lock_level(session, line.item_id, location_id)
        diff = Decimal(line.counted_qty) - Decimal(level.on_hand)
        if diff == 0:
            unchanged += 1
            continue
        post_transaction(
            session,
            item_id=line.item_id,
            location_id=location_id,
            qty=diff,
            txn_type=StockTxnType.adjust,
            user_id=user_id,
            ref_type="stock_count",
            ref_id=count.id,
            note=note,
        )
        adjusted += 1
    return count, adjusted, unchanged


def transfer_stock(
    session: Session,
    *,
    from_location_id: uuid.UUID,
    to_location_id: uuid.UUID,
    lines: list[tuple[uuid.UUID, Decimal]],
    user_id: uuid.UUID | None,
    note: str | None = None,
) -> StockTransfer:
    """Move stock between locations: transfer_out at the source and transfer_in at
    the destination for each line, in the caller's transaction. Refused if the source
    doesn't have enough on hand."""
    if from_location_id == to_location_id:
        raise StockError("Choose two different locations")
    item_ids = [item_id for item_id, _ in lines]
    if not lines:
        raise StockError("Add at least one item")
    if len(item_ids) != len(set(item_ids)):
        raise StockError("Each item can appear only once in a transfer")
    transfer = StockTransfer(
        from_location_id=from_location_id,
        to_location_id=to_location_id,
        note=note,
        created_by_id=user_id,
        updated_by_id=user_id,
    )
    session.add(transfer)
    session.flush()
    # Lock in a fixed order so two transfers in opposite directions can't deadlock.
    for item_id, qty in sorted(lines, key=lambda x: str(x[0])):
        qty = Decimal(qty)
        if qty <= 0:
            raise StockError("Quantities must be above zero")
        session.add(
            StockTransferLine(transfer_id=transfer.id, item_id=item_id, qty=qty)
        )
        for location_id, signed, kind in sorted(
            [
                (from_location_id, -qty, StockTxnType.transfer_out),
                (to_location_id, qty, StockTxnType.transfer_in),
            ],
            key=lambda x: str(x[0]),
        ):
            post_transaction(
                session,
                item_id=item_id,
                location_id=location_id,
                qty=signed,
                txn_type=kind,
                user_id=user_id,
                ref_type="stock_transfer",
                ref_id=transfer.id,
                note=note,
            )
    return transfer
