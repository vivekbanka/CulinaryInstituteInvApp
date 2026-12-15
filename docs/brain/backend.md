# Backend conventions

Layout: `app/models.py` (all tables and schemas), `app/api/routes/<module>.py`, registered in `app/api/main.py`. `app/crud.py` covers only users and items. Domain routes query the session directly.

## Model pattern (per module X, plural names for newer modules)
`XBase` (shared fields) → `XCreate`, `XUpdate` (all optional) → `X(table=True)` with:
- UUID PK (newer: `id`; older: `<name>_id`, e.g. `role_id`, `item_category_id`)
- active flag, `created_at`/`updated_at`, `created_by_id`/`updated_by_id` FK to `user.id`
- `created_by`/`updated_by` relationships need `sa_relationship_kwargs={"foreign_keys": "[X.created_by_id]"}` (two FKs point to user)
- `XPublic`, plus `XPublicList {data, count}`

## Route pattern (copy `routes/location.py` or `routes/courses.py`)
- `router = APIRouter(prefix="/xs", tags=["X"])`. The tag becomes the TS `XService` name.
- deps: `SessionDep`, `CurrentUser` from `app/api/deps.py`
- GET list: filter active, then `apply_search`, `apply_sorting` and `paginate` from `app/api/listing.py` (sorting only on real columns, limit capped at 500); returns `{data, count}`
- POST: `X.model_validate(x_in, update={created_by_id, updated_by_id})`
- PUT/DELETE: superuser only; DELETE is a soft delete; set `updated_at`/`updated_by_id`

## Add a module checklist
1. models in `models.py`
2. `alembic revision --autogenerate`, review the file, `alembic upgrade head`
3. route file and `include_router` in `api/main.py`
4. `scripts/generate-client.sh`
5. frontend page (see frontend.md)

## Auth / RBAC
- OAuth2 password login at `/api/v1/login/access-token`. JWT HS256 holds `sub`, `is_superuser`, `roles[]`, `claims{type: [values]}`.
- Permissions: `app/api/permissions.py`. A permission is "type:value" and maps to `roleclaims` (role_claim_type, role_claim_value) via active `userrole` and `roles` rows. It's checked against the database on each request; superusers pass every check.
  - `@router.post("/", dependencies=[Depends(has_permission("orders:submit"))])`
  - also `has_any_permission([...])`, `has_all_permissions([...])`, `user_has_permissions(session, user, [...])`
  - failures are 403 "Not enough permissions"
- `get_current_active_superuser` in deps.py for superuser-only routes
- Token helpers in `core/security.py` (`has_claim_in_token`, …) are unused; prefer the database check
- Superuser is seeded from `.env` FIRST_SUPERUSER (`initial_data.py`)

## New tables (from roadmap Phase 1 on)
- primary key `id` (UUID), `is_active`, `created_at`/`updated_at`, `created_by_id`/`updated_by_id`

## Tests
- Run against a separate database: `cd backend && POSTGRES_DB=CIL_test uv run alembic upgrade head && POSTGRES_DB=CIL_test uv run pytest`
- conftest refuses any database whose name doesn't end in `_test` (teardown deletes all users)
- Clean up rows you create (roles, locations…), or the user delete at teardown fails on foreign keys
