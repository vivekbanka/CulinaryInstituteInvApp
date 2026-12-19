# Plan: ad-hoc event orders (proposed 2026-12-18, built 2026-12-19: see status.md)

The school runs events that aren't part of any course week, such as Open House, Graduation Buffet, a donor dinner, catering for another department or a competition. Staff need to order for them outside the course plans. About 1.5 weeks.

**Decided 2026-12-18 (user):** an event's needs are ordered **with its program's weekly order**. Its request is consolidated into that week's order with the course requests, so packs are rounded together and no extra order, PO or delivery is made. There's no separate rush order.

## What exists today
- `order_requests` belong to an offering and week (`offering_id` NOT NULL, unique per offering and week). An event has no offering.
- `orders` (one per program, semester, week), `purchase_orders`, receiving and consolidation work per week and don't need to change: an event request is just one more submitted request in the week.
- Recipes give quantities per student. For an event, read that as **per portion**: the event's portion count replaces the student count.
- Consumption runs only for course requests.

## 1. Data model (one migration; needs an IES change record)
| Table | Columns | Rules |
|---|---|---|
| `events` (new) | id, name, event_type (`open_house\|graduation\|catering\|competition\|demo\|other`), program_id (whose weekly order it joins; approval and cost), semester_id + week_no (the order week, derived from need_by_date), location_id (where it's prepared and stock is drawn), event_date, need_by_date (default: the event week's delivery, i.e. the event date's own semester week), portions, budget (optional, money), contact / client (free text), status `planned\|requested\|done\|cancelled`, note, plus AuditFields | need_by_date ≤ event_date; portions ≥ 0; need_by_date must fall inside a semester week |
| `event_staff` (new) | event_id, user_id, is_active | like `offering_faculty`: Faculty assigned here can edit the event's request |
| `order_requests` | `offering_id` → nullable; add `event_id` (nullable FK) | check: exactly one of offering_id / event_id. Existing unique index stays (offering, week). New partial unique index: one active request per event. `week_no` = the event's week |

`orders`, `order_lines`, `order_line_sources`, `purchase_orders`, stock and prices don't change. `order_line_sources` already traces each order line back to request lines, so it shows which event a line came from.

## 2. Which week an event joins
- The order week is the semester week containing **need_by_date** (when the food must be in-house). By default that's the event date's week. Set it a week earlier if the delivery has to come before the event week.
- Short notice: if that week's order is past **draft** (finalized or later), the event can't join it. The screen says so and offers (a) an earlier week whose order is still draft, or (b) asking the Director to return the order to draft. Nothing is ordered outside the weekly cycle.
- Events outside any semester week can't be created (no weekly order exists then).

## 3. Workflow
1. **Create event** (Director for their programs, Admin any): name, type, date, location, portions, budget. The order week is shown; assign staff (optional).
2. **Plan the menu**: the event page reuses the request editor. Pick recipes with portions for each (defaults to the event's portions), then add extra items by hand: paper goods, rentals, "Special Events" items. Course level rules **don't apply** (an event has no level).
3. **Submit**: the request is submitted and waits for the week's consolidation, like a course request. The Director can return it with a note.
4. **Consolidate**: the Order Board lists events for the week under "Events", next to courses (submitted / missing). "Consolidate" and "Order from course plans" include submitted event requests. From there it's the existing flow: finalize, approve, PO, receive.
5. **Consume**: the day after event_date (once the week's order is received), the job consumes the event's request lines at its location (`ref_type = event`), never below zero. Shortfalls are shown as today. A Director can consume early.
6. **Cancel**: while the order is a draft, cancelling the event deactivates its request, and the order is rebuilt without it (same as returning a request). After that, only a Director can return the order to draft first.

## 4. Stock
Consolidation subtracts on-hand stock for the whole week at once, so event and course needs share stock correctly: no double counting inside the week.

## 5. Costs and reports
- Event cost = its share of the week's order lines: lines shared with courses are split by requested quantity (the dashboard's existing rule) × frozen price.
- Event page: estimated cost (today's prices) before consolidation, actual after; cost per portion; budget vs. actual, with a warning over budget.
- Dashboard costs: events as their own series next to levels. Upcoming events with their request status.
- Program report: an option to split courses vs. events. Event cost sheet export (.xlsx).

## 6. Permissions (`roles.md`)
| Claim | Faculty | Director | Admin |
|---|:-:|:-:|:-:|
| `events:manage` (new: create, edit, cancel events in their programs; assign staff) | | ✓ | ✓ |
| edit an event's request | if assigned in `event_staff` (uses `orders:request_own`) | their programs (`orders:request_program`) | ✓ |
| consolidate, finalize, export, approve, POs, receive | existing claims, unchanged | | |

Prices are hidden from Faculty, as they are on course requests. Seeded by `core/seed.py` (run `python app/initial_data.py`).

## 7. API
- `/events`: list (filters: program, semester, week, date range, status, type; scoped like offerings), CRUD, `PUT /events/{id}/staff`
- `POST /events/{id}/request` (creates or opens the request), then the existing `/order-requests/{id}` routes (recipes, lines, submit, return)
- `GET /events/{id}/cost`
- Services: `services/events.py` (create, derive week, check the week's order is draft, cancel). `orders.consolidate` / `request_access` / scope accept event requests; `consumption` handles them. Request responses carry `event` or `offering`.

## 8. Frontend
- Sidebar Ordering → **Events**: list with an upcoming / past toggle; columns date, name, program, location, portions, order week, status, cost (price viewers only)
- `/events/$eventId`: header (details, edit), menu (request editor reused: recipes × portions, extra items, totals), status of the week's order, cost vs. budget
- Order Board: "Events" section for the week. Order page: lines show an event badge in their sources.
- Theme tokens only (`theme.md`).

## 9. Build order
1. Migration, models, `events` CRUD, `event_staff`, claim (2 days)
2. Event requests: nullable offering, portions, no level rules, event page and menu (3 days)
3. Consolidation and Order Board section, cancel and return rules (1–2 days)
4. Consumption, cost, dashboard and report changes (2 days)
5. Tests `test_events.py`: joins weekly order, packs rounded with courses, week order not draft, scope, cancel, consumption; update `status.md`, `roles.md`

## Open questions for the client
- Can Faculty create events themselves (as a proposal a Director approves), or only Directors?
- Who pays: are some events charged to another department or an outside client (needs a cost center / invoice reference)?
- Is a menu for 100 guests equal to recipes × 100 portions, or do event recipes need their own yield (e.g. "serves 20")?
- What happens to an event that comes up after its week's order is finalized: reopen the order, or move it to the next open week?
