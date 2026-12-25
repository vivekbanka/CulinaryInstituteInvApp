# Status (as of 2026-12-15, branch feature/phase5-purchasing)

## Modules
| Module | Table | API prefix | FE page | Notes |
|---|---|---|---|---|
| Users/Auth | user | /users, /login | /admin, /settings | template |
| Item Category | itemcategory | /itemsCategory | /category | "Item Categories" under Inventory (superuser only); has search; seed: `postgres/ItemCategory.py` |
| Item Sub Category | itemsubcategory | /itemsSubCategory | /subcategory | "Item Subcategories" under Inventory (superuser only) |
| Roles | roles | /roles | /roles | |
| Role Claims | roleclaims | /role-claims | /rolesclaims | |
| User Roles | userrole | /userroles | /userrole | |
| Locations | locations | /locations | /location | |
| Semesters | semesters | /semesters | /semesters | no overlaps; writes need `academic:write`; can't deactivate with active offerings |
| Courses | courses | /courses | /courses | `level` 1–5 (DB check), `program_id`; Directors write only in programs they direct |
| Programs | programs, program_directors | /programs | /programs | seeded CUL, PAS when empty; writes and Director assignment need `academic:all` (Admin) |
| Offerings | course_offerings, offering_faculty | /offerings | /offerings | semester × course × location (unique while active), students, weeks; list scoped (Admin all, Director own programs, Faculty assigned) |
| Item level rules | item_level_rules | PUT /inventory-items/{id}/levels | "Levels" on /inventory | no active rows = all levels; `services/academic.item_allowed_for_level` |
| Suppliers | suppliers | /suppliers | /suppliers | `code` (RD, S…); writes need `master_data:write` |
| Units | units | /units | /units | seeded; g/ml/piece are system units (locked); factor edit previews and recomputes packs |
| Pack types | pack_types | /pack-types | /pack-types | seeded (case, bag, box…) |
| Unit aliases | unit_aliases | /unit-aliases | /unit-aliases | seeded from spreadsheets; `GET /unit-aliases/resolve?text=` parses "50 lbs bag" |
| Inventory items | inventory_items | /inventory-items | /inventory | base unit g/ml/piece; density for mass↔volume |
| Supplier items (packs) | supplier_items | /inventory-items/{id}/supplier-items, /supplier-items | dialog on /inventory | priority 1/2 (one first choice); `pack_qty_base` computed on server |
| Prices | supplier_item_prices | /supplier-items/{id}/prices | dialog on /inventory | history kept; one open price; `prices:write` |
| Stock | stock_levels, stock_transactions, stock_counts | /stock | /stock, /stock-history, /stock-count | ledger is append-only (DB trigger); never below zero |
| Recipes | recipes, recipe_ingredients | /recipes | /recipes, /recipes/$recipeId | `recipes:read`; owner edits with `write_own`, `write_any` edits all; ingredient grid saved as a whole; totals for N students |
| Order requests | order_requests, order_request_recipes, order_request_lines | /order-requests | /my-courses, /requests/$requestId | one per offering and week (unique while active); recipe lines recalculated, manual lines checked against level rules; no prices |
| Course plans | course_plan_recipes | /courses/{id}/plan, /order-requests/{id}/apply-plan | /courses/$courseId | course week → recipes (week 1 = offering start week); new requests pre-filled at the offering's student count |
| Orders | orders, order_lines, order_line_sources, order_line_adjustments | /orders | /order-board, /orders, /orders/$orderId | one per program, semester, week (unless cancelled); consolidate, adjust, finalize, .xlsx download, approve, mark ordered, receive |
| Purchase orders | purchase_orders (+ order_lines.purchase_order_id) | /purchase-orders | /purchase-orders, /purchase-orders/$poId | one draft per supplier, semester, week across programs; send, cancel, .xlsx |
| Consumption | order_requests.consumed_at | /consumption | /consumption | finished weeks → consume transactions; hourly job |
| Transfers | stock_transfers, stock_transfer_lines | /stock/transfers | /stock-transfers | transfer_out + transfer_in in one transaction |
| Stock audits | stock_audits, stock_audit_lines | /stock-audits | /stock-audits, /stock-audits/$auditId | monthly count per location: snapshot → count → submit → approve (another user) → adjust transactions |
| Dashboard | – | /dashboard/costs, /dashboard/price-changes | / | cost by week, program, level, location; low stock; price changes |
| Distribution | – | /reports/distribution, /reports/distribution/export | /reports?tab=distribution | received delivery split by location, then course level or event; PDF and .xlsx, no prices |
| Reports | – | /reports/program, /reports/program/export | /reports | program report: per item qty, packs, avg price, cost over a week range; category subtotals; .xlsx |

