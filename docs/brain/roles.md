# Roles and permissions (agreed 2026-12-14)

Three roles: **Faculty**, **Director**, **Admin**. Roles are rows in `roles`; permissions are `roleclaims` rows ("type:value") checked by `app/api/permissions.py`. Superusers pass every check.
Scope: Faculty see only offerings they're assigned to (`offering_faculty`); Directors see only programs they direct (`program_directors`). The queries enforce this, not just the screens. Admins see everything.

| Permission (claim) | Faculty | Director | Admin |
|---|:-:|:-:|:-:|
| `recipes:read` (recipe library) | ✓ | ✓ | ✓ |
| `recipes:write_own` (create and edit own recipes) | ✓ | ✓ | ✓ |
| `recipes:write_any` (edit anyone's recipe) | | ✓ | ✓ |
| `orders:request_own` (create and submit requests for own courses) | ✓ | | ✓ |
| `orders:request_program` (create and submit requests for any course in their programs) | | ✓ | ✓ |
| `orders:view_program` (all requests and orders in their programs) | | ✓ | ✓ |
| `orders:consolidate` (return or reopen requests, consolidate, adjust, finalize) | | ✓ | ✓ |
| `orders:export` (download the order form) | | ✓ | ✓ |
| `orders:approve_purchasing` (approve, mark ordered, purchase orders) | | | ✓ |
| `events:manage` (create, edit, cancel events in their programs; assign event staff) | | ✓ | ✓ |
| `stock:receive` (record deliveries) | | | ✓ |
| `stock:count` (manual adjustments and waste, par levels; consumption for their programs) | | ✓ | ✓ |
| `stock:transfer` (move stock between locations) | | ✓ | ✓ |
| `stock:audit` (monthly stock audits: start, count, submit, at their programs' locations) | | ✓ | ✓ |
| `stock:audit_approve` (return or approve and post audits, any location; spot stock counts) | | | ✓ |
| `prices:write` (supplier prices) | | | ✓ |
| `master_data:write` (units, pack types, aliases, items, suppliers, categories, locations) | | | ✓ |
| `academic:write` (semesters; courses and offerings in their programs; assign faculty) | | ✓ | ✓ |
| `academic:all` (every program: create and edit programs, assign Directors, manage any course or offering) | | | ✓ |
| `users:manage` (users, roles, role assignments) | | | ✓ |
| catalog read (items, suppliers, units, courses: every logged-in user) | ✓ | ✓ | ✓ |

Notes:
- Director is the supervisor role from the roadmap. Purchasing approval, receiving and prices go to Admin.
- A user can hold several roles (e.g. a Director who also teaches gets Faculty too).
- Seeded by `core/seed.py` at startup (idempotent; adds missing claims), so every environment matches. Admins can still change role claims on the Role Claims page.
- Event menus (requests) are edited by Faculty assigned in `event_staff` (with `orders:request_own`) and by Directors of the event's program (`orders:request_program`). Prices stay hidden from Faculty.
- Directors are assigned per program (`program_directors`; a program can have several Directors and a Director several programs). Requests a Director creates for a course record the Director as creator, so it's clear who entered them.
