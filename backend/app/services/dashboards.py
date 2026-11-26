"""Role dashboards, computed from transactions on every request."""
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import (CreditNote, Dispatch, DispatchItem, InvoiceItem, Item, Payment, ProductionRun, SalesOrder,
                        User)
from app.reports import definitions as reports
from app.services.orders import reserved_quantity
from app.utils.dates import today_ist
from app.utils.decimals import ZERO, money


def _order_brief(o: SalesOrder) -> dict:
    return {"id": o.id, "order_number": o.order_number, "customer": o.customer.name, "status": o.status,
            "subtotal": o.subtotal, "order_date": o.order_date}


def _stock(db: Session, item_type: str) -> list[dict]:
    return [{"id": i.id, "item": i.name, "uom": i.base_uom, "quantity": i.qty_on_hand,
             "reorder_level": i.reorder_level, "value": money(i.stock_value)}
            for i in db.scalars(select(Item).where(Item.item_type == item_type, Item.is_active).order_by(Item.name))]


def _low_stock(db: Session) -> list[dict]:
    stmt = select(Item).where(Item.is_active, Item.reorder_level > 0, Item.qty_on_hand <= Item.reorder_level)
    return [{"item": i.name, "quantity": i.qty_on_hand, "reorder_level": i.reorder_level, "uom": i.base_uom}
            for i in db.scalars(stmt.order_by(Item.name))]


def _runs(db: Session, limit: int = 10) -> list[dict]:
    stmt = select(ProductionRun).order_by(ProductionRun.production_date.desc(), ProductionRun.id.desc()).limit(limit)
    return [{"id": r.id, "run_number": r.run_number, "date": r.production_date, "product": r.product.name,
             "expected": r.expected_output, "good": r.output.good_qty,
             "yield_variance_pct": r.output.yield_variance_pct, "cost_per_unit": money(r.cost_per_unit)}
            for r in db.scalars(stmt)]


def _variance_alerts(db: Session, since) -> list[dict]:
    stmt = select(ProductionRun).where(ProductionRun.production_date >= since).order_by(ProductionRun.id.desc())
    alerts = []
    for r in db.scalars(stmt):
        if r.output.flagged:
            alerts.append({"run_id": r.id, "run_number": r.run_number, "what": "Yield",
                           "variance_pct": r.output.yield_variance_pct})
        alerts += [{"run_id": r.id, "run_number": r.run_number, "what": i.item.name,
                    "variance_pct": i.variance_pct} for i in r.issues if i.flagged]
    return alerts


def _net_sales(rows: list[dict]):
    return sum((r["taxable"] for r in rows), ZERO)


def _gross_margin(db: Session, start, end) -> dict:
    """Matched on dispatched goods: revenue at invoice rate versus weighted-average cost, net of returns."""
    revenue, cost = ZERO, ZERO
    stmt = (select(DispatchItem, InvoiceItem.rate).join(Dispatch, Dispatch.id == DispatchItem.dispatch_id)
            .join(InvoiceItem, InvoiceItem.id == DispatchItem.invoice_item_id)
            .where(Dispatch.dispatch_date.between(start, end)))
    for item, price in db.execute(stmt):
        revenue += money(item.quantity * price)
        cost += item.cost_amount
    for note in db.scalars(select(CreditNote).where(CreditNote.note_date.between(start, end))):
        revenue -= note.taxable_amount
        cost -= note.cost_amount
    margin = revenue - cost
    return {"revenue": revenue, "cost_of_goods": cost, "gross_margin": margin,
            "margin_pct": money(margin / revenue * 100) if revenue else None}


