"""Import the legacy Cuisine and Pastry order spreadsheets, once.

    python app/import_data.py                # files in IMPORT_DATA_DIR
    python app/import_data.py --dir PATH     # or another folder
    python app/import_data.py --dry-run      # read and report, change nothing

The workbooks are recognised by their content, not their file names. The
import runs only while there are no inventory items, so it is safe to run on
every start (scripts/prestart.sh does). Before importing it runs the normal
seed: superuser, units, pack types, aliases, programs, roles and permissions.
A list of rows to review is written next to the files (import-report.txt).
"""

import argparse
import logging
import sys
from datetime import date
from pathlib import Path

from sqlmodel import Session, select

from app.core.config import settings
from app.core.db import engine, init_db
from app.importers.loader import AlreadyImported, has_inventory, run_import
from app.importers.workbooks import detect, read_cuisine, read_pastry
from app.models import User

logging.basicConfig(level=logging.INFO, format="%(message)s")
log = logging.getLogger("import")


def find_workbooks(folder: Path) -> dict[str, Path]:
    found: dict[str, Path] = {}
    for path in sorted(folder.glob("*.xls[xm]")):
        if path.name.startswith("~$"):  # Excel lock files
            continue
        kind = detect(path)
        if kind and kind not in found:
            found[kind] = path
    return found


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dir", type=Path, default=Path(settings.IMPORT_DATA_DIR))
    ap.add_argument(
        "--dry-run", action="store_true", help="read and report; change nothing"
    )
    ap.add_argument(
        "--price-date",
        type=date.fromisoformat,
        default=date.today(),
        help="start date for imported prices (default: today)",
    )
    args = ap.parse_args(argv)

    folder: Path = args.dir
    if not folder.is_dir():
        log.info("Import: no folder %s; nothing to import", folder)
        return 0
    with Session(engine) as session:
        if has_inventory(session) and not args.dry_run:
            log.info("Import: inventory items already exist; skipped")
            return 0
    files = find_workbooks(folder)
    if not files:
        log.info(
            "Import: no Cuisine or Pastry workbook in %s; nothing to import", folder
        )
        return 0
    for kind, path in files.items():
        log.info("Import: %s workbook: %s", kind, path.name)

    pastry = read_pastry(files["pastry"]) if "pastry" in files else None
    cuisine = read_cuisine(files["cuisine"]) if "cuisine" in files else None

    with Session(engine) as session:
        init_db(session)  # superuser, units, pack types, aliases, programs, roles
        owner = session.exec(
            select(User).where(User.email == settings.FIRST_SUPERUSER)
        ).one()
        try:
            report = run_import(
                session,
                owner,
                pastry=pastry,
                cuisine=cuisine,
                price_date=args.price_date,
            )
        except AlreadyImported as exc:
            session.rollback()
            log.info("Import: %s", exc)
            return 0
        if args.dry_run:
            session.rollback()
            log.info("Import (dry run, nothing saved):\n%s", report.summary())
        else:
            session.commit()
            log.info("Import finished:\n%s", report.summary())
    out = folder / "import-report.txt"
    try:
        out.write_text(
            "Rows to review after the spreadsheet import\n\n"
            + "\n".join(report.warnings)
            + "\n"
        )
        log.info("Import: review list written to %s", out)
    except OSError:
        log.info("Import: rows to review:\n%s", "\n".join(report.warnings))
    return 0


if __name__ == "__main__":
    sys.exit(main())
