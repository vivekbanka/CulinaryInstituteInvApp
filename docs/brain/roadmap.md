# Roadmap: inventory and ordering (agreed 2026-12-14)

Decisions behind it are in `domain.md` (Decisions). Each phase follows `backend.md`: models → migration → routes → `generate-client` → pages → tests. One branch per phase. Update `status.md` at the end of each phase.
New tables use `id` UUID PK, `is_active`, and created/updated `_at`/`_by_id`. Existing tables keep their names.
Schema and role changes need an IES change record (SOC 2).

## Phase 0: Foundation (`chore/foundation`, about 2–3 days)
- `courses.py`: remove every `semester_id` use (create check, list filter, `GET /courses/semester/{id}`). Migration 7581986ba576 dropped the column on purpose.
- Merge `docs/claude-brain`, `feature/cil-theme`, `docs/domain-model` into main
- Rename `api/permissions-dependency.py` → `api/permissions.py`, make `has_permission("claim")` work, return 403 for permission failures
- Remove `print(encoded_jwt)` from `core/security.py`
- Shared list helper: search, sorting limited to allowed fields, paging
- Fix the 65 existing TS errors

## Phase 1: Master data and stock (about 2 weeks)
- `units` (code, name, dimension mass|volume|count, factor to base g|ml|piece): g, kg, oz, lb · ml, l, fl oz, quart, half gallon, gallon · piece, dozen
- `pack_types` (case, box, bag, bottle, bucket, can, roll, pack, each…): what an order unit is called
- `unit_aliases` (text → unit or pack type): import cleanup, e.g. lbs→lb, cs/caes→case, ct/ea/pc→piece, btl→bottle, gal/1gal→gallon, 1/2gl→half gallon
- `inventory_items.density_g_per_ml` (optional, default 1.0) for recipes in grams of items bought by volume
- `inventory_items` (code, name, item_subcategory_id, base_unit_id, par_level). This replaces the template `item` table later.
- `suppliers.code` (RD, S, MF, A, H, K, L, WR, B, R)
- `supplier_items` (supplier_id, item_id, supplier_sku, priority 1 or 2) plus the pack:
  - `pack_type_id` (case, box, lb, …)
  - `inner_count` × `inner_qty` + `inner_unit_id` (e.g. 12 × 3 oz; 1 × 50 lb; 15 × 1 dozen)
  - `pack_qty_base` = computed contents in the item's base unit (stored, used for rounding)
  - `min_order_packs` and `order_increment` (default 1; e.g. 0.5 for meat sold by the lb)
  - `pack_label` shown on orders, e.g. "case 15 dz", "bag 50 lb"