def dashboard(db: Session, user: User) -> dict:
    role, today = user.role.name, today_ist()
    month_start = today.replace(day=1)
    month = reports.Params(month_start, today)
    data: dict = {"role": role, "as_of": today, "month_start": month_start}

    if role == "SALESMAN":
        mine = SalesOrder.salesman_id == user.id
        data["status_counts"] = dict(db.execute(
            select(SalesOrder.status, func.count()).where(mine).group_by(SalesOrder.status)).all())
        data["recent_orders"] = [_order_brief(o) for o in db.scalars(
            select(SalesOrder).where(mine).order_by(SalesOrder.id.desc()).limit(10))]
    elif role == "ADMIN":
        def orders_in(*states):
            return [_order_brief(o) for o in db.scalars(
                select(SalesOrder).where(SalesOrder.status.in_(states)).order_by(SalesOrder.id))]

        data["pending_orders"] = orders_in("SUBMITTED")
        data["approved_orders"] = orders_in("APPROVED", "INVOICED", "PARTIALLY_DISPATCHED")
        data["todays_invoices"] = [r for r in reports.sales_register(db, reports.Params(today, today)).rows
                                   if r["type"] == "Invoice"]
        data["todays_dispatches"] = [
            {"number": d.dispatch_number, "invoice": d.invoice.invoice_number, "customer": d.invoice.customer_name}
            for d in db.scalars(select(Dispatch).where(Dispatch.dispatch_date == today))]
        shortages = []
        for item in db.scalars(select(Item).where(Item.item_type == "FINISHED")):
            demand = ZERO
            for order in db.scalars(select(SalesOrder).where(SalesOrder.status == "SUBMITTED")):
                demand += sum((l.quantity for l in order.items if l.product_id == item.id), ZERO)
            available = item.qty_on_hand - reserved_quantity(db, item.id)
            if demand > available:
                shortages.append({"item": item.name, "pending_demand": demand, "available": available,
                                  "shortage": demand - available, "uom": item.base_uom})
        data["order_shortages"] = shortages
        data["low_stock"] = _low_stock(db)
        data["recent_payments"] = [
            {"number": p.payment_number, "customer": p.customer.name, "date": p.payment_date, "amount": p.amount,
             "mode": p.mode} for p in db.scalars(select(Payment).order_by(Payment.id.desc()).limit(8))]
    elif role == "PRODUCTION":
        data["raw_materials"] = _stock(db, "RAW")
        data["packaging"] = _stock(db, "PACKAGING")
        data["finished_goods"] = _stock(db, "FINISHED")
        data["runs"] = _runs(db)
        data["variance_alerts"] = _variance_alerts(db, today - timedelta(days=30))
        data["low_stock"] = _low_stock(db)
    else:  # OWNER and AUDITOR
        sales = reports.sales_register(db, month).rows
        produced = reports.production_report(db, month)
        open_rows = reports.open_items(db, today)
        data["month_sales"] = _net_sales(sales)
        gst = reports.gst_summary(db, month).totals
        data["month_gst"] = {**gst, "tax_total": gst["cgst"] + gst["sgst"] + gst["igst"]}
        data["month_purchases"] = reports.purchase_register(db, month).totals
        data["month_production"] = {"runs": len(produced.rows), "good_units": produced.totals["good"],
                                    "total_cost": produced.totals["total_cost"]}
        data["outstanding"] = sum((r["outstanding"] for r in open_rows), ZERO)
        data["ageing"] = reports.ageing(db, month).totals
        data["stock_valuation"] = [
            {"category": kind, "value": sum((r["value"] for r in _stock(db, kind)), ZERO)}
            for kind in ("RAW", "PACKAGING", "FINISHED")]
        if role == "OWNER":
            data["today_sales"] = _net_sales([r for r in sales if r["date"] == today])
            daily: dict = {}
            for r in sales:
                daily[r["date"]] = daily.get(r["date"], ZERO) + r["taxable"]
            data["daily_sales"] = [{"date": d, "taxable": v} for d, v in sorted(daily.items())]
            data["gross_margin"] = _gross_margin(db, month_start, today)
            data["runs"] = _runs(db)
            data["raw_materials"] = _stock(db, "RAW")
            data["packaging"] = _stock(db, "PACKAGING")
            data["finished_goods"] = _stock(db, "FINISHED")
            data["low_stock"] = _low_stock(db)
            data["variance_alerts"] = _variance_alerts(db, month_start)
    return data
