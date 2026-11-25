"""Stock engine, weighted average, purchases and production against the real database."""
from datetime import timedelta
from decimal import Decimal as D

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.benchmark import user
from app.core.errors import BusinessError, InsufficientStock
from app.models import AuditLog, Item, ProductionRun, StockMovement
from app.services import production, purchasing, stock
from app.utils.dates import today_ist
from conftest import run_body, stock_of, today


def buy_flour(db, ids, quantity="60", price="45", bill="B-1", **extra):
    purchase = purchasing.post_purchase(
        db, user_id=user(db, "admin").id, supplier_id=ids["SUP-AGRO"], supplier_invoice_no=bill,
        purchase_date=today_ist(), lines=[{"item_id": ids["RM-FLOUR"], "quantity": D(quantity), "rate": D(price)}],
        **extra)
    db.commit()
    return purchase


def test_weighted_average_after_purchase(db, ids):
    buy_flour(db, ids)
    flour = db.get(Item, ids["RM-FLOUR"], populate_existing=True)
    assert (flour.qty_on_hand, flour.avg_cost, flour.stock_value) == (D("160"), D("43.125"), D("6900"))


def test_purchase_in_grams_is_converted_and_valued_per_kg(db, ids):
    purchasing.post_purchase(
        db, user_id=user(db, "admin").id, supplier_id=ids["SUP-AGRO"], supplier_invoice_no="G-1",
        purchase_date=today_ist(),
        lines=[{"item_id": ids["RM-FLOUR"], "quantity": D("60000"), "uom": "G", "rate": D("0.05")}])
    db.commit()
    flour = db.get(Item, ids["RM-FLOUR"], populate_existing=True)
    assert flour.qty_on_hand == D("160")
    assert flour.stock_value == D("7200")  # 4200 + 60000 g x 0.05


def test_issue_leaves_average_unchanged_and_ledger_reconciles(db, ids):
    buy_flour(db, ids)
    stock.post_adjustment(db, user_id=user(db, "admin").id, item_id=ids["RM-FLOUR"], kind="DAMAGED",
                          quantity=D("10"), reason="wet bag", on=today_ist())
    db.commit()
    flour = db.get(Item, ids["RM-FLOUR"], populate_existing=True)
    assert (flour.qty_on_hand, flour.avg_cost, flour.stock_value) == (D("150"), D("43.125"), D("6468.75"))
    assert stock.reconcile(db) == []


def test_negative_stock_is_refused(db, ids):
    with pytest.raises(InsufficientStock):
        stock.post_adjustment(db, user_id=user(db, "admin").id, item_id=ids["RM-FLOUR"], kind="ADJUSTMENT",
                              quantity=D("-100.0001"), reason="x", on=today_ist())
    db.rollback()
    assert db.get(Item, ids["RM-FLOUR"], populate_existing=True).qty_on_hand == D("100")


def test_database_itself_rejects_negative_balance(db, ids):
    with pytest.raises(IntegrityError):
        db.execute(text("UPDATE items SET qty_on_hand = -1 WHERE id = :id"), {"id": ids["RM-FLOUR"]})


def test_ledger_and_audit_log_are_append_only(db):
    for statement in ("UPDATE stock_movements SET quantity = 1", "DELETE FROM stock_movements",
                      "DELETE FROM audit_logs", "UPDATE audit_logs SET action = 'X'"):
        with pytest.raises(DBAPIError, match="immutable"):
            db.execute(text(statement))
        db.rollback()


def test_backdating_before_a_later_movement_is_refused(db, ids):
    buy_flour(db, ids)
    with pytest.raises(BusinessError, match="Back-dating"):
        purchasing.post_purchase(
            db, user_id=user(db, "admin").id, supplier_id=ids["SUP-AGRO"], supplier_invoice_no="OLD",
            purchase_date=today_ist() - timedelta(days=1),
            lines=[{"item_id": ids["RM-FLOUR"], "quantity": D("1"), "rate": D("45")}])


def test_duplicate_purchase_is_not_posted_twice(db, ids):
    first = buy_flour(db, ids, client_request_id="same-request-1")
    again = buy_flour(db, ids, client_request_id="same-request-1")
    assert again.id == first.id
    with pytest.raises(BusinessError, match="already recorded"):
        buy_flour(db, ids)  # same supplier invoice number, different request
    db.rollback()
    assert db.get(Item, ids["RM-FLOUR"], populate_existing=True).qty_on_hand == D("160")


def test_production_updates_every_stock_figure(api, ids):
    admin, supervisor = api("admin"), api("production")
    admin.post("/purchases", {"supplier_id": ids["SUP-AGRO"], "supplier_invoice_no": "B-1", "purchase_date": today(),
                              "lines": [{"item_id": ids["RM-FLOUR"], "quantity": "60", "rate": "45"}]})
    run = supervisor.post("/production-runs", run_body(ids))
    stock_now = stock_of(supervisor)
    assert stock_now == {"RM-FLOUR": D("120"), "RM-OIL": D("19.5"), "RM-SPICE": D("3.8"), "PK-POUCH200": D("306"),
                         "PK-CARTON": D("21"), "FG-MUR200": D("238")}
    assert D(run["good_output"]) == D("188") and D(run["expected_output"]) == D("200")
    assert D(run["yield_variance_pct"]) == D("-6") and run["yield_flagged"]
    issues = {i["item"]: i for i in run["issues"]}
    assert (D(issues["Cooking oil"]["variance_pct"]), issues["Cooking oil"]["flagged"]) == (D("5"), True)
    assert (D(issues["Flour"]["variance_pct"]), issues["Flour"]["flagged"]) == (D("0"), False)
    assert (D(issues["Salt and spice mix"]["variance_pct"]), issues["Salt and spice mix"]["flagged"]) == (D("0"), False)
    assert (D(issues["200 g pouch"]["damaged_qty"]), issues["200 g pouch"]["flagged"]) == (D("6"), False)
    assert (D(issues["Carton"]["variance_pct"]), issues["Carton"]["flagged"]) == (D("-10"), True)
    assert {(w["wastage_type"], D(w["quantity"])) for w in run["wastage"]} == {
        ("DAMAGED_PACKAGING", D("6")), ("YIELD_LOSS", D("12"))}
    assert D(run["material_cost"]) == D("3435") and D(run["packaging_cost"]) == D("620")
    assert D(run["total_cost"]) == D("5855") and D(run["cost_per_unit"]) == D("31.143617")
    pouch = [(m["movement_type"], D(m["quantity"])) for m in run["movements"] if m["item"] == "200 g pouch"]
    assert sorted(pouch) == [("DAMAGED_STOCK", D("-6")), ("PRODUCTION_ISSUE", D("-188"))]
    assert any(h["action"] == "PRODUCTION_POSTED" for h in run["history"])
    assert admin.get("/stock/reconciliation")["reconciled"]