- Unit conversion service (plain functions, tested): convert between units of one dimension; mass↔volume only through item density; packs = ceil(need ÷ pack_qty_base, to the increment), never below the minimum
- Detailed plan for units, packs and admin screens: `plans/units-and-packs.md`
- Admin maintenance (claim `master_data:write`, Admin role):
  - pages for Units, Pack Types and Unit Aliases (list, search, add, edit, deactivate), plus pack fields on the item's "Suppliers & prices" tab
  - base units g/ml/piece are system rows: read-only, can't be deactivated
  - no hard deletes: deactivate only, and the database blocks deactivating a unit or pack type that active items still use (the screen lists where it's used)
  - changing a unit factor or pack contents recalculates `pack_qty_base` for affected supplier items in the same transaction and shows a preview of the affected items before saving
  - every change keeps created/updated by/at; `order_lines` copy `pack_qty_base` and `pack_label`, so finalized orders never change
- Import: parse unit and pack text with the aliases; store the spreadsheet's pack contents in grams as given (keeps the golden test exact); unparseable rows and anomalies go to a review list for Purchasing
- `supplier_item_prices` (supplier_item_id, unit_price, effective_from, effective_to). Closing the old price and opening the new one happen in one transaction; overlapping dates are blocked; only `prices:write` can add one.
- `stock_levels` (item_id, location_id, on_hand, unique per item and location) and `stock_transactions` (append-only: item_id, location_id, qty ±, type = opening|receive|consume|adjust|transfer_in|transfer_out|waste, ref_type/ref_id, note). Each transaction updates the balance in the same database transaction; on_hand can't go below 0 unless the type is adjust.
- Stock count (stocktake) page per location → adjust transactions; stock page shows on hand vs par level
- `scripts/import_xlsx.py`: items, supplier items and current prices from both workbooks (re-runnable, keyed on code)
- Frontend pages: Suppliers, Inventory Items (with a "Suppliers & prices" tab and price history), Units, Stock, Stock Count

## Phase 2: Academic structure (about 1 week)
- `programs` (Culinary, Bakery/Pastry, …) plus a page
- `courses`: add `level` (1–5, checked by the database) and `program_id`; update the Course page
- `course_offerings` (semester_id, course_id, location_id = North/South, student_count, start_week, end_week)
- `offering_faculty` (offering_id, user_id): which faculty teach an offering (one or several)
- `program_directors` (program_id, user_id): which Directors run a program; Admin assigns them on the Programs page
- Roles seeded: Faculty, Director, Admin with the claims in `roles.md`; Directors and Admins assign faculty to offerings
- `item_level_rules` (item_id, level): the Cuisine "levels allowed" rule
- Frontend pages: Semesters, Offerings

## Phase 3: Recipes for all programs (about 1.5 weeks)
- `recipes` (name, program_id optional, description, owner_id, is_active)
- `recipe_ingredients` (recipe_id, item_id, qty_per_student, unit_id). Converted to the item's base unit with `units`.
- Recipe library page: search and filter by program; create, edit and copy a recipe; ingredient grid with item picker. Faculty edit their own recipes; supervisors edit any (`recipes:write_own`, `recipes:write_any`).
- Recipe detail shows the total for N students (preview of what an order would need)
- Import: the 68 Pastry recipe sheets → recipes (pass 2 of the import script)
- Later, optional: recipe sets (the spreadsheet's class modules) to add several recipes at once

## Phase 4: Faculty requests, consolidation and download (about 3 weeks)
Roles and claims: see `roles.md` (Faculty requests · Director consolidates, finalizes and exports · Admin also approves for purchasing, receives and sets prices).

**4a. Faculty order requests (about 1 week)**
- `order_requests` (offering_id, week_no, status draft→submitted→returned→consolidated, submitted_at, return_note). Unique on (offering, week).
- `order_request_recipes` (request_id, recipe_id, student_count defaulting to the offering's count)
- `order_request_lines` (request_id, item_id, qty in base unit, source recipe|manual, request_recipe_id for recipe lines, note)
- "My courses" page, per offering and week:
  1. choose recipes from the library and set students for each
  2. the system calculates lines: Σ qty_per_student × students, converted to base units, merged by item, with a per-recipe breakdown
  3. add extra items by hand (filtered by course level rules)
  4. review and submit
- Calculated lines are recalculated whenever recipes or student counts change; they're not edited directly
- Faculty see only offerings they're assigned to (`offering_faculty`); Directors can create and submit requests for any offering in their programs (`program_directors`). Both are enforced in the queries, not just the UI. Prices are hidden or read-only.
- "My courses" for a Director lists every course in their programs, with who created each request
- Once consolidated, requests are locked. A Director can reopen one.

**4b. Consolidation and download (about 1–1.5 weeks)**
- `orders` (program_id, semester_id, week_no, status draft→finalized→purchasing_approved→ordered→received or cancelled, consolidated_by/at). Unique on (program, semester, week).
- `order_lines` (order_id, item_id, location_id, requested_qty, on_hand_used, packs, supplier_item_id, unit_price_snapshot, manual_adjustment, note) and `order_line_sources` (order_line_id, request_line_id) for traceability
- Director dashboard per program and week: which courses submitted, which are missing; return a request with a note
- "Consolidate" (plain functions): sum submitted lines by item and location → subtract stock on hand → packs = ceil(net / pack_size) → priority-1 supplier → price in effect. The supervisor can adjust lines, and each adjustment is recorded.
- Download: Excel in the familiar spreadsheet layout (sections, Level 1–5 and North/South columns, packs, supplier, price, totals) plus one sheet per supplier. PDF later if needed. Needs `openpyxl` on the backend (library approval per IES policy).
- Golden test: requests built from October 2023 WEEK 1 with zero stock must match the spreadsheet

**4c. Purchasing approval and receiving (about 0.5 week)**
- Admin approves the finalized order for purchasing and marks it ordered
- Receiving records the quantity received per line → receive transactions per location

## Phase 5: Purchasing and automation (about 2 weeks)
- `purchase_orders` per supplier from approved orders
- Automatic consume transactions when a scheduled week is done (recipe × students)
- North↔South transfers
- Dashboard: weekly cost by program, level and location; low-stock alerts below par; price trends
