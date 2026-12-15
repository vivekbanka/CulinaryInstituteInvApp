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
- GET list: filter active, `search` (ilike), `sortBy`/`sortOrder`, `skip`/`limit`, returns `{data, count}`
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
- Helpers in `core/security.py`: `has_claim_in_token`, `has_role_in_token` (unused)
- `get_current_active_superuser` exists in deps.py
- Superuser is seeded from `.env` FIRST_SUPERUSER (`initial_data.py`)
