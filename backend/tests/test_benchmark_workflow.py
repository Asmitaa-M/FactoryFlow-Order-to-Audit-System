"""The exact benchmark scenario, driven entirely through the HTTP API."""
import csv
import io
from decimal import Decimal as D

from openpyxl import load_workbook
from pypdf import PdfReader

from app.reports.definitions import REPORTS
from conftest import order_body, run_body, stock_of, today


def steps_1_to_4(api, ids):
    api("admin").post("/purchases", {
        "supplier_id": ids["SUP-AGRO"], "supplier_invoice_no": "KAM-1001", "purchase_date": today(),
        "lines": [{"item_id": ids["RM-FLOUR"], "quantity": "60", "uom": "KG", "rate": "45"}]})
    return api("production").post("/production-runs", run_body(ids))


def sell_to_a(api, ids):
    order = api("salesman_a").post("/orders", order_body(ids, "CUST-A", "150"))
    assert order["status"] == "SUBMITTED" and D(order["subtotal"]) == D("7500")
    admin = api("admin")
    assert admin.post(f"/orders/{order['id']}/approve")["status"] == "APPROVED"
    invoice = admin.post(f"/orders/{order['id']}/invoice")
    admin.post(f"/invoices/{invoice['id']}/dispatches", {"dispatch_date": today()})
    return order, admin.get(f"/invoices/{invoice['id']}")


def test_full_benchmark(api, ids):
    admin, auditor = api("admin"), api("auditor")

    # Steps 1-4
    run = steps_1_to_4(api, ids)
    ledger = auditor.get("/stock/movements", item_id=ids["RM-FLOUR"])
    receipt = next(m for m in ledger if m["movement_type"] == "PURCHASE_RECEIPT")
    assert D(receipt["balance_after"]) == D("160") and D(receipt["avg_cost_after"]) == D("43.125")
    assert D(run["yield_variance_pct"]) == D("-6")

    # Step 5
    order_a, invoice = sell_to_a(api, ids)
    assert (D(invoice["taxable_amount"]), D(invoice["cgst_amount"]), D(invoice["sgst_amount"]),
            D(invoice["igst_amount"]), D(invoice["total_amount"])) == (
        D("7500"), D("187.50"), D("187.50"), D("0"), D("7875"))
    assert invoice["order_status"] == "DISPATCHED"
    assert stock_of(admin) == {"RM-FLOUR": D("120"), "RM-OIL": D("19.5"), "RM-SPICE": D("3.8"),
                               "PK-POUCH200": D("306"), "PK-CARTON": D("21"), "FG-MUR200": D("88")}

    # Step 6
    order_b = api("salesman_b").post("/orders", order_body(ids, "CUST-B", "120"))
    detail = admin.get(f"/orders/{order_b['id']}")
    shortage = detail["availability"][0]
    assert (D(shortage["available"]), D(shortage["required"]), D(shortage["shortage"])) == (D("88"), D("120"), D("32"))
    refused = admin.post(f"/orders/{order_b['id']}/approve", status=409)
    assert "shortage 32" in refused["detail"]
    admin.post(f"/orders/{order_b['id']}/invoice", status=409)
    assert admin.get(f"/orders/{order_b['id']}")["status"] == "SUBMITTED"
    assert D(detail["tax_preview"]["igst_amount"]) == D("300") and D(detail["tax_preview"]["cgst_amount"]) == 0

    # Step 7
    admin.post("/payments", {"customer_id": ids["CUST-A"], "amount": "4000", "payment_date": today(), "mode": "UPI",
                             "reference_number": "UPI-1"})
    assert D(admin.get(f"/invoices/{invoice['id']}")["outstanding"]) == D("3875")

    # Step 8
    costing = auditor.get("/reports/costing")["rows"][0]
    expected = {"material": "3435", "packaging": "620", "labour": "1200", "utilities": "600", "other": "0",
                "total": "5855", "good": "188", "cost_per_unit": "31.14", "price": "50", "margin": "18.86",
                "margin_pct": "37.72"}
    assert {k: D(costing[k]) for k in expected} == {k: D(v) for k, v in expected.items()}

    # Step 9: reports agree with the transactions
    report = {key: auditor.get(f"/reports/{key}") for key in REPORTS}
    assert D(report["sales-register"]["totals"]["total"]) == D("7875")
    assert D(report["customer-sales"]["totals"]["taxable"]) == D("7500")
    assert D(report["product-sales"]["totals"]["net"]) == D("150")
    assert D(report["gst-summary"]["totals"]["cgst"]) == D("187.50")
    assert D(report["gst-summary"]["totals"]["sgst"]) == D("187.50")
    assert D(report["gst-summary"]["totals"]["igst"]) == D("0")
    assert D(report["purchase-register"]["totals"]["total"]) == D("2700")
    assert D(report["collections"]["totals"]["amount"]) == D("4000")
    assert D(report["outstanding"]["totals"]["outstanding"]) == D("3875")
    assert D(report["ageing"]["totals"]["b0_30"]) == D("3875")
    summary = {r["item"]: r for r in report["stock-summary"]["rows"]}
    assert {k: D(summary["Flour"][k]) for k in ("opening", "purchased", "issued", "closing")} == {
        "opening": D("100"), "purchased": D("60"), "issued": D("40"), "closing": D("120")}
    assert {k: D(summary["Murukku 200 g"][k]) for k in ("opening", "produced", "dispatched", "closing")} == {
        "opening": D("50"), "produced": D("188"), "dispatched": D("150"), "closing": D("88")}
    for row in summary.values():
        closing = (D(row["opening"]) + D(row["purchased"]) + D(row["produced"]) - D(row["issued"])
                   - D(row["damaged"]) - D(row["dispatched"]) + D(row["sales_return"])
                   - D(row["purchase_return"]) + D(row["adjusted"]))
        assert closing == D(row["closing"])
    assert all(r["source"] for r in report["stock-ledger"]["rows"])
    assert {r["item"] for r in report["consumption"]["rows"] if r["flag"] == "FLAGGED"} == {"Cooking oil", "Carton"}
    assert report["production"]["rows"][0]["flag"] == "FLAGGED"

    owner = api("owner").get("/dashboard")
    assert D(owner["month_sales"]) == D("7500") and D(owner["outstanding"]) == D("3875")
    # Cost of goods: weighted average of 50 opening packets at 19.85 and 188 produced for 5855
    assert D(owner["gross_margin"]["cost_of_goods"]) == D("4315.65")
    assert D(owner["gross_margin"]["gross_margin"]) == D("3184.35")


