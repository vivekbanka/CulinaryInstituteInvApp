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
- `backend/app/api/permissions-dependency.py` has a hyphen in its name, so it can't be imported. `has_permission()` is unused. Endpoints check only `is_superuser`.
- JWT carries roles/claims (`core/security.py`), but nothing reads them on the server.
- `core/security.py` has `print(encoded_jwt)`, which puts tokens in the logs. Remove it.
- Permission failures return 400 in most routes (should be 403).
- The active flag has different names per table: `is_active`, `location_is_active`, `role_claim_isactive`.
- `sortBy` is passed to `getattr(Model, ...)` with no allow-list.
- Uncommitted (at time of writing): `courses.py` create no longer checks that the semester exists and is active. Update still checks.
- `.DS_Store` files are tracked in git.
