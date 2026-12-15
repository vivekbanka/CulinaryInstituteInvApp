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
- `units` (code, base unit g|ml|piece, factor)
- `inventory_items` (code, name, item_subcategory_id, base_unit_id, par_level). This replaces the template `item` table later.
- `suppliers.code` (RD, S, MF, A, H, K, L, WR, B, R)
- `supplier_items` (supplier_id, item_id, supplier_sku, pack_desc, pack_size in base unit, order_unit, priority 1 or 2)
- `supplier_item_prices` (supplier_item_id, unit_price, effective_from, effective_to). Closing the old price and opening the new one happen in one transaction; overlapping dates are blocked; only `prices:write` can add one.
- `stock_levels` (item_id, location_id, on_hand, unique per item and location) and `stock_transactions` (append-only: item_id, location_id, qty ±, type = opening|receive|consume|adjust|transfer_in|transfer_out|waste, ref_type/ref_id, note). Each transaction updates the balance in the same database transaction; on_hand can't go below 0 unless the type is adjust.
- Stock count (stocktake) page per location → adjust transactions; stock page shows on hand vs par level
- `scripts/import_xlsx.py`: items, supplier items and current prices from both workbooks (re-runnable, keyed on code)
- Frontend pages: Suppliers, Inventory Items (with a "Suppliers & prices" tab and price history), Units, Stock, Stock Count

## Phase 2: Academic structure (about 1 week)
- `programs` (Culinary, Bakery/Pastry, …) plus a page
- `courses`: add `level` (1–5, checked by the database) and `program_id`; update the Course page
- `course_offerings` (semester_id, course_id, location_id = North/South, instructor_id, student_count, start_week, end_week)
- `item_level_rules` (item_id, level): the Cuisine "levels allowed" rule
- Frontend pages: Semesters, Offerings

## Phase 3: Recipes for Bakery/Pastry (about 1.5 weeks)
- `recipes`, `recipe_ingredients` (qty per student, unit_id), `modules`, `module_recipes`, `offering_schedule` (offering_id, week_no, module_id)
- Recipe editor, module builder, schedule per offering
- Import pass 2: 68 recipe sheets → recipes and modules

## Phase 4: Weekly orders and receiving (about 2–2.5 weeks)
- `orders` (program_id, semester_id, week_no, status draft→submitted→chef_approved→purchasing_approved→ordered→received or cancelled, approver and time for each step). Unique on (program, semester, week).
- `order_lines` (order_id, item_id, offering_id, location_id, required_qty, on_hand_used, packs, supplier_item_id, unit_price_snapshot, source manual|recipe)
- Generation (plain functions): Σ recipe qty × students per location → net = max(0, required − on_hand (+ par top-up)) → packs = ceil(net / pack_size) → priority-1 supplier → price in effect
- Golden test: October 2023 WEEK 1 with zero stock must match the spreadsheet
- Cuisine manual grid (level columns, read-only prices, own offerings only)
- Roles: Instructor `orders:edit_own`, Head Chef `orders:approve_chef`, Purchasing `orders:approve_purchasing` and `prices:write`, Admin all
- Receiving: record received quantity per line → receive transactions per location
- Views: approval queue, purchase list by supplier across programs, Excel export

## Phase 5: Purchasing and automation (about 2 weeks)
- `purchase_orders` per supplier from approved orders
- Automatic consume transactions when a scheduled week is done (recipe × students)
- North↔South transfers
- Dashboard: weekly cost by program, level and location; low-stock alerts below par; price trends
