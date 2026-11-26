# FactoryFlow design note

## Architecture
Browser → Next.js (UI; forwards `/api`) → FastAPI → PostgreSQL 16. Routers (`api/`) authenticate, check the role
and commit. All rules live in `services/`, one transaction per request, so a document and its stock movements
succeed or fail together. Reports and dashboards (`reports/`, `services/dashboards.py`) only read transactions.
There is no separate repository layer: services use SQLAlchemy directly.

## Data model (full diagram: [ER_DIAGRAM.md](ER_DIAGRAM.md))
```mermaid
erDiagram
    items ||--o{ stock_movements : ledger
    items ||--o| products : subtype
    products ||--o{ bom_headers : versions
    bom_headers ||--o{ production_runs : uses
    production_runs ||--o{ production_material_issues : consumes
    purchases ||--o{ purchase_items : has
    customers ||--o{ sales_orders : places
    sales_orders ||--o{ invoices : billed_by
    invoices ||--o{ dispatches : shipped_by
    invoices ||--o{ credit_notes : reduced_by
    invoices ||--o{ payment_allocations : settled_by
    payments ||--o{ payment_allocations : split_into
```

## Stock ledger
`services/stock.post_movement` is the only writer of stock. It locks the item row, rejects a negative result,
appends a signed movement (quantity, value, balance and average after, source document, user, batch) and updates the
cached balance in the same transaction. A database check forbids negative balances and a trigger forbids editing or
deleting ledger rows. `GET /api/stock/reconciliation` proves cache = sum of ledger. Back-dating before an item's latest
movement is refused, because it would falsify running balances and average cost. No negative-stock override exists.

## BOM consumption and variance
BOMs are versioned; a run stores the version used. For batch size *B*:
`planned = BOM quantity × B / standard batch`, `expected output = B × yield %`.
`consumption variance = (used + damaged − planned) / planned × 100`,
`yield variance = (good − expected) / expected × 100`.
A line is flagged when |variance| **>** 3 % (configurable); exactly 3 % is not flagged. Used and damaged quantities
post as separate movements (`PRODUCTION_ISSUE`, `DAMAGED_STOCK`). Only good units enter finished stock.

## Valuation and costing
Perpetual weighted average. Receipt: `value += qty × rate; average = value / qty`. Issue: at the current average,
which does not change. Purchase tax is excluded from stock value (assumed recoverable).
Run cost = material + packaging (each including damaged pieces, at the average on issue) + labour + gas/power +
other. **Overheads are allocated directly to the run that incurred them.** Cost per good packet = run cost / good
packets, so yield loss and damage are absorbed by good packets (no separate abnormal-loss account).

Benchmark: flour 40×43.125 = 1,725; oil 10.5×140 = 1,470; spice 1.2×200 = 240; pouches 194×2.50 = 485;
cartons 9×15 = 135; labour 1,200; utilities 600. Total **₹5,855 / 188 = ₹31.14** per packet.

## Orders, GST, money
`DRAFT → SUBMITTED → APPROVED → INVOICED → PARTIALLY_DISPATCHED → DISPATCHED`, or `REJECTED`.
Approval locks the product rows, then compares the order with `on hand − undispatched quantity of other approved
orders`. This reservation is derived, so it cannot drift, and concurrent approvals cannot oversell.
Same state as the factory: CGST 2.5 % + SGST 2.5 %; otherwise IGST 5 %, using the customer's state as place of
supply. Each component is rounded half-up to paise per line; no invoice round-off. Numbers are gap-free per
financial year (`INV/26-27/0001`). Invoices are snapshots: never deleted, cancellable only before dispatch and
payment, otherwise corrected by a sales-return credit note.
`outstanding = total − allocated payments − credit notes`. All arithmetic is `Decimal` / `NUMERIC`; the API sends
decimals as strings.

## Security and audit
bcrypt hashes; HS256 JWT in an httpOnly SameSite=Strict cookie (or bearer header); the role is read from the
database on every request. `audit_logs` records logins and every business event with old/new values, and is
append-only by trigger. These triggers protect against application bugs, not against a database superuser.

## Important assumptions
- Five roles are implemented: the brief says four but describes five (Owner is the fifth, read-only).
- Opening finished stock is valued at ₹19.85 (standard material + packaging at opening rates); the brief gives none.
- One invoice per order, for the full quantity; dispatch may be partial.
- Purchase entry and goods receipt are one step. Production overheads are entered when the run is posted.
- Gross margin on the owner dashboard is matched on dispatched goods at average cost (benchmark: ₹7,500 − ₹4,315.65
  = ₹3,184.35). The costing report's margin (₹50 − ₹31.14 = ₹18.86) is for that run's packets only.
