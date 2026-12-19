# Domain: how ordering works today (from spreadsheets, Dec 2026)

Sources were two workbooks kept outside the repo (no prices are copied here): "Order Cuisine cell blocked.xlsx" (Cuisine) and "OCTOBER 2023.xlsx" (Pastry, 10-week term).
The app should replace them. Today's `Item` model is only the template placeholder.

## Cuisine order form (simple)
- One sheet per week. Header: term, sign-off by Head Chef then Purchasing, student count per level (1–5).
- Catalog of about 209 items in 24 sections (Beef, Veal, Lamb, Pork, Duck, Chicken, Seafood, Vegetable, Dairies, Cheese, Misc, world cuisines like Chinese/Thai/Indian/Mexican/Peruvian/Mediterranean, Spices).
- Columns: item code (e.g. `155135-1`), name, unit (lb/each), packaging, unit price, levels allowed (e.g. "1 2 4"), quantity for each of Levels 1–5, total quantity, total cost (quantity × price).
- The sheet is protected: only the level-quantity columns can be edited. Prices and formulas are locked.

## Pastry term planner (recipe-driven)
- **Recipe sheet per class/module** (about 68: Intro Sanitation, Tarts, Chou Paste, Croissants, Wedding Cake, Chocolate Tempering, Open House, Graduation Buffet…). "(2)" = variant for another level or campus.
  - rows = ingredients (unit grams/pieces); columns = the recipes taught in that class; cell = quantity per student
  - Z = total per student, AA = pack size, AB = packs needed, AC = order unit (box/quart/gallon)
- **Weekly sheet (WEEK 1–10)** = purchase list for the week:
  - level columns: L1 North, L1 South, L2 North, L2 South, L3, L4, L5, each with a student count
  - qty per level = class recipe sheet's Z × students at that level
  - North and South each: packs = ROUNDUP(campus qty / pack size); cost = packs × unit price
  - each ingredient has a first and second supplier
- 305 ingredient rows in about 25 sections: Dairy, Dairy Free, Sugars, Flour, Oil, Fruits & Vegetables, Spices, Staple Dry, Canned/Candied Fruit, Extracts, Nuts, Colorings, Chocolate, Frozen Fruit & Purée, Alcohols, Paper Goods & Supply, Gloves, Containers, Lids, Special Events…

## Units and packs (what the spreadsheets show)
- Recipes are in grams (most), or count (ct/ea/pieces); supplies use their pack unit directly (roll, cs, pack, box).
- Pastry: each item has a pack size in recipe units and an order-unit label, e.g. butter box = 16,340 g, eggs box = 180 pcs, flour "50 lbs bag" = 22,600 g, milk gallon = 3,784 g, liqueur btl = 750 g, purée "2.2 lb box" = 1,000 g, cheese "lbs" = 453 g (ordered by the pound). Packs = ROUNDUP(need ÷ pack size).
- Pastry order units: lbs (169), box (23), btl (17), 2.2 lb box (15), ct (12), gallon, can, bucket (10 each), each, cs, 50 lbs bag, roll, bag, pack, quart, half gallon.
- Cuisine has no conversion: it orders directly in free-text units (case 80, lb 48, lb/case 17, each 16, oz 11, bag, dozen/case, can, gal…), with a packaging column like "5", "12ct", "10lb/box", "12/3 oz", "18/25 pc".
- Data problems to clean during import:
  - typos: "caes", "lb?case"
  - sizes inside unit names: "50 lbs bag", "15.4 lbs bucket"
  - liquids measured in grams (gallon = 3,784 g assumes 1 g = 1 ml; oil is really about 0.92)
  - a pound is 453 g in the sheets (really 453.6)
  - Apple sauce can = 2.2 g (almost certainly 2.2 kg)

## Supplier codes
RD Restaurant Depot · S Sysco · MF Martin Food · A Amazon · H Hardy's · K Kroger · L Lyly's · WR Web Restaurant · B Borden · R Rodney · D (not defined in the legend)

