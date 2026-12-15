# Spreadsheet import (legacy Cuisine and Pastry workbooks)

Code: `backend/app/importers/` (`workbooks.py` reads, `loader.py` writes), CLI `backend/app/import_data.py`, tests `app/tests/importers/`.

## How it runs
- Put the workbooks in `backend/data/import/` (`IMPORT_DATA_DIR`). Recognised by content, any file name. Git-ignored: they contain prices.
- `python app/import_data.py` (also last step of `scripts/prestart.sh`). It runs **only while `inventory_items` is empty**; otherwise it logs "skipped" and exits 0. No folder or no workbook: exits 0.
- First runs `init_db` (superuser, units, pack types, aliases, programs, roles, permissions), then imports everything in **one transaction** (pg advisory lock, so two containers can't race).
- `--dry-run` reports without saving. `--price-date YYYY-MM-DD` sets the prices' start date (default today).
- Rows needing a human check go to `backend/data/import/import-report.txt`.

## Mapping
| Sheet | App |
|---|---|
| Pastry ingredient (WEEK sheets + class sheets), deduped by name | `inventory_items` `PAS-0001…`; base unit g or piece from the class sheets' unit column |
| Cuisine item | `inventory_items` `CUL-0001…`; never merged with Pastry items (name clash → "(Culinary)") |
| Section | `itemcategory` (existing reused by name), subcategory per program ("Bakery/Pastry", "Culinary") |
| First/second supplier (legend codes, "Rodney", "Boiron", "S / A") | `suppliers` + `supplier_items` priority 1/2 |
| Pastry pack size (O/AA) + order unit (Q/AC) | pack: 1 × pack size in the base unit, exactly as the sheet (lb = 453 g) |
| Pastry price (V) | price on the first supplier |
| Cuisine unit + packaging + price | supplier `TBD` ("Supplier to confirm"), item number as SKU, pack = one sheet unit (price is per unit), packaging kept in the label |
| Cuisine "Level allowed" | `item_level_rules` |
| Pastry recipe column (class sheets C–Y, qty per student) | `recipes` (program Bakery/Pastry, owner = superuser); identical copies on "(2)" sheets merged; same name, other ingredients → "Name (Sheet)" |

Not guessed (listed in the report): unknown units ("?????", blank), case contents not given (set to 1 piece per case), prices without a supplier, more than two suppliers (first two kept), no pack size ("N / A").

## Local CIL (2026-12-15)
Imported: 781 items, 725 supplier packs, 249 prices, 346 recipes, 928 level rules, 13 suppliers, 27 new categories; 125 rows to review. Backup before: `/home/vivekbanka/Project/CIL-backup-before-import-20261215-0059.sql`. Two near-duplicates (PAS-0345, PAS-0346) were deactivated and their recipe lines moved to PAS-0210/PAS-0211; the name matching is fixed since.
