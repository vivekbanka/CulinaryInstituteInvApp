# CulinaryInstituteInvApp (CilInventory)

Inventory app for a culinary institute. Built on the FastAPI full-stack template.
Backend: FastAPI + SQLModel + Alembic + Postgres (`backend/app`). Frontend: React + Vite + TanStack Router/Query + Chakra UI v3 (`frontend/src`).

## Read on demand (don't load unless the task needs it)
- `docs/brain/status.md`: what's built, gaps, known bugs. **Read before starting a feature.**
- `docs/brain/backend.md`: model/route conventions, auth/RBAC, how to add a module
- `docs/brain/frontend.md`: page/component pattern, client generation
- `docs/brain/domain.md`: how ordering works today (Cuisine and Pastry spreadsheets), mapping to models. **Read before designing inventory/order features.**
- `docs/brain/roadmap.md`: agreed phased implementation plan. **Check before starting inventory/order work.**
- `docs/brain/roles.md`: Faculty / Director / Admin permission matrix. **Check before adding an endpoint or screen.**
- `docs/brain/import.md`: one-time import of the legacy Cuisine/Pastry workbooks (runs only on an empty inventory)
- `docs/brain/theme.md`: brand colors/fonts. **Read before any UI/styling change.**
- `development.md` / `deployment.md`: template docs (long, open only if needed)

## Commands
- Full stack: `docker compose watch`. API docs at http://localhost:8000/docs
- Migrations (in backend): `alembic revision --autogenerate -m "msg"` then `alembic upgrade head`
- Backend tests: `cd backend && POSTGRES_DB=CIL_test uv run pytest`. **Never against `CIL`**: teardown deletes all users.
- Backend lint/format: `backend/scripts/lint.sh`, `backend/scripts/format.sh`
- Frontend: `npm run dev`, `npm run build`, `npm run lint` (biome)
- Regenerate TS client after API changes: `scripts/generate-client.sh` (rewrites `frontend/src/client/*.gen.ts`)

## Rules
- UI colors and fonts come only from theme tokens (`bg`, `fg`, `border`, `colorPalette="brand|gold|sage"`). No hex values or `teal` in components.
- Never hand-edit `frontend/src/client/*.gen.ts` or `frontend/src/routeTree.gen.ts`; regenerate them.
- All models live in one file, `backend/app/models.py`. Every model change needs an Alembic migration.
- Deletes are soft deletes (set the active flag to false). List endpoints return only active rows.
- `.env` holds secrets: never print or commit its values.
- Token budget: skip `openapi.json`, `release-notes.md`, `*.gen.ts` and `package-lock.json`. Grep them, don't read them whole.
