# FactoryFlow – Order-to-Audit Management System

A web ERP prototype for a small food manufacturer, from sales order to audit report. Conventional deterministic
software: no AI features, services or dependencies in the application.

## Business problem
Orders, stock, production, GST invoices and collections are usually tracked separately, so quantities disagree,
material loss goes unnoticed and product cost is guessed.

## Solution
Each transaction is posted once. Its stock, cost, receivable, audit and report effects follow in the same database
transaction. Stock is an append-only ledger; reports and dashboards are computed from transactions.

## Features
- Five roles with backend-enforced permissions: Admin, Salesman, Production Supervisor, Accountant/Auditor, Owner
- Mobile-friendly order capture, price lists, product-specific units (e.g. 1 carton = 20 packets)
- Approval with stock reservation, GST invoices (PDF), partial dispatch, cancellation, sales-return credit notes
- Purchases and purchase returns, perpetual weighted-average valuation, stock ledger and reconciliation
- Versioned BOMs, production runs, planned-versus-actual variance, wastage, run costing
- Payments with allocation, outstanding and ageing
- 14 date-filterable reports, each exportable to CSV, Excel and PDF
- Append-only audit trail; offline order queue

## Technology
Next.js 16, TypeScript, Tailwind CSS 4, Recharts · FastAPI, SQLAlchemy 2, Pydantic 2, Alembic · PostgreSQL 16 ·
bcrypt, JWT · ReportLab, pandas, openpyxl · pytest, Playwright · Docker Compose

## Architecture and database
See [design note](docs/DESIGN_NOTE.md), [ER diagram](docs/ER_DIAGRAM.md) (34 tables) and
[API reference](docs/API_DOCUMENTATION.md).

```
backend/app/{api,services,models,schemas,reports,core,utils}   backend/{alembic,tests}
frontend/{app,components,hooks,lib,services,types,tests}
scripts/   docs/   docker-compose.yml
```
Migrations are in `backend/alembic`, seed code in `backend/app/benchmark.py`; there is no separate `database/` folder.

## Run with Docker
> **Not yet verified.** `docker compose config` passes, but the images have not been built or started: the
> development environment could not download base images. Run these steps once yourself before relying on them.

```bash
./scripts/init_env.sh          # creates .env with random secrets (Windows: use Git Bash, or copy .env.example)
docker compose up --build
docker compose exec backend python /app/scripts/seed_benchmark.py              # master data + opening stock
# or, to also post the benchmark transactions:
docker compose exec backend python /app/scripts/seed_benchmark.py --scenario
docker compose exec backend sh -c 'python /app/scripts/verify_benchmark.py'    # only after --scenario
```
Open http://localhost:3000.

## Run without Docker (verified)
Needs Python 3.13, Node 22, PostgreSQL 16 and, for the rupee sign in PDFs, the DejaVu fonts
(without them PDFs print "Rs.").

```bash
createuser -P factoryflow && createdb -O factoryflow factoryflow
python3 -m venv venv && . venv/bin/activate && pip install -r backend/requirements-dev.txt
export DATABASE_URL=postgresql+psycopg://factoryflow:PASSWORD@localhost:5432/factoryflow
export JWT_SECRET=$(python3 -c "import secrets; print(secrets.token_hex(32))")
export SEED_DEMO_PASSWORD=Demo@12345

(cd backend && alembic upgrade head)
python scripts/seed_benchmark.py            # add --scenario for the full benchmark data
(cd backend && uvicorn app.main:app --port 8000)

# second terminal
cd frontend && npm ci && npm run dev        # http://localhost:3000
```

## Environment variables
| Variable | Meaning | Default |
|---|---|---|
| `DATABASE_URL` | SQLAlchemy URL (compose builds it) | required |
| `JWT_SECRET` | at least 32 characters | required |
| `JWT_EXPIRE_MINUTES` | session length | 480 |
| `COOKIE_SECURE` | set `true` behind HTTPS | false |
| `SEED_DEMO_PASSWORD` | password for seeded users | required to seed |
| `VARIANCE_TOLERANCE_PCT` / `GST_RATE_PCT` | business settings | 3 / 5 |
| `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`, `FRONTEND_PORT` | compose only | see `.env.example` |
| `FACTORY_NAME`, `FACTORY_ADDRESS`, `FACTORY_GSTIN`, `FACTORY_STATE`, `FACTORY_STATE_CODE` | invoice header (not passed through by compose) | demo values |
| `BACKEND_URL` | frontend **build-time** API address | http://127.0.0.1:8000 |

## Migrations and seed data
`cd backend && alembic upgrade head` (compose does this at start). `0001` creates the schema, `0002` adds the
immutability triggers. The seed is safe to re-run and does not duplicate records. Seeded transactions are dated
"today" (Asia/Kolkata); opening stock is dated the last day of the previous month.
To repeat the benchmark from scratch, recreate the database (Docker: `docker compose down -v`, which deletes all data).

