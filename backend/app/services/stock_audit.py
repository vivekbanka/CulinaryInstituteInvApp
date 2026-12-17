"""Monthly stock audit: one count per location and month, reviewed before it changes
stock. draft → counting (snapshot of expected stock and unit cost) → submitted →
posted (one `adjust` transaction per line that differs), or cancelled.

Stock isn't frozen while counting: posting applies the difference found at the
snapshot (counted − expected), so movements after the snapshot are kept. The
approver must be someone other than the person who submitted the audit."""

import uuid
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, col, or_, select

from app.core.config import settings
from app.models import (
    CourseOffering,
    Courses,
    InventoryItem,
    Locations,
    StockAudit,
    StockAuditLine,
    StockAuditLineIn,
    StockAuditStatus,
    StockLevel,
    StockTxnType,
    SupplierItem,
    SupplierItemPrice,
    User,
    _now,
)
from app.services.orders import Scope
from app.services.stock import lock_level, post_transaction

COUNT_PERM = "stock:audit"
APPROVE_PERM = "stock:audit_approve"
OPEN = {StockAuditStatus.draft, StockAuditStatus.counting, StockAuditStatus.submitted}


class AuditError(ValueError):
    pass


def status_of(audit: StockAudit) -> StockAuditStatus:
    """Status read from the database is a plain str."""
    return StockAuditStatus(audit.status)


def month_start(d: date) -> date:
    return d.replace(day=1)


def due_date(period: date) -> date:
    return period.replace(day=min(max(settings.AUDIT_DUE_DAY, 1), 28))


def is_overdue(status: StockAuditStatus | None, period: date, today: date) -> bool:
    return status in (None, *OPEN) and today > due_date(period)


# --- access ------------------------------------------------------------------------
@dataclass
class AuditAccess:
    scope: Scope
    locations: set[uuid.UUID] | None  # None = every location

    @classmethod
    def of(cls, session: Session, user: User) -> "AuditAccess":
        scope = Scope.of(session, user)
        if scope.has(APPROVE_PERM) or scope.all_programs:
            return cls(scope, None)
        if not scope.has(COUNT_PERM) or not scope.directed:
            return cls(scope, set())
        rows = session.exec(
            select(CourseOffering.location_id)
            .join(Courses, col(Courses.course_id) == CourseOffering.course_id)
            .where(
                col(Courses.program_id).in_(scope.directed),
                col(CourseOffering.is_active).is_(True),
            )
        ).all()
        return cls(scope, {r for r in rows if r is not None})

    @property
    def any(self) -> bool:
        return self.can_approve or bool(
            self.scope.has(COUNT_PERM) and self.locations != set()
        )

    def can_see(self, location_id: uuid.UUID) -> bool:
        return self.locations is None or location_id in self.locations

    def can_count(self, location_id: uuid.UUID) -> bool:
        return (self.scope.has(COUNT_PERM) or self.can_approve) and self.can_see(
            location_id
        )

    @property
    def can_approve(self) -> bool:
        return self.scope.has(APPROVE_PERM)

    def expected_hidden(self, audit: StockAudit) -> bool:
        """Blind counts hide expected stock from counters until submitted."""
        return (
            audit.blind
            and status_of(audit) in (StockAuditStatus.draft, StockAuditStatus.counting)
            and not self.can_approve
        )


# --- numbers -----------------------------------------------------------------------
def variance(line: StockAuditLine) -> Decimal | None:
    if line.skipped or line.counted_qty is None:
        return None
    return Decimal(line.counted_qty) - Decimal(line.expected_qty)


def variance_pct(line: StockAuditLine) -> Decimal | None:
    v = variance(line)
    if v is None:
        return None
    if Decimal(line.expected_qty) == 0:
        return None if v == 0 else Decimal(100)
    return (v / Decimal(line.expected_qty) * 100).quantize(Decimal("0.1"))


def value(line: StockAuditLine) -> Decimal | None:
    v = variance(line)
    if v is None or line.unit_cost is None:
        return None
    return (v * Decimal(line.unit_cost)).quantize(Decimal("0.01"))


def needs_reason(line: StockAuditLine) -> bool:
    """Off by more than the percent limit and, when the item has a cost, the dollar limit."""
    v = variance(line)
    if not v:
        return False
    pct = variance_pct(line)
    if pct is not None and abs(pct) <= settings.AUDIT_VARIANCE_PCT:
        return False
    val = value(line)
    return val is None or abs(val) > settings.AUDIT_VARIANCE_VALUE


