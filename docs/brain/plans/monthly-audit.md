# Plan: monthly stock audit (built 2026-12-17; see status.md)

Every month each location is counted. The counts are reviewed and approved, then the stock is adjusted to match. About 2 weeks.

## What exists today
- `stock_levels` holds on-hand stock per item and location. `stock_transactions` is an append-only ledger (a DB trigger blocks UPDATE and DELETE). It already has the `adjust` type.
- **Stock Count** page (`/stock-count`, `POST /stock/counts`): counts are entered once and posted straight away as `adjust` transactions (`record_stock_count`). There's no review, no record of the expected quantity, no reason for the difference, no value and no monthly schedule.
- `app/jobs.py` already runs an hourly background loop (for consumption) that the audit reminders can reuse.

The monthly audit builds on these. The ledger and the `adjust` transaction stay as they are; what's new is a workflow around them.

## 1. Data model (one migration; needs an IES change record)
| Table | Columns | Rules |
|---|---|---|
| `stock_audits` | id, location_id, period (first day of the month), status `draft\|counting\|submitted\|approved\|posted\|cancelled`, blind (bool), note, started_at/by, submitted_at/by, approved_at/by, posted_at/by, plus AuditFields | one per location and month (partial unique index where status ≠ cancelled) |
| `stock_audit_lines` | id, audit_id, item_id, expected_qty (snapshot of on hand when counting starts), counted_qty (null = not counted yet), counted_at/by, unit_cost (snapshot, per base unit), reason_code, note, adjust_txn_id | unique (audit_id, item_id); counted_qty ≥ 0 |

- Variance = counted − expected. Value = variance × unit_cost. Both are computed when read, not stored.
- Reason codes (a fixed enum, editable later): `count_error`, `waste_spoilage`, `unrecorded_use`, `receiving_error`, `transfer_error`, `unexplained`.
- `unit_cost` = price of the priority-1 supplier in effect ÷ pack contents in base units. It's null when the item has no supplier, and such lines show "no value".

## 2. Workflow
1. **Create:** either the monthly job does it (on the 1st, for every active location) or a Director starts one by hand. It begins in `draft`.
2. **Start counting:** takes a snapshot of every item with stock or a par level at that location: `expected_qty` = on hand now, and `unit_cost`. The status becomes `counting`. Items can be added by hand, for example ones found on the shelf that aren't in the system.
3. **Count:** counters enter quantities, and the counts save as they go, so several people can count different sections at once. In **blind mode** the expected quantity is hidden from counters.
4. **Submit:** allowed only when every line is counted (or deliberately marked "skip, not counted"). Lines over the variance threshold (for example ±10 % **and** ±$25; settings) must have a reason before the audit can be submitted.
5. **Review:** the approver sees the variance table sorted by value, then either **returns** it with a note (status back to `counting`) or **approves** it.
6. **Post (on approve):** in one database transaction, each line with a variance posts an `adjust` transaction of qty = counted − expected, with `ref_type="stock_audit"` and the audit id. Status becomes `posted`, and the audit is read-only from then on.

**Stock that moves during the count:** we don't freeze stock. Orders, deliveries, consumption and transfers carry on as normal. Posting applies the *difference* found at the snapshot, so movements after the snapshot are kept. The count sheet warns that items received or used after counting started should be counted as they were at the snapshot, or recounted.

**Segregation of duties (SOC 2):** the approver must be a different user from the one who submitted. The server enforces this.

## 3. Permissions (new claims, seeded by `core/seed.py`)
| Claim | Faculty | Director | Admin |
|---|:-:|:-:|:-:|
| `stock:audit` (start, count and submit audits for their programs' locations) | | ✓ | ✓ |
| `stock:audit_approve` (return, approve and post) | | | ✓ |

To confirm: Directors are tied to programs, but stock is tied to locations. Which Director may audit which location? Proposal: any Director who has offerings at that location, otherwise Admin only.

## 4. API (`routes/stock_audits.py`, `services/stock_audit.py`)
- `GET /stock-audits` (filter by location, period, status) and `POST /stock-audits` {location_id, period, blind}
- `GET /stock-audits/{id}`: lines with expected (null for counters in blind mode), counted, variance and value, plus progress and totals
- `POST /{id}/start`, `PUT /{id}/lines` (bulk {item_id, counted_qty, reason_code, note}), `POST /{id}/lines` (add an item)
- `POST /{id}/submit`, `/return`, `/approve` (posts), `/cancel` (allowed until posted)
- `GET /{id}/export`: .xlsx with a count sheet (blank, for printing) and a variance report (by category, with value)

## 5. Frontend
- **Stock Audits** page (Inventory group): one row per location and month with status, progress (counted / total) and net variance value. Overdue audits are highlighted.
- **Audit detail page:**
  - Count sheet grouped by category, with a filter and a "show uncounted only" option.
  - A number input on each line that saves as you type.
  - A progress bar.
  - A "Print count sheet" button (.xlsx).
- **Review tab:** the variance table (expected, counted, variance, value, reason) with totals for gains, losses and net, and Return / Approve buttons.
- **Dashboard:** an "Audit due / overdue" alert for each location.
- **Existing Stock Count page:** keep it for one-off spot checks but limit it to Admins. Alternatively, remove it and use audits only. (To decide.)

## 6. Monthly schedule
- The hourly job in `app/jobs.py` creates the draft audits for the month on the 1st (idempotent, thanks to the unique index).
- An audit counts as **overdue** if it isn't posted by day N of the month (setting, default 10).
- Email reminders later. Email templates aren't built yet (known issue).

## 7. Tests (`test_stock_audits.py`, on CIL_test)
- The snapshot records the right expected quantity.
- Blind mode hides expected quantities from counters.
- Submit is blocked by uncounted lines or missing reasons.
- The approver can't be the submitter.
- Posting creates the right `adjust` transactions and ends with on hand = counted + movements since the snapshot.
- A posted audit is read-only.
- There's one audit per location and month.
- A cancelled audit posts nothing.
- Permission checks per role.

## 8. Phases
| Step | Work | Days |
|---|---|---|
| A | Migration, models, service (snapshot, count, submit, approve/post), API, tests | 4 |
| B | Audit list, count sheet, review screens | 4 |
| C | Export (.xlsx count sheet and variance report), monthly job, dashboard alert | 2 |
| D | Browser walk-through, `status.md` and `roles.md`, change record | 1 |

## Decisions (2026-12-17: proposals accepted)
1. Who counts and who approves (proposal: Director counts, Admin approves)?
2. Blind counts: optional per audit (off by default).
3. What's in scope: items with stock or a par level (proposal), or every active item?
4. Variance threshold that requires a reason (proposal: ±10 % and ±$25)?
5. Should the Stock Count page stay for spot checks (Admin only) or be removed?
6. Overdue day of the month (proposal: the 10th)?