## Mapping to the app
| Spreadsheet concept | App today | Needed |
|---|---|---|
| Ingredient (unit, pack size, order unit, price, section) | ItemCategory / ItemSubCategory | Inventory item model linked to category |
| First and second supplier | Suppliers API (no page) | item ↔ supplier link with priority |
| Levels, student counts, North/South campus | Semesters, Courses, Locations | `level` (1–5) field on Course; offering = course × semester × location (North/South) with student count |
| Recipe: ingredient quantity per student | none | Recipe and RecipeIngredient |
| Class uses recipes | none | Course/Module ↔ Recipe |
| Weekly order = Σ(recipe qty × students), rounded up to packs, × price | none | order generation, split by campus |
| Head Chef then Purchasing sign-off | none | order status workflow (draft → chef approved → purchasing approved) |
| Locked cells, only instructors edit quantities | Roles / claims (not enforced) | per-role permissions |

## Decisions
- 2026-12-14: Level is a property of a Course (`courses.level`, 1–5), not its own entity. Offerings get their level from the course; item level rules (Cuisine "levels allowed") check the course level.
- 2026-12-14: North and South are Locations (areas) within the same single campus. They are rows in the existing `locations` table; no campus entity is needed. Offerings get a `location_id`; order packs are rounded up per location, as in the spreadsheet.
- 2026-12-14: Keep price history. Prices live in `supplier_item_prices` (supplier_item_id, unit_price, effective_from, effective_to null = current), never overwritten. Order lines copy the price in effect when the order is generated, so past orders keep their original cost.
- 2026-12-14: One order per program per week (Culinary, Bakery/Pastry, …). Programs are a managed list (`programs` table), and each course belongs to one (`courses.program_id`). Orders are unique on (program, semester, week). Lines keep offering and location, so instructors fill in lines for their own offerings and the Head Chef approves the program's whole order.
- 2026-12-14: Track stock from the start. Stock is kept per item and location in an append-only ledger (`stock_transactions`) plus a running balance (`stock_levels`). Order generation subtracts stock on hand.
- 2026-12-14: Faculty log in and create order requests for their own courses only (one per offering per week). A supervisor (Admin or a supervisor role such as Head Chef) consolidates all submitted requests for a program and week into one order form and can download it. Faculty see only their own courses; supervisors see the whole program. Built in Phase 4. Assumption: several faculty can be assigned to one offering.
- 2026-12-14: Recipes drive ordering for all programs. A recipe lists ingredient quantities per student. On an order request, faculty pick recipes and the number of students (defaulting to the offering's student count). The system calculates the order lines, faculty add any extra items by hand, and then submit. Assumptions: faculty and supervisors can create recipes (faculty edit their own; supervisors edit any); calculated lines aren't edited directly (change the recipe or student count, or add an extra line).
- 2026-12-14: Faculty need in base units (g, ml, piece); orders go out in purchase packs. Each supplier item defines its pack (order unit such as case, box, bag, bottle, lb, dozen) and the pack's contents in base units, optionally nested (case = 12 × 3 oz). Packs = ceil(need ÷ pack contents) at consolidation, with an optional minimum order and order increment.
- 2026-12-14: Admin users maintain units, pack types, unit aliases and supplier-item packs in the app (add, edit, deactivate). Base units (g, ml, piece) are system rows and can't be edited. Edits never change past orders: order lines copy the pack contents and label when they're calculated.
- 2026-12-14: Three roles: Faculty, Director, Admin (`roles.md`). Director is the supervisor: consolidates, finalizes and downloads orders. Admin does everything, including purchasing approval, receiving, prices, master data and users.
- 2026-12-14: Directors are assigned to programs and can create and submit order requests for any course in their programs (as well as consolidate them). They see only their own programs.
- 2026-12-18: Ad-hoc events (Open House, graduation, catering…) are ordered with their program's weekly order: the event's request is consolidated into that week's order with the course requests. No separate rush orders. Design: `plans/event-orders.md`.

## Open questions for the client
- Should there be a weekly submission deadline for faculty requests (e.g. Thursday noon for next week)?