def unit_costs(
    session: Session, item_ids: set[uuid.UUID], on: date | None = None
) -> dict[uuid.UUID, Decimal]:
    """Price per base unit: priority-1 supplier's price in effect ÷ pack contents."""
    if not item_ids:
        return {}
    on = on or date.today()
    rows = session.exec(
        select(SupplierItem, SupplierItemPrice)
        .join(
            SupplierItemPrice,
            col(SupplierItemPrice.supplier_item_id) == SupplierItem.id,
        )
        .where(
            col(SupplierItem.item_id).in_(item_ids),
            SupplierItem.priority == 1,
            col(SupplierItem.is_active).is_(True),
            SupplierItemPrice.effective_from <= on,
            or_(
                col(SupplierItemPrice.effective_to).is_(None),
                col(SupplierItemPrice.effective_to) > on,
            ),
        )
    ).all()
    out: dict[uuid.UUID, Decimal] = {}
    for si, price in rows:
        if si.pack_qty_base and Decimal(si.pack_qty_base) > 0:
            out[si.item_id] = (
                Decimal(price.unit_price) / Decimal(si.pack_qty_base)
            ).quantize(Decimal("0.000001"))
    return out


def audit_lines(session: Session, audit_id: uuid.UUID) -> list[StockAuditLine]:
    return list(
        session.exec(
            select(StockAuditLine).where(StockAuditLine.audit_id == audit_id)
        ).all()
    )


# --- workflow ----------------------------------------------------------------------
def create_audit(
    session: Session,
    *,
    location_id: uuid.UUID,
    period: date,
    blind: bool,
    note: str | None,
    user_id: uuid.UUID | None,
) -> StockAudit:
    period = month_start(period)
    existing = session.exec(
        select(StockAudit).where(
            StockAudit.location_id == location_id,
            StockAudit.period == period,
            StockAudit.status != StockAuditStatus.cancelled,
        )
    ).first()
    if existing:
        raise AuditError(
            f"This location already has an audit for {period:%B %Y} ({status_of(existing).value})"
        )
    audit = StockAudit(
        location_id=location_id,
        period=period,
        blind=blind,
        note=note,
        created_by_id=user_id,
    )
    session.add(audit)
    session.flush()
    return audit


def _require(audit: StockAudit, *allowed: StockAuditStatus) -> None:
    if status_of(audit) not in allowed:
        raise AuditError(f"Not possible while the audit is {status_of(audit).value}")


def start_counting(session: Session, audit: StockAudit, user_id: uuid.UUID) -> int:
    """Snapshot every active item with stock or a par level at the location."""
    _require(audit, StockAuditStatus.draft)
    levels = session.exec(
        select(StockLevel)
        .join(InventoryItem, col(InventoryItem.id) == StockLevel.item_id)
        .where(
            StockLevel.location_id == audit.location_id,
            col(InventoryItem.is_active).is_(True),
            or_(StockLevel.on_hand > 0, col(StockLevel.par_level).is_not(None)),
        )
    ).all()
    costs = unit_costs(session, {lv.item_id for lv in levels})
    for lv in levels:
        session.add(
            StockAuditLine(
                audit_id=audit.id,
                item_id=lv.item_id,
                expected_qty=lv.on_hand,
                unit_cost=costs.get(lv.item_id),
            )
        )
    audit.status = StockAuditStatus.counting
    audit.started_at, audit.started_by_id = _now(), user_id
    audit.updated_at, audit.updated_by_id = _now(), user_id
    session.add(audit)
    session.flush()
    return len(levels)


def add_item(
    session: Session, audit: StockAudit, item_id: uuid.UUID, user_id: uuid.UUID
) -> StockAuditLine:
    """An item found on the shelf that wasn't in the snapshot."""
    _require(audit, StockAuditStatus.counting)
    item = session.get(InventoryItem, item_id)
    if item is None or not item.is_active:
        raise AuditError("Item not found or inactive")
    if session.exec(
        select(StockAuditLine).where(
            StockAuditLine.audit_id == audit.id, StockAuditLine.item_id == item_id
        )
    ).first():
        raise AuditError(f"{item.name} is already on this audit")
    level = session.exec(
        select(StockLevel).where(
            StockLevel.item_id == item_id, StockLevel.location_id == audit.location_id
        )
    ).first()
    line = StockAuditLine(
        audit_id=audit.id,
        item_id=item_id,
        expected_qty=level.on_hand if level else Decimal(0),
        unit_cost=unit_costs(session, {item_id}).get(item_id),
        added_by_hand=True,
    )
    session.add(line)
    audit.updated_at, audit.updated_by_id = _now(), user_id
    session.add(audit)
    session.flush()
    return line


