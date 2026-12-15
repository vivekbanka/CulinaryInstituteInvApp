# Roles and permissions (agreed 2026-12-14)

Three roles: **Faculty**, **Director**, **Admin**. Roles are rows in `roles`; permissions are `roleclaims` rows ("type:value") checked by `app/api/permissions.py`. Superusers pass every check.
Faculty see only offerings they're assigned to (`offering_faculty`). The queries enforce this, not just the screens.

| Permission (claim) | Faculty | Director | Admin |
|---|:-:|:-:|:-:|
| `recipes:read` (recipe library) | ✓ | ✓ | ✓ |
| `recipes:write_own` (create and edit own recipes) | ✓ | ✓ | ✓ |
| `recipes:write_any` (edit anyone's recipe) | | ✓ | ✓ |
| `orders:request_own` (create and submit requests for own courses) | ✓ | | ✓ |
| `orders:view_program` (all requests and orders in a program) | | ✓ | ✓ |
| `orders:consolidate` (return or reopen requests, consolidate, adjust, finalize) | | ✓ | ✓ |
| `orders:export` (download the order form) | | ✓ | ✓ |
| `orders:approve_purchasing` (approve, mark ordered) | | | ✓ |
| `stock:receive` (record deliveries) | | | ✓ |
| `stock:count` (stock counts and adjustments) | | ✓ | ✓ |
| `prices:write` (supplier prices) | | | ✓ |
| `master_data:write` (units, pack types, aliases, items, suppliers, categories, locations) | | | ✓ |
| `academic:write` (programs, semesters, courses, offerings, assign faculty) | | ✓ | ✓ |
| `users:manage` (users, roles, role assignments) | | | ✓ |
| catalog read (items, suppliers, units, courses: every logged-in user) | ✓ | ✓ | ✓ |

Notes:
- Director is the supervisor role from the roadmap. Purchasing approval, receiving and prices go to Admin.
- A user can hold several roles (e.g. a Director who also teaches gets Faculty too).
- Seeded by a data migration (roles plus claims), so every environment matches. Admins can still change role claims on the Role Claims page.
- To confirm: one Director per program, or Directors across all programs (until then, Directors see all programs).
