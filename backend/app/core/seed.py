"""Reference data seeded at startup (idempotent: existing rows are left alone).

Admins can change everything here in the app, except the system base units.
"""

from decimal import Decimal

from sqlmodel import Session, select

from app.models import PackType, Program, RoleClaims, Roles, Unit, UnitAlias, User

# code, name, dimension, factor to base (g | ml | piece), is_system
UNITS = [
    ("g", "Gram", "mass", "1", True),
    ("kg", "Kilogram", "mass", "1000", False),
    ("oz", "Ounce", "mass", "28.349523", False),
    ("lb", "Pound", "mass", "453.59237", False),
    ("ml", "Millilitre", "volume", "1", True),
    ("l", "Litre", "volume", "1000", False),
    ("fl oz", "Fluid ounce", "volume", "29.573530", False),
    ("quart", "Quart", "volume", "946.352946", False),
    ("half gallon", "Half gallon", "volume", "1892.705892", False),
    ("gallon", "Gallon", "volume", "3785.411784", False),
    ("piece", "Piece", "count", "1", True),
    ("dozen", "Dozen", "count", "12", False),
]

PACK_TYPES = [
    ("case", "Case"),
    ("box", "Box"),
    ("bag", "Bag"),
    ("bottle", "Bottle"),
    ("bucket", "Bucket"),
    ("can", "Can"),
    ("carton", "Carton"),
    ("roll", "Roll"),
    ("pack", "Pack"),
    ("each", "Each"),
    ("loose", "Loose (sold by weight, volume or count)"),
]

# alias -> ("unit" | "pack", code). Taken from the Cuisine and Pastry spreadsheets.
ALIASES = {
    "lb": ("unit", "lb"),
    "lbs": ("unit", "lb"),
    "#": ("unit", "lb"),
    "oz": ("unit", "oz"),
    "kg": ("unit", "kg"),
    "g": ("unit", "g"),
    "grams": ("unit", "g"),
    "ml": ("unit", "ml"),
    "l": ("unit", "l"),
    "ct": ("unit", "piece"),
    "ea": ("unit", "piece"),
    "pc": ("unit", "piece"),
    "pcs": ("unit", "piece"),
    "pieces": ("unit", "piece"),
    "piece": ("unit", "piece"),
    "dz": ("unit", "dozen"),
    "dozen": ("unit", "dozen"),
    "gal": ("unit", "gallon"),
    "1gal": ("unit", "gallon"),
    "1 gal": ("unit", "gallon"),
    "gallon": ("unit", "gallon"),
    "1/2gl": ("unit", "half gallon"),
    "half gallon": ("unit", "half gallon"),
    "qt": ("unit", "quart"),
    "quart": ("unit", "quart"),
    "cs": ("pack", "case"),
    "case": ("pack", "case"),
    "caes": ("pack", "case"),
    "btl": ("pack", "bottle"),
    "bottle": ("pack", "bottle"),
    "bkt": ("pack", "bucket"),
    "bucket": ("pack", "bucket"),
    "box": ("pack", "box"),
    "bag": ("pack", "bag"),
    "can": ("pack", "can"),
    "roll": ("pack", "roll"),
    "pack": ("pack", "pack"),
    "each": ("pack", "each"),
}

# Role -> claims ("type:value"). Source of truth: docs/brain/roles.md
ROLE_CLAIMS = {
    "Faculty": [
        "recipes:read",
        "recipes:write_own",
        "orders:request_own",
    ],
    "Director": [
        "recipes:read",
        "recipes:write_own",
        "recipes:write_any",
        "orders:request_program",
        "orders:view_program",
        "orders:consolidate",
        "orders:export",
        "stock:count",
        "stock:transfer",
        "stock:audit",
        "events:manage",
        "academic:write",
    ],
    "Admin": [
        "recipes:read",
        "recipes:write_own",
        "recipes:write_any",
        "orders:request_own",
        "orders:request_program",
        "orders:view_program",
        "orders:consolidate",
        "orders:export",
        "orders:approve_purchasing",
        "stock:receive",
        "stock:count",
        "stock:transfer",
        "stock:audit",
        "stock:audit_approve",
        "events:manage",
        "prices:write",
        "master_data:write",
        "academic:write",
        "academic:all",
        "users:manage",
    ],
}

# Seeded only while the programs table is empty; Admins manage them afterwards.
PROGRAMS = [
    ("CUL", "Culinary"),
    ("PAS", "Bakery/Pastry"),
]


def seed_reference_data(session: Session) -> None:
    units: dict[str, Unit] = {u.code: u for u in session.exec(select(Unit)).all()}
    for code, name, dimension, factor, is_system in UNITS:
        if code not in units:
            units[code] = Unit(
                code=code,
                name=name,
                dimension=dimension,
                factor_to_base=Decimal(factor),
                is_system=is_system,
            )
            session.add(units[code])

    packs: dict[str, PackType] = {
        p.code: p for p in session.exec(select(PackType)).all()
    }
    for code, name in PACK_TYPES:
        if code not in packs:
            packs[code] = PackType(code=code, name=name)
            session.add(packs[code])
    session.flush()

    if session.exec(select(Program)).first() is None:
        for code, name in PROGRAMS:
            session.add(Program(code=code, name=name))

    existing = {a.alias for a in session.exec(select(UnitAlias)).all()}
    for alias, (kind, code) in ALIASES.items():
        if alias in existing:
            continue
        if kind == "unit":
            session.add(UnitAlias(alias=alias, unit_id=units[code].id))
        else:
            session.add(UnitAlias(alias=alias, pack_type_id=packs[code].id))
    session.commit()


def seed_roles(session: Session, owner: User) -> None:
    for role_name, claims in ROLE_CLAIMS.items():
        role = session.exec(select(Roles).where(Roles.role_name == role_name)).first()
        if not role:
            role = Roles(role_name=role_name, created_by_id=owner.id)
            session.add(role)
            session.flush()
        have = {
            (c.role_claim_type, c.role_claim_value)
            for c in session.exec(
                select(RoleClaims).where(RoleClaims.role_id == role.role_id)
            )
        }
        for claim in claims:
            claim_type, claim_value = claim.split(":", 1)
            if (claim_type, claim_value) not in have:
                session.add(
                    RoleClaims(
                        role_id=role.role_id,
                        role_claim_type=claim_type,
                        role_claim_value=claim_value,
                        role_claim_isactive=True,
                        created_by_id=owner.id,
                    )
                )
    session.commit()
