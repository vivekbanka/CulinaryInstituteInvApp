# Status (as of 2026-12-14, commit 5807703)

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
| Suppliers | suppliers | /suppliers | **none** | API and TS client only |

## Gaps / next likely work
- Frontend pages for Semesters and Suppliers
- Real inventory: stock items, recipes, weekly order generation, approvals (see domain.md)
- RBAC is not enforced (see below)
- Tests cover only the template (users, items, login)

## Known issues
- Tests can't build the password-recovery email: `app/email-templates/build/` isn't in the repo (compile the .mjml sources). `test_recovery_password` fails until then.
- Claim checks (`api/permissions.py`) work, but no route uses them yet. Routes still check only `is_superuser`. Roles and claims get wired in roadmap Phase 4.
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