## Gaps / next likely work
- Spreadsheet import: done (`docs/brain/import.md`). Supplier `TBD` (Cuisine items) and the 125 review rows need an Admin.
- Playwright tests for the new pages
- Phase 3 leftovers: optional recipe sets
- Phase 4 leftovers: golden test against the October 2023 WEEK 1 sheet (needs the workbook, kept outside the repo); PDF download if wanted
- Phase 5 leftovers: receiving per purchase order (today deliveries are recorded on each order); undo a consumption (today: stock count)
- Existing courses have no program or level yet: set them on the Courses page (Directors can't edit a course without a program; Admin can)

## Known issues
- Tests can't build the password-recovery email: `app/email-templates/build/` isn't in the repo (compile the .mjml sources). `test_recovery_password` fails until then.
- Claim checks (`api/permissions.py`) are enforced on Phase 1 and 2 routes, suppliers, semesters and courses. Older routes (category, location, roles…) still check only `is_superuser`.
- Roles Faculty, Director and Admin and their claims are seeded by `core/seed.py` (run by `init_db`), not by a migration.
- Local `CIL` migrated to Phase 1 and seeded on 2026-12-14 (backup taken first). Other environments: `alembic upgrade head`, then `python app/initial_data.py`.
- Biome and ruff report many errors in older files; Phase 1 files are clean.
- The JWT still carries roles/claims, but the server reads claims from the database (the token can be out of date).
- Older tables name the active flag differently (`location_is_active`, `role_claim_isactive`, `role_is_active`, `item_category_isactive`). New tables use `is_active`.
- Reading an inactive record as a non-superuser returns 403; 404 would hide that it exists.
- `.DS_Store` files are tracked in git.

## Fixed in Phase 0 (chore/foundation)
- `courses.py`: removed leftover `semester_id` code (the column was dropped in migration 7581986ba576); `GET /courses/semester/{id}` removed
- Permission module rewritten as `api/permissions.py`. Permission failures return 403 everywhere.
- Token no longer printed to the logs
- Sorting only on real columns (400 otherwise); shared list helper `api/listing.py`
- User roles: the active-flag field name, delete actually deactivates, response models corrected
- Frontend: 0 TS errors (was 65). Fixed role-claim delete, user-role actions menu, roles table columns, subcategory filter value.
- Dev dependencies install again (`[dependency-groups]`); tests refuse to run unless the database name ends in `_test`

## Phase 1 (feature/phase1-master-data)
- Services: `services/units.py` (conversion, packs needed), `packs.py` (recompute pack contents), `prices.py` (price history), `stock.py` (ledger posting, counts), `unit_parser.py` (free text → unit/pack)
- Shared frontend list page: `components/Resource/ResourcePage.tsx` (search, sort, paging, inactive toggle, add/edit dialog, deactivate). Use it for new admin lists.
- `GET /users/me/permissions` + `hooks/usePermissions.ts` show and hide UI by claim (superuser gets `*`)
- Tests: unit conversion, master data, stock (113 pass)

## Phase 2 (feature/phase2-academic)
- Migration 81218fdb2921: programs, program_directors, course_offerings, offering_faculty, item_level_rules; courses.level and courses.program_id
- New claim `academic:all` (Admin): see and manage every program; without it, scope comes from `program_directors` / `offering_faculty` (`services/academic.py`: `scope_offerings`, `can_manage_program`). Seeded by `core/seed.py` on startup, so existing environments get it after `python app/initial_data.py`.
- Assignment links are soft-deleted (is_active false) and reactivated on re-assign. Only users holding the Director / Faculty role can be assigned.
- Frontend: Programs, Semesters, Courses (rewritten on ResourcePage; old `components/Courses` removed), Offerings, item Levels dialog. `ResourcePage` gained `filters` and `lockedLabel` props.
- Tests: `test_academic.py` (122 pass, excluding the known recovery-email failures)

## Phase 3 (feature/phase3-recipes)
- Migration e564f5eca113: recipes (name, description, program_id optional, owner_id, copied_from_id), recipe_ingredients (item, qty_per_student > 0, unit, note, sort_order)
- `services/recipes.py`: `recipe_totals(session, [(recipe_id, students)])` = Σ qty_per_student × students in base units, merged by item (mass↔volume through item density); `check_ingredient`, `primary_packs`, `duplicate_recipe`
- Routes: list (search, program, `mine`, inactive), CRUD, `POST /{id}/copy` (copy is owned by the copier; program kept unless sent, null clears it), `PUT /{id}/ingredients` (whole grid: rows with id update, new rows insert, missing rows are deactivated), `GET /{id}/totals?students=N` (with priority-1 pack and packs needed; no prices)
- A unit used by an active recipe can't be deactivated (`unit_usage`)
- Deactivating an inventory item doesn't check recipes; the grid flags inactive items
- Frontend: Recipes library (ResourcePage), recipe detail with ingredient grid, item picker and totals; shared `components/Resource/FilterSelect.tsx`
- Tests: `test_recipes.py` (132 pass, excluding the known recovery-email failure)
- Local `CIL` not migrated yet: run `alembic upgrade head` (back up first) before using the Recipes pages

## Phase 4 (feature/phase4-orders)
- `openpyxl` added to the backend (IT approved, 2026-12-15); `types-openpyxl` in dev
- Migration 3f57762b68f6: order_requests, order_request_recipes, order_request_lines, orders, order_lines, order_line_sources, order_line_adjustments (append-only trigger, like the stock ledger)
- `services/orders.py`: `Scope` (claims + directed programs, computed once per request), `request_access` ('edit' / 'view' / None), `recalculate`, `submit`, `consolidate`, `reopen_request`, `transition`, `cancel`, `adjust_line`, `receive`. `services/order_export.py`: the .xlsx.
- Request flow: draft → submitted → returned → submitted → consolidated. Submitting recalculates from the current recipes. A Director can return a consolidated request while the order is a draft; the order is rebuilt without it.
- Consolidate: Σ submitted lines by item and location − stock on hand → packs of the priority-1 supplier → price in effect today (copied to the line). Re-consolidating a draft keeps packs a Director adjusted. Lines with no supplier get 0 packs and show "No supplier".
- Order flow: draft → finalized (Director) → purchasing_approved → ordered (Admin) → received (`stock:receive`; posts `receive` stock transactions = packs × pack contents). Cancel returns the requests to submitted; after approval only Admin can cancel.
- Stock on hand is subtracted per order, not reserved: two weeks consolidated before a delivery both count the same stock.
- `GET /inventory-items/?level=N`: items allowed at that course level (used by the request's item picker)
- Frontend: My Courses (week chips per offering), request page, Order Board, Orders list, order page (adjust, workflow buttons, record delivery, download). Sidebar group "Ordering".
- Tests: `test_orders.py` (141 pass, excluding the known recovery-email failure)
- Local `CIL` not migrated yet: back up, then `uv run alembic upgrade head`

## Template items removed (2026-12-15)
- The starter template's Items feature is gone: `/items` page and API, `crud.create_item`, the `Item` models and tests. Migration c12333054c7c drops the empty `item` table. Real items are `inventory_items`.
- Sidebar: "Item Categories" and "Item Subcategories" moved into the Inventory group

## Phase 5 (feature/phase5-purchasing)
- Migration 3d31fd2e6048: purchase_orders (number from an identity column, starts at 1001), order_lines.purchase_order_id, order_requests.consumed_at/by, stock_transfers, stock_transfer_lines. Needs an IES change record.
- New claim `stock:transfer` (Director, Admin), seeded by `core/seed.py`: run `python app/initial_data.py` in existing environments
- `services/purchasing.py`: `generate` puts the week's unassigned lines (packs > 0, approved orders, all programs) on one draft PO per supplier; `send` → order becomes `ordered` once all its supplier lines are on sent POs; `cancel` releases the lines. Cancelling an order takes its lines off draft POs and is refused once a PO was sent. "Mark ordered" still works without POs.
- `services/consumption.py`: week N ends on semester start + 7N − 1 days; due the day after, once the order is received. Consumes all active request lines (recipe and manual) at the offering's location, never below zero: the missing part is a shortfall (shown on the page, fix with a stock count). Once per request. Directors can consume one request early (order ordered or received).
- `app/jobs.py`: consumption loop started in `main.py` lifespan every `CONSUMPTION_JOB_MINUTES` (default 60, 0 = off; not started on a `_test` database). Safe with several workers (row locks with skip locked). Run once: `python -m app.jobs`.
- `services/stock.transfer_stock`: refuses moving more than is on hand; locks in a fixed order
- Dashboard costs: packs × frozen price of non-cancelled orders; a line shared by levels is split by requested quantity. Same price visibility as orders (Directors their programs, Admin all; Faculty 403).
- Frontend: Purchase Orders (list, create for week, detail with deliver-by date, note, send, cancel, download), Consumption, Stock Transfers, Dashboard at `/` (CSS bars, no chart library); order page links to its week's POs
- Tests: `test_purchasing.py` (144 pass, excluding the known recovery-email failure)
- Local `CIL` not migrated yet: back up, then `uv run alembic upgrade head` and `python app/initial_data.py`

## Course plans (2026-12-16, feature/course-plans, PR #13)
- Decided with the user: a weekly plan per course (course week → recipes), not a flat recipe list or reusable modules. New requests are pre-filled from it and stay editable.
- Migration 0e268bd1d850: `course_plan_recipes` (course_id, week_no ≥ 1, recipe_id, sort_order; unique per course, week and recipe while active)
- `services/course_plans.py`: `course_week` (request week − offering start week + 1), `planned_recipe_ids` (active recipes only), `apply_plan` (adds missing ones, recalculates). Opening a request applies the plan in a savepoint: if a planned recipe can't be calculated, the request opens empty.
- API: GET `/courses/{id}/plan` (any user), PUT `/courses/{id}/plan/{week}` with `recipe_ids` replaces the week (`academic:write` + program Director or Admin), POST `/order-requests/{id}/apply-plan`. Request detail has `course_week` and `plan_recipe_ids`.
- Frontend: course names on Courses link to `/courses/$courseId` (weekly plan editor; Courses page renamed to `courses.index.tsx`). Request page: "Course week N", "Add planned recipes (n)", "Planned" badge.
- "Order from course plans" (Order Board, `orders:consolidate`): POST `/orders/from-plans` {program, semester, week} → `requests_from_plans` creates and submits a plan-based request for each offering running that week with no request (savepoint per offering); existing requests, including faculty drafts, are left alone and reported (`FromPlansResult`). The page then consolidates and opens the order.
- Demo data (Spring 2027, 5 courses, 36 Culinary demo recipes described "Demo Culinary recipe", plans for all five courses): `backend/scripts/seed_demo_academic.py` → `seed_demo_pastry_plans.py` → `seed_demo_culinary.py`. Run from `backend/` with `PYTHONPATH=. uv run python scripts/<name>.py`; insert-only, safe to re-run. Already applied to local `CIL`.
- Tests: `test_course_plans.py` (152 pass in total, excluding the known recovery-email failure)

## Program report (2026-12-16, feature/course-plans, not committed)
- On demand, per program, semester and week range (default all weeks). Source: active order lines of non-cancelled orders (same as dashboard costs). Per item, summed over weeks and locations: needed, on hand used, to order (base unit), packs, pack label (None if mixed), supplier ("Several" if mixed), avg price per pack, cost = Σ packs × frozen price, unpriced packs, weeks. Grouped by item category (via subcategory; "Uncategorised" last) with subtotals and a program total.
- Access: dashboard PRICE_VIEWERS and `can_view_program` (Directors their programs, Admin all; Faculty 403).
- `services/reports.py` (`build_program_report`, `build_program_report_workbook`, reuses order_export styles); `routes/reports.py`; schemas `ProgramReport*` in models (no table, no migration).
- Frontend: `/reports` (sidebar Ordering → Reports): program, semester, from/to week, stat tiles, category table, Download (.xlsx).
- Tests: `test_reports.py` (153 pass in total, excluding the known recovery-email failure).

## Monthly stock audit (2026-12-17, not committed)
- Plan and decisions: `plans/monthly-audit.md`. Directors count (`stock:audit`) at locations where their programs have active offerings; Admins see all and approve (`stock:audit_approve`). New claims are seeded by `core/seed.py`: run `python app/initial_data.py` in existing environments.
- Migration 9d7b981fde47: stock_audits (one per location and month unless cancelled; period = 1st of month), stock_audit_lines. Needs an IES change record.
- `services/stock_audit.py`: start = snapshot of active items with stock > 0 or a par level (expected qty + unit cost = priority-1 price ÷ pack contents). Count lines (null = open, or skipped); items can be added by hand. Submit needs every line counted or skipped and a reason where |variance| > AUDIT_VARIANCE_PCT % and (no cost or > $AUDIT_VARIANCE_VALUE). Approve (not by the submitter) posts `adjust` transactions of counted − expected (ref_type stock_audit), clamped so stock never goes below zero; posted audits are read-only. Blind audits hide expected qty and values from non-approvers until submitted.
- Overdue: not posted after AUDIT_DUE_DAY (default 10). `app/jobs.py` creates this month's draft audits for every active location on each run (idempotent).
- Spot counts (`POST /stock/counts`, Stock Count page) now need `stock:audit_approve` (Admin). Manual `adjust`/`waste` via `/stock/adjustments` still need `stock:count`.
- Frontend: Stock Audits list (this month's status per location, filters, New audit), audit page (count sheet with save-on-blur, skip, reason, note, add item, submit, return, approve, cancel, .xlsx count sheet + variance), dashboard alert for audits not posted.
- Tests: `test_stock_audits.py`; spot-count test now uses Admin (156 pass in total, excluding the known recovery-email failure).

## Event orders (2026-12-19, feature/event-orders, PR #17)
- Design: `plans/event-orders.md`. Built with the plan's defaults for the open client questions: only Directors/Admin create events (`events:manage`), recipe qty × portions (no event yields), no cost centre, a week whose order is past draft is refused (the message suggests an earlier open week or returning the order to draft).
- Migration 4c90c7497dbb: `events`, `event_staff`; `order_requests.offering_id` nullable + `event_id` (check: exactly one; one active request per event). Needs an IES change record. New claim `events:manage` (Director, Admin) seeded by `core/seed.py`: run `python app/initial_data.py`.
- `services/orders.py`: `RequestCtx` / `request_ctx` / `ctx_access` (offering or event), `event_access` (edit: `orders:request_program` in the program, or `orders:request_own` + `event_staff`), `week_event_requests`, `week_all_requests`; `consolidate` and `reopen_request` include event requests (location = event location).
- `services/events.py`: order week = semester week of need_by_date (`order_week`), `ensure_week_open`, `refresh_status` (planned / requested / done; cancelled stays), `cancel_event` (pulls the request out of a draft order and rebuilds it; refused past draft or once consumed), `event_cost` (estimated at today's priority-1 price until consolidated, then share of order lines × frozen price).
- API `/events`: list (scope: Admin / purchasing all, Directors their programs, Faculty staffed; `upcoming`, program, semester, week, status, type, dates, search), CRUD, `POST /{id}/cancel`, `PUT /{id}/staff` (Faculty role only), `POST /{id}/request` (open or create), `GET /{id}/cost`, `GET /{id}/cost/export` (.xlsx). Request routes accept event requests (no level rules, no course plan, recipes default to portions). Board has `events`; order lines have `events` (names); consumption rows have `event_id`; dashboard `CostRow.is_event`; order .xlsx has "Events <location>" columns.
- Consumption: event requests are due the day after the event date, at the event's location; ledger ref stays `order_request` (ref_id = request id), note "Event: <name>". The plan said `ref_type = event`; kept `order_request` so shortfall reporting works unchanged.
- Changing program, location or order week is refused once the request is consolidated; otherwise the request moves with the event.
- Frontend: sidebar Ordering → Events (list with Upcoming / Past, create/edit dialog), `/events/$eventId` (details, staff, cancel, menu and week-order status, cost vs budget, cost sheet download). The request page doubles as the menu editor ("portions", back to the event). Order Board "Events" section (open, return; "Consolidate"/"Order from course plans" include submitted event menus, also in event-only weeks). Order page and Consumption show an Event badge. Dashboard: "Events" in the level breakdown, Upcoming events panel.
- Not done yet: program report split courses vs events; Playwright tests.
- Tests: `test_events.py` (161 pass in total, excluding the known recovery-email failure).

## Order Board: All programs (2026-12-19, feature/order-board-all-programs)
- Program filter has "All programs" (the default): loads every manageable program's board for the week (one `readOrderBoard` per program), adds a Program column and lists each program's order.
- "Order from course plans" and "Consolidate all" run program by program (each program still gets its own order); programs whose week order is past draft are skipped and reported. With one program it opens the order as before; with all it stays on the board. Frontend only, no API change.

## Distribution report (2026-12-25, feature/distribution-report)
- After a delivery is recorded: what each location and course level (or event) gets, plus "Return to storage" for what's beyond the week's need. Read-only, no table, no migration. No prices.
- `services/distribution.py`: only `ordered` / `received` orders that received something. Per order line, `on_hand_used` then received packs × pack contents are shared between the request lines behind it (`OrderLineSource`). Short: in proportion to need, in whole base units, largest remainder first (`allot`). `partial` = packs missing on an order still `ordered`. Lines without a supplier pack can't be received, so they show "Not received".
- `services/distribution_export.py`: .xlsx (Summary + a sheet per location) and PDF (`reportlab`; a page per location and level, signature line). `reportlab` needs IT approval before release; `types-reportlab` in dev.
- Access: `Scope.can_view_program` (Directors their programs, Admin all, Faculty 403). By purchase order (all programs): `orders:approve_purchasing` or `stock:receive`.
- Frontend: Reports has tabs "Program report" and "Distribution" (`components/Reports/DistributionReport.tsx`); "Distribution" button on the order and purchase order pages once something was received (search params `tab`, `poId`, or `programId`/`semesterId`/`week`).
- Deliveries are recorded per order, not per purchase order, so there's no delivery date per purchase order.
- Tests: `test_distribution.py` (routes and services).