def test_distributor_b_is_invoiced_with_igst_once_stock_exists(api, ids):
    steps_1_to_4(api, ids)
    sell_to_a(api, ids)
    order = api("salesman_b").post("/orders", order_body(ids, "CUST-B", "120"))
    admin = api("admin")
    admin.post("/stock/adjustments", {"item_id": ids["FG-MUR200"], "kind": "ADJUSTMENT", "quantity": "32",
                                      "unit_cost": "31.14", "reason": "test replenishment"})
    admin.post(f"/orders/{order['id']}/approve")
    invoice = admin.post(f"/orders/{order['id']}/invoice")
    assert (D(invoice["cgst_amount"]), D(invoice["sgst_amount"]), D(invoice["igst_amount"]),
            D(invoice["total_amount"])) == (0, 0, D("300"), D("6300"))
    assert invoice["invoice_number"].endswith("/0002")


def test_invoice_pdf_contains_the_required_fields(api, ids):
    steps_1_to_4(api, ids)
    _, invoice = sell_to_a(api, ids)
    response = api("admin").client.get(f"/api/invoices/{invoice['id']}/pdf")
    assert response.status_code == 200 and response.headers["content-type"] == "application/pdf"
    content = "\n".join(page.extract_text() for page in PdfReader(io.BytesIO(response.content)).pages)
    flat = " ".join(content.split())
    for expected in ("TAX INVOICE", "FactoryFlow Foods", "33DUMMY0000F1Z5", "DUMMY", invoice["invoice_number"],
                     invoice["financial_year"], "Retailer A", "33DUMMYRETA01Z1", "Place of supply: Tamil Nadu",
                     "2106", "Murukku 200 g", "150 PKT", "7,500.00", "187.50", "CGST", "SGST", "IGST", "7,875.00",
                     "Seven Thousand Eight Hundred Seventy Five", "within 30 days"):
        assert expected in flat, expected


