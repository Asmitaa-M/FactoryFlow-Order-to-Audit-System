#!/usr/bin/env python3
"""Independently check the benchmark results with raw SQL.

Deliberately imports nothing from the application: expected values are written here from the
problem statement (and hand arithmetic), and actual values are read straight from PostgreSQL.
Exit status is 0 only if every check passes.
"""
import os
import sys
from decimal import ROUND_HALF_UP, Decimal as D

import psycopg

url = os.environ.get("DATABASE_URL")
if not url:
    sys.exit("Set DATABASE_URL")
connection = psycopg.connect(url.replace("postgresql+psycopg://", "postgresql://"))
failures = 0
total = 0


def one(sql: str, *args):
    row = connection.execute(sql, args).fetchone()
    return None if row is None else (row[0] if len(row) == 1 else row)


def check(label: str, actual, expected) -> None:
    global failures, total
    total += 1
    passed = actual == expected
    failures += not passed
    shown = ", ".join(map(str, actual)) if isinstance(actual, tuple) else actual
    wanted = "" if passed else f"   (expected {expected})"
    print(f"  [{'PASS' if passed else 'FAIL'}] {label}: {shown}{wanted}")


def section(title: str) -> None:
    print(f"\n{title}")


section("Closing stock (summed from the stock ledger)")
for code, expected in (("RM-FLOUR", "120"), ("RM-OIL", "19.5"), ("RM-SPICE", "3.8"), ("PK-POUCH200", "306"),
                       ("PK-CARTON", "21"), ("FG-MUR200", "88")):
    check(code, one("SELECT sum(m.quantity) FROM stock_movements m JOIN items i ON i.id=m.item_id WHERE i.code=%s",
                    code), D(expected))
check("Cached balances that disagree with the ledger", one(
    "SELECT count(*) FROM items i LEFT JOIN (SELECT item_id, sum(quantity) q, sum(value) v FROM stock_movements "
    "GROUP BY item_id) m ON m.item_id=i.id WHERE i.qty_on_hand <> coalesce(m.q,0) OR i.stock_value <> coalesce(m.v,0)"),
    0)

section("Step 1: purchase and weighted average")
flour = one("SELECT m.balance_after, m.avg_cost_after FROM stock_movements m JOIN items i ON i.id=m.item_id "
            "WHERE i.code='RM-FLOUR' AND m.movement_type='PURCHASE_RECEIPT'")
check("Flour quantity after purchase (kg)", flour and flour[0], D("160"))
check("Weighted-average flour rate", flour and flour[1], (D(100) * 42 + D(60) * 45) / 160)

section("Steps 2-3: production movements")
for code, kind, expected in (("RM-FLOUR", "PRODUCTION_ISSUE", "-40"), ("RM-OIL", "PRODUCTION_ISSUE", "-10.5"),
                             ("RM-SPICE", "PRODUCTION_ISSUE", "-1.2"), ("PK-POUCH200", "PRODUCTION_ISSUE", "-188"),
                             ("PK-POUCH200", "DAMAGED_STOCK", "-6"), ("PK-CARTON", "PRODUCTION_ISSUE", "-9"),
                             ("FG-MUR200", "PRODUCTION_OUTPUT", "188")):
    check(f"{code} {kind}", one("SELECT sum(m.quantity) FROM stock_movements m JOIN items i ON i.id=m.item_id "
                                "WHERE i.code=%s AND m.movement_type=%s", code, kind), D(expected))

section("Step 4: variance (tolerance 3%)")
check("Yield variance %, flagged", one("SELECT yield_variance_pct, flagged FROM production_outputs"),
      (D("-6.00"), True))
for code, variance, flagged in (("RM-OIL", "5.00", True), ("RM-FLOUR", "0.00", False), ("RM-SPICE", "0.00", False),
                                ("PK-POUCH200", "-3.00", False), ("PK-CARTON", "-10.00", True)):
    check(f"{code} variance %, flagged", one(
        "SELECT p.variance_pct, p.flagged FROM production_material_issues p JOIN items i ON i.id=p.item_id "
        "WHERE i.code=%s", code), (D(variance), flagged))

section("Step 5: Retailer A invoice and dispatch")
invoice = ("SELECT v.taxable_amount, v.cgst_amount, v.sgst_amount, v.igst_amount, v.total_amount "
           "FROM invoices v JOIN customers c ON c.id=v.customer_id WHERE c.code='CUST-A' AND v.status='POSTED'")
check("Taxable, CGST, SGST, IGST, total", one(invoice), (D("7500"), D("187.50"), D("187.50"), D("0"), D("7875")))
check("Dispatched packets", one("SELECT sum(quantity) FROM dispatch_items"), D("150"))
check("Order status", one("SELECT o.status FROM sales_orders o JOIN customers c ON c.id=o.customer_id "
                          "WHERE c.code='CUST-A'"), "DISPATCHED")

section("Step 6: Distributor B shortage")
order_b = one("SELECT o.status, i.quantity FROM sales_orders o JOIN sales_order_items i ON i.order_id=o.id "
              "JOIN customers c ON c.id=o.customer_id WHERE c.code='CUST-B'")
check("Order status, quantity", order_b, ("SUBMITTED", D("120")))
available = one("SELECT qty_on_hand FROM items WHERE code='FG-MUR200'")
check("Shortage (packets)", order_b[1] - available if order_b else None, D("32"))
check("Invoices for Distributor B", one("SELECT count(*) FROM invoices v JOIN customers c ON c.id=v.customer_id "
                                       "WHERE c.code='CUST-B'"), 0)

section("Step 7: payment")
check("Allocated to Retailer A invoice", one("SELECT sum(amount) FROM payment_allocations"), D("4000"))
check("Outstanding", one(
    "SELECT v.total_amount - coalesce((SELECT sum(amount) FROM payment_allocations a WHERE a.invoice_id=v.id),0) "
    "- coalesce((SELECT sum(total_amount) FROM credit_notes n WHERE n.invoice_id=v.id),0) "
    "FROM invoices v WHERE v.status='POSTED'"), D("3875"))

section("Step 8: costing (by hand: 1725 + 1470 + 240 = 3435; 485 + 135 = 620)")
material = D(40) * D("43.125") + D("10.5") * 140 + D("1.2") * 200
packaging = (188 + 6) * D("2.50") + 9 * D(15)
expected_total = material + packaging + 1200 + 600
run = one("SELECT material_cost, packaging_cost, labour_cost, utility_cost, total_cost, cost_per_unit "
          "FROM production_runs")
check("Material, packaging, labour, utilities, total", run and run[:5],
      (material, packaging, D("1200"), D("600"), expected_total))
check("Cost per good packet", run and run[5], (expected_total / 188).quantize(D("0.000001"), ROUND_HALF_UP))

section("Traceability")
check("Stock movements without a source document", one(
    "SELECT count(*) FROM stock_movements WHERE source_number IS NULL OR source_id IS NULL"), 0)
check("Audit events recorded for the scenario", one(
    "SELECT count(DISTINCT action) FROM audit_logs WHERE action IN ('PURCHASE_ENTRY','PRODUCTION_POSTED',"
    "'ORDER_CREATED','ORDER_APPROVED','INVOICE_CREATED','DISPATCH','PAYMENT_ENTRY')"), 7)

print(f"\n{total - failures} of {total} checks passed.")
sys.exit(1 if failures else 0)