def test_production_is_all_or_nothing_when_stock_is_short(api, ids, db):
    supervisor = api("production")
    before = stock_of(supervisor)
    body = run_body(ids)
    body["consumption"][1]["actual_qty"] = "30.5"  # oil: only 30 L exist
    body["consumption"][4]["actual_qty"] = "31"    # cartons: only 30 exist
    error = supervisor.post("/production-runs", body, status=409)
    assert {e["item"] for e in error["errors"]} == {"Cooking oil", "Carton"}
    assert stock_of(supervisor) == before
    assert db.scalar(select(func.count()).select_from(ProductionRun)) == 0


def test_damaged_pouches_cannot_replace_good_ones(api, ids):
    body = run_body(ids)
    body["consumption"][3] = {"item_id": ids["PK-POUCH200"], "actual_qty": "187", "damaged_qty": "7"}
    error = api("production").post("/production-runs", body, status=422)
    assert "at least 188" in error["detail"]


def test_every_bom_material_must_be_reported(api, ids):
    body = run_body(ids)
    body["consumption"] = body["consumption"][:-1]
    assert "Carton" in api("production").post("/production-runs", body, status=422)["detail"]


def test_repeated_production_request_posts_once(api, ids, db):
    supervisor = api("production")
    body = run_body(ids, client_request_id="run-request-1")
    assert supervisor.post("/production-runs", body)["id"] == supervisor.post("/production-runs", body)["id"]
    assert stock_of(supervisor)["FG-MUR200"] == D("238")
    outputs = db.scalar(select(func.count()).where(StockMovement.movement_type == "PRODUCTION_OUTPUT"))
    assert outputs == 1


def test_new_bom_version_does_not_change_history(api, ids):
    admin, supervisor = api("admin"), api("production")
    first = supervisor.post("/production-runs", run_body(ids))
    lines = [{"item_id": ids["RM-FLOUR"], "quantity": "42", "standard_rate": "42"}]
    bom = admin.post("/boms", {"product_id": ids["FG-MUR200"], "batch_output_qty": "200", "effective_from": today(),
                               "lines": lines})
    assert bom["version"] == 2
    assert supervisor.get(f"/production-runs/{first['id']}")["bom_version"] == 1
    active = [b for b in supervisor.get("/boms") if b["is_active"]]
    assert [b["version"] for b in active] == [2]


def test_plan_shows_requirements_and_shortages(api, ids):
    plan = api("production").post("/production/plan", {"product_id": ids["FG-MUR200"], "batch_size": "800",
                                                       "production_date": today()})
    lines = {l["item"]: l for l in plan["lines"]}
    assert D(lines["Flour"]["planned_qty"]) == D("160") and D(lines["Flour"]["shortage_qty"]) == D("60")


def test_adjustment_is_audited(api, ids, db):
    api("admin").post("/stock/adjustments", {"item_id": ids["RM-OIL"], "kind": "ADJUSTMENT", "quantity": "-1",
                                             "reason": "count correction"})
    assert db.scalar(select(AuditLog).where(AuditLog.action == "STOCK_ADJUSTMENT")
                     .order_by(AuditLog.id.desc()).limit(1)).new_values["reason"] == "count correction"


def test_purchase_return_reduces_stock(api, ids):
    admin = api("admin")
    purchase = admin.post("/purchases", {"supplier_id": ids["SUP-AGRO"], "supplier_invoice_no": "R-1",
                                         "purchase_date": today(),
                                         "lines": [{"item_id": ids["RM-FLOUR"], "quantity": "60", "rate": "45",
                                                    "tax_rate_pct": "5"}]})
    assert D(purchase["total_amount"]) == D("2835")
    line = purchase["items"][0]["id"]
    admin.post("/purchase-returns", {"purchase_item_id": line, "quantity": "10", "reason": "damaged bags"})
    assert stock_of(admin)["RM-FLOUR"] == D("150")
    admin.post("/purchase-returns", {"purchase_item_id": line, "quantity": "51", "reason": "too many"}, status=422)
    register = admin.get("/reports/purchase-register")
    # The supplier credit is at the purchase rate (10 x 45 + 5%); stock leaves at the 43.125 average.
    assert D(register["totals"]["total"]) == D("2835") - D("472.50")
    movement = admin.get("/stock/movements", item_id=ids["RM-FLOUR"])[0]
    assert (movement["movement_type"], D(movement["value"])) == ("PURCHASE_RETURN", D("-431.25"))
    assert admin.get("/stock/reconciliation")["reconciled"]