def update_lines(
    session: Session,
    audit: StockAudit,
    updates: list[StockAuditLineIn],
    user_id: uuid.UUID,
) -> int:
    _require(audit, StockAuditStatus.counting)
    ids = [u.item_id for u in updates]
    if len(ids) != len(set(ids)):
        raise AuditError("Each item can appear only once")
    by_item = {
        ln.item_id: ln
        for ln in session.exec(
            select(StockAuditLine).where(
                StockAuditLine.audit_id == audit.id,
                col(StockAuditLine.item_id).in_(ids),
            )
        ).all()
    }
    missing = set(ids) - set(by_item)
    if missing:
        raise AuditError("Some items aren't on this audit: add them first")
    for u in updates:
        line = by_item[u.item_id]
        changed_count = (u.counted_qty, u.skipped) != (line.counted_qty, line.skipped)
        line.counted_qty = None if u.skipped else u.counted_qty
        line.skipped = u.skipped
        line.reason_code = u.reason_code
        line.note = u.note
        if changed_count:
            line.counted_at, line.counted_by_id = _now(), user_id
        session.add(line)
    audit.updated_at, audit.updated_by_id = _now(), user_id
    session.add(audit)
    session.flush()
    return len(updates)


def submit(session: Session, audit: StockAudit, user_id: uuid.UUID) -> None:
    _require(audit, StockAuditStatus.counting)
    lines = audit_lines(session, audit.id)
    if not lines:
        raise AuditError("Nothing to submit: the audit has no items")
    open_lines = [ln for ln in lines if ln.counted_qty is None and not ln.skipped]
    if open_lines:
        raise AuditError(f"{len(open_lines)} item(s) aren't counted or skipped yet")
    no_reason = [ln for ln in lines if needs_reason(ln) and not ln.reason_code]
    if no_reason:
        raise AuditError(
            f"{len(no_reason)} item(s) are off by more than {settings.AUDIT_VARIANCE_PCT} % "
            f"and ${settings.AUDIT_VARIANCE_VALUE}: give a reason"
        )
    audit.status = StockAuditStatus.submitted
    audit.submitted_at, audit.submitted_by_id = _now(), user_id
    audit.review_note = None
    audit.updated_at, audit.updated_by_id = _now(), user_id
    session.add(audit)


def send_back(
    session: Session, audit: StockAudit, note: str | None, user_id: uuid.UUID
) -> None:
    _require(audit, StockAuditStatus.submitted)
    audit.status = StockAuditStatus.counting
    audit.review_note = note
    audit.updated_at, audit.updated_by_id = _now(), user_id
    session.add(audit)


def approve_and_post(session: Session, audit: StockAudit, user_id: uuid.UUID) -> int:
    """Post the differences as `adjust` transactions. Never below zero: if stock
    used since the snapshot leaves too little, the adjustment stops at zero."""
    _require(audit, StockAuditStatus.submitted)
    if audit.submitted_by_id == user_id:
        raise AuditError("Someone other than the person who submitted it must approve")
    posted = 0
    for line in sorted(audit_lines(session, audit.id), key=lambda ln: str(ln.item_id)):
        v = variance(line)
        if not v:
            continue
        level = lock_level(session, line.item_id, audit.location_id)
        qty = max(v, -Decimal(level.on_hand))
        if qty == 0:
            line.posted_qty = Decimal(0)
            session.add(line)
            continue
        txn = post_transaction(
            session,
            item_id=line.item_id,
            location_id=audit.location_id,
            qty=qty,
            txn_type=StockTxnType.adjust,
            user_id=user_id,
            ref_type="stock_audit",
            ref_id=audit.id,
            note=f"Audit {audit.period:%Y-%m}"
            + (f": {line.reason_code}" if line.reason_code else ""),
        )
        session.flush()
        line.posted_qty, line.adjust_txn_id = qty, txn.id
        session.add(line)
        posted += 1
    audit.status = StockAuditStatus.posted
    audit.posted_at, audit.posted_by_id = _now(), user_id
    audit.updated_at, audit.updated_by_id = _now(), user_id
    session.add(audit)
    return posted


def cancel(session: Session, audit: StockAudit, user_id: uuid.UUID) -> None:
    _require(audit, *OPEN)
    audit.status = StockAuditStatus.cancelled
    audit.updated_at, audit.updated_by_id = _now(), user_id
    session.add(audit)


def create_monthly_audits(session: Session, today: date) -> int:
    """Draft audit for this month at every active location that has none. Idempotent."""
    period = month_start(today)
    have = set(
        session.exec(
            select(StockAudit.location_id).where(
                StockAudit.period == period,
                StockAudit.status != StockAuditStatus.cancelled,
            )
        ).all()
    )
    created = 0
    for loc in session.exec(
        select(Locations).where(col(Locations.location_is_active).is_(True))
    ).all():
        if loc.location_id in have:
            continue
        try:  # another worker may create the same audit at the same time
            with session.begin_nested():
                session.add(StockAudit(location_id=loc.location_id, period=period))
                session.flush()
            created += 1
        except IntegrityError:
            pass
    return created