def test_every_report_exports_in_three_formats(api, ids):
    steps_1_to_4(api, ids)
    sell_to_a(api, ids)
    auditor = api("auditor")
    for key in REPORTS:
        screen = auditor.get(f"/reports/{key}")
        files = {}
        for fmt in ("csv", "xlsx", "pdf"):
            response = auditor.client.get(f"/api/reports/{key}", params={"format": fmt})
            assert response.status_code == 200, f"{key}.{fmt}: {response.text}"
            files[fmt] = response.content
        rows = list(csv.reader(io.StringIO(files["csv"].decode("utf-8-sig"))))
        expected_rows = len(screen["rows"]) + 1 + (1 if screen["totals"] and screen["rows"] else 0)
        assert len(rows) == expected_rows, key
        assert load_workbook(io.BytesIO(files["xlsx"])).active.max_row == expected_rows + 2, key
        assert files["pdf"].startswith(b"%PDF")
    sheet = load_workbook(io.BytesIO(auditor.client.get(
        "/api/reports/sales-register", params={"format": "xlsx"}).content)).active
    assert sheet.cell(row=sheet.max_row, column=sheet.max_column).value == 7875  # numeric, not text


def test_date_filter_excludes_other_periods(api, ids):
    steps_1_to_4(api, ids)
    sell_to_a(api, ids)
    old = api("auditor").get("/reports/sales-register", date_from="2020-01-01", date_to="2020-01-31")
    assert old["rows"] == []
    api("auditor").get("/reports/sales-register", status=422, date_from="2026-02-01", date_to="2026-01-01")


def test_csv_neutralises_spreadsheet_formulas(api, ids):
    admin = api("admin")
    admin.post("/purchases", {"supplier_id": ids["SUP-AGRO"], "supplier_invoice_no": "=HYPERLINK(1)",
                              "purchase_date": today(),
                              "lines": [{"item_id": ids["RM-FLOUR"], "quantity": "1", "rate": "45"}]})
    text = admin.client.get("/api/reports/purchase-register", params={"format": "csv"}).text
    assert "'=HYPERLINK(1)" in text


def test_partial_dispatch_and_duplicate_protection(api, ids):
    steps_1_to_4(api, ids)
    admin = api("admin")
    order = api("salesman_a").post("/orders", order_body(ids, "CUST-A", "100"))
    admin.post(f"/orders/{order['id']}/approve")
    invoice = admin.post(f"/orders/{order['id']}/invoice")
    admin.post(f"/orders/{order['id']}/invoice", status=409)  # no second invoice
    line = invoice["items"][0]["id"]
    part = {"dispatch_date": today(), "lines": [{"invoice_item_id": line, "quantity": "60"}],
            "client_request_id": "dispatch-req-1"}
    first = admin.post(f"/invoices/{invoice['id']}/dispatches", part)
    assert admin.post(f"/invoices/{invoice['id']}/dispatches", part)["id"] == first["id"]
    assert stock_of(admin)["FG-MUR200"] == D("178")
    assert admin.get(f"/orders/{order['id']}")["status"] == "PARTIALLY_DISPATCHED"
    too_much = {"dispatch_date": today(), "lines": [{"invoice_item_id": line, "quantity": "41"}]}
    admin.post(f"/invoices/{invoice['id']}/dispatches", too_much, status=422)
    admin.post(f"/invoices/{invoice['id']}/dispatches", {"dispatch_date": today()})
    admin.post(f"/invoices/{invoice['id']}/dispatches", {"dispatch_date": today()}, status=409)
    assert stock_of(admin)["FG-MUR200"] == D("138")
    assert admin.get(f"/orders/{order['id']}")["status"] == "DISPATCHED"
    assert len(admin.get("/dispatches")) == 2


def test_partial_payments_and_over_payment(api, ids):
    steps_1_to_4(api, ids)
    _, invoice = sell_to_a(api, ids)
    admin = api("admin")

    def pay(amount, reference, status=201, **extra):
        return admin.post("/payments", {"customer_id": ids["CUST-A"], "amount": amount, "payment_date": today(),
                                        "mode": "UPI", "reference_number": reference, **extra}, status=status)

    pay("4000", "R1")
    pay("4000", "R1", status=409)  # same reference twice
    pay("3875.01", "R2", status=422)  # more than outstanding
    pay("3000", "R3")
    assert D(admin.get(f"/invoices/{invoice['id']}")["outstanding"]) == D("875")
    pay("875", "R4", allocations=[{"invoice_id": invoice["id"], "amount": "875"}])
    assert D(admin.get(f"/invoices/{invoice['id']}")["outstanding"]) == 0
    assert admin.get(f"/customers/{ids['CUST-A']}/open-invoices") == []


