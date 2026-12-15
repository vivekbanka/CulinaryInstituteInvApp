# Plan: admin-managed units, pack types, aliases and supplier packs

Part of roadmap Phase 1. Decisions: `domain.md` (units and packs; admin-editable). About 7–8 working days.
Builds on Phase 0: `api/permissions.py`, `api/listing.py`, test database `CIL_test`.

## 1. Data model (one Alembic migration and a seed)
New tables follow the conventions: `id` UUID PK, `is_active`, created/updated `_at`/`_by_id`.

| Table | Columns | Rules |
|---|---|---|
| `units` | code (unique, case-insensitive), name, dimension `mass\|volume\|count`, factor_to_base (numeric 18,6, > 0), is_system | one base unit per dimension (g, ml, piece; factor 1, is_system = true) |
| `pack_types` | code (unique), name, description | e.g. case, box, bag, bottle, bucket, can, carton, roll, pack, each, loose (sold by weight or volume) |
| `unit_aliases` | alias (unique, stored trimmed and lower-case), unit_id null, pack_type_id null | database check: exactly one of unit_id / pack_type_id |
| `inventory_items` | code (unique), name, item_subcategory_id, base_unit_id (must be a base unit), density_g_per_ml (null = 1.0), par_level | minimal version here; stock comes later in Phase 1 |
| `supplier_items` | supplier_id, item_id, supplier_sku, priority (1\|2), pack_type_id, inner_count (≥ 1), inner_qty (> 0), inner_unit_id, pack_qty_base (stored), min_order_packs (default 1), order_increment (default 1), pack_label | unique (supplier, item); one priority-1 row per item; inner unit's dimension must match the item's base unit, or convert via density |

`pack_qty_base` = inner_count × inner_qty × inner unit factor (÷ or × density across mass and volume). The server computes it; the client never sends it.

**Seed** (data migration, re-runnable):
- Units:
  - g 1, kg 1000, oz 28.349523, lb 453.59237
  - ml 1, l 1000, fl oz 29.573530, quart 946.352946, half gallon 1892.705892, gallon 3785.411784
  - piece 1, dozen 12
- Pack types: the list above
- Aliases from the spreadsheets:
  - lb/lbs/# → lb; oz → oz; kg → kg
  - cs/case/caes → case; ct/ea/each/pc/pcs/pieces → piece; dz/dozen → dozen
  - btl → bottle; bkt/bucket → bucket
  - gal/1gal/1 gal/gallon → gallon; 1/2gl/half gallon → half gallon; qt/quart → quart
- Role "Admin" with claim `master_data:write` (superusers pass anyway)

## 2. Conversion service (`app/services/units.py`, plain functions)
- `to_base(qty, unit, item=None)` and `convert(qty, from_unit, to_unit, item=None)`; mass↔volume only through `item.density_g_per_ml`, otherwise raise `UnitDimensionError`
- `pack_qty_base(supplier_item)`
- `packs_needed(need_base, supplier_item)`: ceil(need ÷ pack_qty_base) rounded up to `order_increment`, at least `min_order_packs`; 0 if need ≤ 0
- `friendly(qty_base, item)`: display in kg/lb/dozen for screens
- Decimal arithmetic throughout, never floats

## 3. API (all lists use `apply_search` / `apply_sorting` / `paginate`)
Reads: any logged-in user. Writes: `Depends(has_permission("master_data:write"))`.

| Endpoint | Notes |
|---|---|
| `GET/POST /units`, `GET/PUT /units/{id}` | `include_inactive` param for admins; system units: 409 on edit or deactivate |
| `POST /units/{id}/deactivate`, `/activate` | 409 with usage list if active items or packs use it |
| `GET /units/{id}/usage` | supplier items and items that use the unit |
| `POST /units/{id}/preview` | body = proposed factor → affected supplier items with old and new `pack_qty_base` |
| same set for `/pack-types` | usage = supplier items |
| `GET/POST /unit-aliases`, `PUT /unit-aliases/{id}`, deactivate/activate | 422 unless exactly one target |
| `GET /unit-aliases/resolve?text=50 lbs bag` | parser test: returns {pack_type, inner_qty, inner_unit} or unresolved |
| `GET/POST /inventory-items`, `PUT /{id}` | minimal CRUD |
| `GET/POST /inventory-items/{id}/supplier-items`, `PUT /supplier-items/{id}` | pack fields; response includes computed `pack_qty_base` and `friendly` |
| `GET /users/me/permissions` | list of "type:value" for the UI ("*" for superuser) |

Changing a unit factor or pack contents recomputes `pack_qty_base` for every affected supplier item **in the same transaction**. Order lines (Phase 4) copy `pack_qty_base` and `pack_label`, so past orders never change.

## 4. Frontend
- `usePermissions()` hook from `/users/me/permissions`; sidebar group **Master Data** (Units, Pack Types, Unit Aliases) shown only with `master_data:write`. Hiding in the UI is a convenience; the server enforces it.
- Pages copy `routes/_layout/location.tsx`: search, sort, paging, show-inactive toggle, Add/Edit dialogs, Deactivate confirm (shows the usage list when blocked)
- Units edit: a factor change opens a preview dialog (affected items, old → new) before saving; system units are read-only with a lock badge
- Aliases: target picker (unit or pack type) and a "Test text" box calling `/resolve`
- Item page, "Suppliers & prices" tab: pack editor (pack type, inner count × qty + unit, min order, step) with a live "= 16,340 g (36 lb)" preview and a label suggestion
- Theme tokens only (`docs/brain/theme.md`)

## 5. Tests
- Service: each dimension, density path, wrong-dimension error, rounding with increment and minimum, Decimal precision, the spreadsheet's 453 g pack stays 453 g
- API: 403 without the claim; 409 on system unit edit; deactivate blocked when used; factor change recomputes packs atomically (forced failure rolls back); alias exactly-one rule; case-insensitive unique codes; `/resolve` on real spreadsheet strings ("50 lbs bag", "2.2 lb box", "12/3 oz", "caes")
- Playwright: admin adds a unit and an alias; a faculty user doesn't see Master Data

## 6. Build order
| Step | Work | Days |
|---|---|---|
| 1 | Models, migration, seed, Admin role and claim | 1 |
| 2 | Conversion service and tests | 0.5 |
| 3 | Units, Pack Types, Aliases APIs (usage, preview, deactivate) and tests | 1.5 |
| 4 | Inventory items and supplier items with pack fields, recompute | 1.5 |
| 5 | `/users/me/permissions`, `usePermissions`, sidebar group | 0.5 |
| 6 | Pages: Units, Pack Types, Aliases, pack editor | 1.5–2 |
| 7 | Playwright smoke, docs (`status.md`), generate client | 0.5 |

## 7. Done when
- Admins can add, edit and deactivate units, pack types and aliases; non-admins get 403 and don't see the screens
- System units can't be changed; units and pack types in use can't be deactivated
- Pack contents are always server-computed and recomputed atomically on a factor change; the preview matches what gets saved
- `/resolve` parses the spreadsheet's unit strings, and unparseable ones are reported, not guessed
- All tests pass on `CIL_test`; 0 TS errors

## Needs approval or a change record
- Schema change (IES change record, SOC 2)
- No new libraries in this slice (`openpyxl` is only needed for the import and Excel export)
