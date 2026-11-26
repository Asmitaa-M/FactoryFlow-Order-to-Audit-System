# Eight-minute demo script

Start from an empty database seeded **without** `--scenario`, so every number appears live.
Keep one browser window per role signed in (use separate profiles or private windows).

| Time | Role | Show | Say |
|---|---|---|---|
| 0:00 | — | Design-note diagram | The problem: one transaction, recorded once, visible everywhere. Stack: Next.js, FastAPI, PostgreSQL. |
| 0:45 | admin | BOMs, then Stock | Opening stock is ledger entries, not typed balances. |
| 1:15 | admin | Purchases: 60 kg flour at ₹45, then Stock | 160 kg; average (100×42 + 60×45)/160 = ₹43.125. |
| 2:00 | production | New run: 40, 10.5, 1.2, 188 pouches + 6 damaged, 9 cartons, good 188, labour 1200, gas 600 | Oil +5 % and yield −6 % flagged. Carton −10 % is also flagged by the same rule; pouches are exactly −3 %, so not. |
| 3:15 | production | Run page: movements and cost build-up | Damaged pouches leave stock but create no finished goods. ₹5,855 / 188 = ₹31.14. |
| 3:45 | salesman_a (phone width) | Order 150 for Retailer A | Price comes from the price list; salesman cannot change it. |
| 4:15 | admin | Approve, invoice, download PDF, dispatch | CGST 187.50 + SGST 187.50 = ₹7,875. Stock 88. |
| 5:15 | salesman_b, admin | Order 120 for Distributor B; try Approve | Shortage 32; IGST ₹300 previewed; nothing is invoiced or dispatched. Explain the row lock. |
| 6:00 | admin | Payments: ₹4,000 | Outstanding ₹3,875. |
| 6:30 | auditor | Reports: GST summary, stock summary, costing; export Excel and PDF; Audit trail | Read-only; the API rejects writes, not just the UI. |
| 7:15 | owner | Dashboard | Explain the two margin figures. |
| 7:40 | terminal | `verify_benchmark.py`, test commands | Independent SQL check. State the limitations honestly. |

## Questions to prepare for
1. Why is there an `items` table as well as `products` and `raw_materials`?
2. What happens if two admins approve at the same instant? Show `approve_order` and the concurrency test.
3. Why is the balance cached, and how do you know it is right?
4. Why does a purchase change the average but an issue does not?
5. Why can't an invoice be edited, and where is that enforced?
6. Where is a database transaction committed, and what rolls back on error?