## Tests
Commands and latest results: [docs/TEST_REPORT.md](docs/TEST_REPORT.md).

## Demo logins (password = `SEED_DEMO_PASSWORD`, by default `Demo@12345`)
| User | Role |
|---|---|
| `admin` | Admin |
| `salesman_a` / `salesman_b` | Salesman (Retailer A / Distributor B) |
| `production` | Production Supervisor |
| `auditor` | Accountant / Auditor |
| `owner` | Owner |

For demonstration only. Change them for any shared or public deployment.

## Benchmark results
| Check | Result |
|---|---|
| Flour after purchase / average rate | 160 kg / ₹43.125 |
| Closing flour, oil, spice | 120 kg, 19.5 L, 3.8 kg |
| Closing pouches, cartons | 306, 21 |
| Finished goods after production / after dispatch | 238 / 88 packets |
| Yield, oil, flour, spice variance | −6 % (flagged), +5 % (flagged), 0 %, 0 % |
| Pouch, carton variance (not listed in the brief) | −3 % (not flagged), −10 % (flagged) |
| Retailer A invoice | ₹7,500 + CGST ₹187.50 + SGST ₹187.50 = ₹7,875 |
| Distributor B | approval refused, shortage 32; IGST would be ₹300 (total ₹6,300) |
| Outstanding after ₹4,000 | ₹3,875 |
| Production cost / per good packet | ₹5,855 / ₹31.14 |

## Costing and stock valuation
Perpetual weighted average; materials are costed at the average when issued. Run cost = material + packaging
(including damaged) + labour + gas/power + other overheads, all charged directly to the run, then divided by good
packets. Details and arithmetic are in the [design note](docs/DESIGN_NOTE.md).

## GST assumptions
5 % on all sales; intra-state (Tamil Nadu) splits into CGST and SGST, otherwise IGST; place of supply is the
customer's state; half-up rounding to paise per line; no round-off, cess, discounts, freight or reverse charge.
All GSTINs are **dummy values**. There is no e-invoice, e-way bill, GST return filing or portal integration, and the
PDF has not been reviewed by a tax professional.

## Scope status
The brief does not label features must-have or should-have, so this grouping is the author's; align it with the
official problem statement before submitting.

**Core (implemented and tested):** roles and permissions; masters; purchases; BOM production; stock ledger; variance;
orders and approval; GST invoice PDF; dispatch; payments, outstanding and ageing; costing; reports and exports;
dashboards; audit trail; seed and verification scripts.

**Additional (implemented and tested):** partial dispatch, invoice cancellation, credit notes with sales return,
purchase returns, stock adjustments, BOM versioning (API tested; the "new version" screen has no browser test).

**Stretch (partly implemented):** offline order capture. If the connection drops while the order screen is open, the
order is saved in the browser, shown as pending, synchronised later exactly once, and marked failed if the server
rejects it (for example a changed price). There is **no service worker**: the app cannot be opened or reloaded offline.

**Not browser-tested:** master-data forms, BOM editing, stock adjustment form, purchase return, credit note, invoice
cancellation and order editing screens. Their APIs are covered by backend tests (master-data create/update mostly is
not).

## Known limitations
- Docker images not built or run (see above).
- No login rate limiting, password change, user administration screen or server-side token revocation.
- Lists show the latest 500 records without pagination; stock-summary and ledger reports load all matching rows.
- No advances, over-payments or refunds; a credit note cannot exceed the invoice's outstanding amount.
- One invoice per order. Orders cannot be partially approved or split.
- No back-dating of stock transactions before an item's latest movement; posted production runs cannot be reversed
  (correct stock with an adjustment, which does not restate the run's cost).
- Material can only be issued through a production run. No work-in-progress stock.
- Outstanding "as of" an earlier date ignores invoices that were cancelled later.
- Purchase returns reduce stock at average cost, while the register credits the supplier at the purchase rate; the
  difference is not posted to a price-variance account.
- Not a general ledger: there is no double-entry accounting.
- No load testing, accessibility audit or independent security review.

## Screenshots
Captured by the end-to-end test run.

| | |
|---|---|
| ![Owner dashboard](docs/screenshots/owner-dashboard.png) | ![Production run](docs/screenshots/production-run.png) |
| ![Shortage alert](docs/screenshots/order-shortage.png) | ![Mobile order](docs/screenshots/salesman-mobile-order.png) |

Also: [admin dashboard](docs/screenshots/admin-dashboard.png), [production dashboard](docs/screenshots/production-dashboard.png),
[invoice](docs/screenshots/invoice.png), [costing report](docs/screenshots/report-costing.png),
[sample invoice PDF](docs/sample-invoice.pdf).

## Demo video
_To be added: link_ · Script: [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md)

## Live deployment
_Not deployed. To be added: link_
