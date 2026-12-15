# Status (as of 2026-12-14, branch feature/phase1-master-data)

## Modules
| Module | Table | API prefix | FE page | Notes |
|---|---|---|---|---|
| Users/Auth | user | /users, /login | /admin, /settings | template |
| Items | item | /items | /items | template stub (title/description/owner), not real inventory yet |
| Item Category | itemcategory | /itemsCategory | /category | has search; seed: `postgres/ItemCategory.py` |
| Item Sub Category | itemsubcategory | /itemsSubCategory | /subcategory | sidebar link commented out |
| Roles | roles | /roles | /roles | |
| Role Claims | roleclaims | /role-claims | /rolesclaims | |
| User Roles | userrole | /userroles | /userrole | |
| Locations | locations | /locations | /location | |
| Semesters | semesters | /semesters | **none** | API and TS client only |
| Courses | courses | /courses | /courses | FK semester_id; also GET /courses/semester/{id} |
| Suppliers | suppliers | /suppliers | /suppliers | `code` (RD, S…); writes need `master_data:write` |
| Units | units | /units | /units | seeded; g/ml/piece are system units (locked); factor edit previews and recomputes packs |
| Pack types | pack_types | /pack-types | /pack-types | seeded (case, bag, box…) |
| Unit aliases | unit_aliases | /unit-aliases | /unit-aliases | seeded from spreadsheets; `GET /unit-aliases/resolve?text=` parses "50 lbs bag" |
| Inventory items | inventory_items | /inventory-items | /inventory | base unit g/ml/piece; density for mass↔volume |
| Supplier items (packs) | supplier_items | /inventory-items/{id}/supplier-items, /supplier-items | dialog on /inventory | priority 1/2 (one first choice); `pack_qty_base` computed on server |
| Prices | supplier_item_prices | /supplier-items/{id}/prices | dialog on /inventory | history kept; one open price; `prices:write` |
| Stock | stock_levels, stock_transactions, stock_counts | /stock | /stock, /stock-history, /stock-count | ledger is append-only (DB trigger); never below zero |

## Gaps / next likely work
- Phase 1 leftovers: spreadsheet import script (needs `openpyxl`: IT approval pending), Playwright tests for the new pages
- Frontend page for Semesters
- Phase 2: programs, course level and program, offerings, faculty and director assignment (see roadmap.md)

## Known issues
- Tests can't build the password-recovery email: `app/email-templates/build/` isn't in the repo (compile the .mjml sources). `test_recovery_password` fails until then.
- Claim checks (`api/permissions.py`) are enforced on Phase 1 routes and suppliers. Older routes (category, location, courses, roles…) still check only `is_superuser`.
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
