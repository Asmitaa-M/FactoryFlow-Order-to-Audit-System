# Test report

Run on 26-11-2026 from a fresh clone: new Python 3.13 virtual environment, `npm ci`, empty PostgreSQL 16 databases,
Node 22, Chromium (Playwright 1.63), Linux.

| Suite | Command | Passed | Failed | Skipped |
|---|---|---|---|---|
| Backend unit, integration, security, concurrency | `cd backend && python -m pytest -q` | 88 | 0 | 0 |
| Concurrency tests repeated 5 times | `python -m pytest -q tests/test_concurrency.py` | 6 of 6 each time | 0 | 0 |
| Browser end-to-end | `cd frontend && npx playwright test` | 17 | 0 | 0 |
| Benchmark verification (raw SQL) | `python scripts/verify_benchmark.py` | 34 checks | 0 | 0 |
| Model / migration drift | `alembic check` | no differences | | |
| Frontend type check and production build | `npm run typecheck`, `npm run build` | passed | | |
| Production npm dependencies | `npm audit --omit=dev` | 0 vulnerabilities reported | | |

One deprecation warning is emitted by Starlette's test client (about `httpx`); it does not affect results.
Python dependencies were not scanned for vulnerabilities. Coverage percentage was not measured.

## How to run
```bash
# once: two empty databases whose names contain "test" and "e2e" (both are wiped by the tests)
export TEST_DATABASE_URL=postgresql+psycopg://USER:PASS@localhost:5432/factoryflow_test
export E2E_DATABASE_URL=postgresql+psycopg://USER:PASS@localhost:5432/factoryflow_e2e
export DATABASE_URL=$TEST_DATABASE_URL SEED_DEMO_PASSWORD=Demo@12345
export JWT_SECRET=$(python3 -c "import secrets; print(secrets.token_hex(32))")
pip install -r backend/requirements-dev.txt          # inside a virtual environment

(cd backend && python -m pytest -q)

cd frontend && npm ci && npx playwright install chromium
BACKEND_URL=http://127.0.0.1:8100 npm run build      # the API address is fixed at build time
npx playwright test                                  # starts its own API (8100) and UI (3100)
```
`verify_benchmark.py` reads `DATABASE_URL` and expects a database containing exactly the benchmark scenario
(`seed_benchmark.py --scenario` on an empty database). The browser suite also runs it after performing the scenario
through the UI.

## What is covered
- **Calculations:** unit conversions (including product-specific cartons), BOM scaling, variance and the 3 % boundary,
  GST and rounding, amount in words, financial year, ageing buckets.
- **Stock:** weighted average, issues, negative-stock refusal, back-dating, append-only triggers, reconciliation,
  duplicate submissions, all-or-nothing production.
- **Workflow:** the exact benchmark through the HTTP API and again through the browser; all 14 reports in CSV, Excel
  and PDF; invoice PDF text; partial dispatch and payment; cancellation; credit note; purchase return.
- **Concurrency (real parallel transactions):** approvals, dispatches, invoice numbering, payments, payment against
  credit note and against cancellation.
- **Security:** wrong password, expired / forged / unsigned tokens, every endpoint without authentication, every write
  endpoint as auditor and owner, salesman and production restrictions, SQL-injection strings, invalid input.

No business calculation is mocked.

## Defects found by testing and review, and fixed
1. A payment could run concurrently with a credit note or cancellation and both succeed. Reproduced by a test, fixed
   with row locks.
2. Products and materials could not be created from the Masters screen (an extra field was rejected).
3. Queuing an order offline replaced the order form with an error.
4. A temporary server error would have marked a queued offline order as permanently failed (found in review; no
   automated test).
5. Dropdown options were included in form labels' accessible names.

## Not tested
- **Docker images were not built or started** (base images could not be downloaded). `docker compose config` passed.
  The Dockerfiles' file layout, production dependencies and start commands were reproduced by hand without Docker:
  migrate, seed, verify (34/34), standalone UI, sign-in and dashboard through the proxy all worked.
- No load or performance testing, other browsers, real mobile devices (phone tests use Chromium emulation),
  accessibility audit, or independent security review.
- Windows and macOS were not tried.
