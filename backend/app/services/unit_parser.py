"""Parse free-text order units from the spreadsheets using `unit_aliases`.

Examples: "caes" → pack case; "lbs" → unit lb; "50 lbs bag" → bag of 50 lb;
"2.2 lb box" → box of 2.2 lb; "12/3 oz" → 12 × 3 oz; "10lb/box" → box of 10 lb.
Anything else is reported as unresolved, never guessed.
"""

import re
from decimal import Decimal, InvalidOperation

from sqlmodel import Session, col, select

from app.models import AliasResolution, PackType, Unit, UnitAlias

NUM = r"\d+(?:[.,]\d+)?"
COUNT_X_QTY = re.compile(rf"^(?P<count>\d+)\s*[x×/]\s*(?P<qty>{NUM})\s*(?P<rest>.*)$")
QTY_FIRST = re.compile(rf"^(?P<qty>{NUM})\s*(?P<rest>.*)$")


def _num(text: str) -> Decimal | None:
    try:
        return Decimal(text.replace(",", "."))
    except InvalidOperation:
        return None


class AliasIndex:
    def __init__(self, session: Session):
        self.units: dict[str, Unit] = {}
        self.packs: dict[str, PackType] = {}
        unit_by_id = {
            u.id: u
            for u in session.exec(select(Unit).where(col(Unit.is_active).is_(True)))
        }
        pack_by_id = {
            p.id: p
            for p in session.exec(
                select(PackType).where(col(PackType.is_active).is_(True))
            )
        }
        for u in unit_by_id.values():
            self.units[u.code] = u
        for p in pack_by_id.values():
            self.packs[p.code] = p
        for a in session.exec(
            select(UnitAlias).where(col(UnitAlias.is_active).is_(True))
        ):
            if a.unit_id in unit_by_id:
                self.units.setdefault(a.alias, unit_by_id[a.unit_id])
            if a.pack_type_id in pack_by_id:
                self.packs.setdefault(a.alias, pack_by_id[a.pack_type_id])

    def split_unit_and_pack(
        self, rest: str
    ) -> tuple[Unit | None, PackType | None, str]:
        words = [w for w in re.split(r"[\s/]+", rest.strip()) if w]
        if not words:
            return None, None, ""
        unit, used = None, 0
        if len(words) >= 2 and f"{words[0]} {words[1]}" in self.units:
            unit, used = self.units[f"{words[0]} {words[1]}"], 2
        elif words[0] in self.units:
            unit, used = self.units[words[0]], 1
        remaining = words[used:]
        pack = self.packs.get(remaining[0]) if remaining else None
        leftover = " ".join(remaining[1:] if pack else remaining)
        return unit, pack, leftover


def resolve(
    session: Session, text: str, index: AliasIndex | None = None
) -> AliasResolution:
    idx = index or AliasIndex(session)
    raw = text
    t = re.sub(r"\s+", " ", (text or "").strip().lower())
    # "10lb/box" → "10 lb/box"
    t = re.sub(rf"^({NUM})([a-z#])", r"\1 \2", t)
    if not t:
        return AliasResolution(text=raw, resolved=False, message="Empty text")
    if t in idx.packs:
        return AliasResolution(
            text=raw, resolved=True, pack_type_code=idx.packs[t].code
        )
    if t in idx.units:
        return AliasResolution(
            text=raw,
            resolved=True,
            pack_type_code="loose",
            inner_count=1,
            inner_qty=Decimal(1),
            unit_code=idx.units[t].code,
        )
    m = COUNT_X_QTY.match(t)
    count = 1
    if m:
        count, qty, rest = int(m["count"]), _num(m["qty"]), m["rest"]
    else:
        m = QTY_FIRST.match(t)
        if not m:
            return AliasResolution(
                text=raw, resolved=False, message="No quantity or known unit found"
            )
        qty, rest = _num(m["qty"]), m["rest"]
    unit, pack, leftover = idx.split_unit_and_pack(rest)
    if qty is None or qty <= 0 or unit is None or leftover:
        return AliasResolution(
            text=raw,
            resolved=False,
            message=f"Couldn't read '{rest or t}' as a unit and pack",
        )
    return AliasResolution(
        text=raw,
        resolved=True,
        pack_type_code=(pack.code if pack else ("case" if count > 1 else "loose")),
        inner_count=count,
        inner_qty=qty,
        unit_code=unit.code,
    )