def test_cancellation_then_reinvoice(api, ids):
    admin = api("admin")
    order = api("salesman_a").post("/orders", order_body(ids, "CUST-A", "10"))
    admin.post(f"/orders/{order['id']}/approve")
    first = admin.post(f"/orders/{order['id']}/invoice")
    cancelled = admin.post(f"/invoices/{first['id']}/cancel", {"reason": "wrong date"})
    assert cancelled["status"] == "CANCELLED" and D(cancelled["outstanding"]) == 0
    admin.post(f"/invoices/{first['id']}/dispatches", {"dispatch_date": today()}, status=409)
    second = admin.post(f"/orders/{order['id']}/invoice")
    assert second["invoice_number"] != first["invoice_number"]
    register = admin.get("/reports/sales-register")
    assert len(register["rows"]) == 2 and D(register["totals"]["total"]) == D("525")


def test_credit_note_with_sales_return(api, ids):
    steps_1_to_4(api, ids)
    _, invoice = sell_to_a(api, ids)
    admin = api("admin")
    admin.post(f"/invoices/{invoice['id']}/cancel", {"reason": "x"}, status=409)  # already dispatched
    line = invoice["items"][0]["id"]
    note = admin.post(f"/invoices/{invoice['id']}/credit-notes",
                      {"invoice_item_id": line, "quantity": "10", "restock": True, "reason": "returned"})
    assert D(note["total_amount"]) == D("525")
    assert stock_of(admin)["FG-MUR200"] == D("98")
    assert D(admin.get(f"/invoices/{invoice['id']}")["outstanding"]) == D("7350")
    assert D(admin.get("/reports/gst-summary")["totals"]["taxable"]) == D("7000")
    admin.post(f"/invoices/{invoice['id']}/credit-notes",
               {"invoice_item_id": line, "quantity": "141", "restock": False, "reason": "too many"}, status=422)
    assert admin.get("/stock/reconciliation")["reconciled"]


def test_rejection_releases_reserved_stock(api, ids):
    admin, salesman = api("admin"), api("salesman_a")
    first = salesman.post("/orders", order_body(ids, "CUST-A", "40"))
    second = salesman.post("/orders", order_body(ids, "CUST-A", "40"))
    admin.post(f"/orders/{first['id']}/approve")
    admin.post(f"/orders/{second['id']}/approve", status=409)  # only 10 of 50 remain unreserved
    admin.post(f"/orders/{first['id']}/reject", {"reason": "customer cancelled"})
    admin.post(f"/orders/{second['id']}/approve")


def test_admin_edit_before_approval_and_stale_version(api, ids):
    admin = api("admin")
    order = api("salesman_a").post("/orders", order_body(ids, "CUST-A", "40"))
    body = {"version": order["version"], "lines": [{"product_id": ids["FG-MUR200"], "quantity": "30", "rate": "48"}]}
    response = admin.client.put(f"/api/orders/{order['id']}", json=body)
    assert response.status_code == 200 and D(response.json()["subtotal"]) == D("1440")
    assert admin.client.put(f"/api/orders/{order['id']}", json=body).status_code == 409
    actions = [h["action"] for h in admin.get(f"/orders/{order['id']}")["history"]]
    assert actions == ["ORDER_CREATED", "ORDER_MODIFIED"]


def test_draft_submit_cartons_and_offline_resync(api, ids):
    salesman = api("salesman_a")
    draft = salesman.post("/orders", {"customer_id": ids["CUST-A"], "submit": False,
                                      "lines": [{"product_id": ids["FG-MUR200"], "quantity": "2", "uom": "CTN"}]})
    assert draft["status"] == "DRAFT" and D(draft["items"][0]["quantity"]) == D("40")
    assert salesman.post(f"/orders/{draft['id']}/submit")["status"] == "SUBMITTED"
    queued = order_body(ids, "CUST-A", "5", client_request_id="offline-abc-123")
    assert salesman.post("/orders", queued)["id"] == salesman.post("/orders", queued)["id"]
    assert len(salesman.get("/orders")) == 2
    stale = {"customer_id": ids["CUST-A"], "lines": [{"product_id": ids["FG-MUR200"], "quantity": "1",
                                                      "rate": "45"}]}
    assert "price" in salesman.post("/orders", stale, status=409)["detail"]
