"""The 14 reports. Each one is a query over posted transactions; nothing is stored or hard-coded."""
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.errors import BusinessError
from app.models import (CreditNote, Invoice, InvoiceItem, Item, Payment, PaymentAllocation,
                        ProductionRun, Purchase, PurchaseItem, PurchaseReturn,
                        StockMovement, User)
from app.services.orders import price_for
from app.utils.decimals import ZERO, money


@dataclass
class Report:
    title: str
    columns: list[tuple[str, str, str]]  # (key, heading, kind: text|date|money|qty|pct)
    rows: list[dict]
    total_keys: tuple[str, ...] = ()
    note: str = ""
    totals: dict = field(default_factory=dict)

    def __post_init__(self):
        self.totals = {key: sum((row[key] for row in self.rows if row.get(key) is not None), ZERO)
                       for key in self.total_keys}


@dataclass
class Params:
    date_from: date
    date_to: date
    item_id: int | None = None


TAX_KEYS = ("taxable", "cgst", "sgst", "igst", "total")
TAX_COLUMNS = [("taxable", "Taxable", "money"), ("cgst", "CGST", "money"), ("sgst", "SGST", "money"),
               ("igst", "IGST", "money"), ("total", "Total", "money")]


def _tax_values(doc, sign: int) -> dict:
    return {"taxable": sign * doc.taxable_amount, "cgst": sign * doc.cgst_amount, "sgst": sign * doc.sgst_amount,
            "igst": sign * doc.igst_amount, "total": sign * doc.total_amount}


def _invoices(db: Session, p: Params) -> list[Invoice]:
    return db.scalars(select(Invoice).options(selectinload(Invoice.items))
                      .where(Invoice.invoice_date.between(p.date_from, p.date_to))
                      .order_by(Invoice.invoice_date, Invoice.id)).all()


def _credit_notes(db: Session, p: Params) -> list[CreditNote]:
    return db.scalars(select(CreditNote).where(CreditNote.note_date.between(p.date_from, p.date_to))
                      .order_by(CreditNote.note_date, CreditNote.id)).all()


def sales_register(db: Session, p: Params) -> Report:
    rows = []
    for inv in _invoices(db, p):
        sign = 0 if inv.status == "CANCELLED" else 1
        rows.append({"date": inv.invoice_date, "number": inv.invoice_number, "type": "Invoice",
                     "customer": inv.customer_name, "gstin": inv.customer_gstin or "Unregistered",
                     "place": inv.place_of_supply, "status": inv.status, **_tax_values(inv, sign)})
    for note in _credit_notes(db, p):
        inv = note.invoice
        rows.append({"date": note.note_date, "number": note.credit_note_number, "type": "Credit note",
                     "customer": inv.customer_name, "gstin": inv.customer_gstin or "Unregistered",
                     "place": inv.place_of_supply, "status": "POSTED", **_tax_values(note, -1)})
    rows.sort(key=lambda r: (r["date"], r["number"]))
    return Report("Sales register", [("date", "Date", "date"), ("number", "Document", "text"),
                  ("type", "Type", "text"), ("customer", "Customer", "text"), ("gstin", "GSTIN", "text"),
                  ("place", "Place of supply", "text"), ("status", "Status", "text"), *TAX_COLUMNS],
                  rows, TAX_KEYS, "Cancelled invoices are listed with zero value. Credit notes are negative.")


def customer_sales(db: Session, p: Params) -> Report:
    grouped: dict = {}
    for row in sales_register(db, p).rows:
        if row["status"] == "CANCELLED":
            continue
        entry = grouped.setdefault(row["customer"], {"customer": row["customer"], "documents": 0,
                                                     **{k: ZERO for k in TAX_KEYS}})
        entry["documents"] += 1
        for key in TAX_KEYS:
            entry[key] += row[key]
    return Report("Customer-wise sales", [("customer", "Customer", "text"), ("documents", "Documents", "qty"),
                  *TAX_COLUMNS], sorted(grouped.values(), key=lambda r: r["customer"]), TAX_KEYS)


def product_sales(db: Session, p: Params) -> Report:
    grouped: dict = {}

    def entry(line: InvoiceItem) -> dict:
        return grouped.setdefault(line.product_id, {"product": line.description, "hsn": line.hsn_code,
                                                    "sold": ZERO, "returned": ZERO, "net": ZERO, "taxable": ZERO})

    for inv in _invoices(db, p):
        if inv.status != "CANCELLED":
            for line in inv.items:
                row = entry(line)
                row["sold"] += line.quantity
                row["net"] += line.quantity
                row["taxable"] += line.taxable_amount
    for note in _credit_notes(db, p):
        row = entry(note.invoice_item)
        row["returned"] += note.quantity
        row["net"] -= note.quantity
        row["taxable"] -= note.taxable_amount
    return Report("Product-wise sales", [("product", "Product", "text"), ("hsn", "HSN", "text"),
                  ("sold", "Invoiced qty", "qty"), ("returned", "Returned qty", "qty"), ("net", "Net qty", "qty"),
                  ("taxable", "Net taxable value", "money")], list(grouped.values()),
                  ("sold", "returned", "net", "taxable"))


def gst_summary(db: Session, p: Params) -> Report:
    grouped: dict = {}

    def add(inv: Invoice, line: InvoiceItem, amounts, sign: int):
        key = (inv.is_interstate, inv.place_of_supply_code, line.hsn_code, line.gst_rate_pct,
               "Registered (B2B)" if inv.customer_gstin else "Unregistered (B2C)")
        row = grouped.setdefault(key, {
            "supply": "Inter-state" if inv.is_interstate else "Intra-state",
            "place": f"{inv.place_of_supply_code} - {inv.place_of_supply}", "party": key[4], "hsn": line.hsn_code,
            "rate": line.gst_rate_pct, **{k: ZERO for k in TAX_KEYS}})
        for name, value in _tax_values(amounts, sign).items():
            row[name] += value

    for inv in _invoices(db, p):
        if inv.status != "CANCELLED":
            for line in inv.items:
                add(inv, line, line, 1)
    for note in _credit_notes(db, p):
        add(note.invoice, note.invoice_item, note, -1)
    return Report("GST outward supply summary", [("supply", "Supply type", "text"),
                  ("place", "Place of supply", "text"), ("party", "Recipient", "text"), ("hsn", "HSN", "text"),
                  ("rate", "GST %", "pct"), *TAX_COLUMNS], [grouped[k] for k in sorted(grouped)], TAX_KEYS,
                  "Internal summary for review. This is not a GST return and nothing is filed with the GST portal.")


def purchase_register(db: Session, p: Params) -> Report:
    rows = []
    stmt = (select(PurchaseItem, Purchase).join(Purchase)
            .where(Purchase.purchase_date.between(p.date_from, p.date_to)).order_by(Purchase.purchase_date, Purchase.id))
    for line, purchase in db.execute(stmt):
        rows.append({"date": purchase.purchase_date, "number": purchase.purchase_number,
                     "supplier": purchase.supplier.name, "bill": purchase.supplier_invoice_no, "item": line.item.name,
                     "quantity": line.quantity, "uom": line.uom, "rate": line.rate, "taxable": line.taxable_amount,
                     "tax": line.tax_amount, "total": line.taxable_amount + line.tax_amount})
    returns = (select(PurchaseReturn, PurchaseItem, Purchase)
               .join(PurchaseItem, PurchaseItem.id == PurchaseReturn.purchase_item_id)
               .join(Purchase, Purchase.id == PurchaseItem.purchase_id)
               .where(PurchaseReturn.return_date.between(p.date_from, p.date_to)))
    for ret, line, purchase in db.execute(returns):
        taxable = money(ret.base_quantity * line.base_rate)
        tax = money(taxable * line.tax_rate_pct / 100)
        rows.append({"date": ret.return_date, "number": ret.return_number, "supplier": purchase.supplier.name,
                     "bill": purchase.supplier_invoice_no, "item": f"{line.item.name} (return)",
                     "quantity": -ret.base_quantity, "uom": line.item.base_uom, "rate": line.base_rate,
                     "taxable": -taxable, "tax": -tax, "total": -(taxable + tax)})
    return Report("Purchase register", [("date", "Date", "date"), ("number", "Document", "text"),
                  ("supplier", "Supplier", "text"), ("bill", "Supplier invoice", "text"), ("item", "Item", "text"),
                  ("quantity", "Qty", "qty"), ("uom", "Unit", "text"), ("rate", "Rate", "money"),
                  ("taxable", "Taxable", "money"), ("tax", "Tax", "money"), ("total", "Total", "money")],
                  rows, ("taxable", "tax", "total"))


BUCKET_FOR = {"PURCHASE_RECEIPT": "purchased", "PRODUCTION_OUTPUT": "produced", "PRODUCTION_ISSUE": "issued",
              "DAMAGED_STOCK": "damaged", "SALES_DISPATCH": "dispatched", "SALES_RETURN": "sales_return",
              "PURCHASE_RETURN": "purchase_return", "STOCK_ADJUSTMENT": "adjusted"}
OUTWARD = {"issued", "damaged", "dispatched", "purchase_return"}  # shown as positive numbers


def stock_summary(db: Session, p: Params) -> Report:
    items = db.scalars(select(Item).order_by(Item.item_type, Item.name)).all()
    rows = {i.id: {"item": i.name, "category": i.item_type, "uom": i.base_uom, "opening": ZERO, "closing": ZERO,
                   "value": ZERO, **{b: ZERO for b in BUCKET_FOR.values()}} for i in items
            if p.item_id in (None, i.id)}
    stmt = select(StockMovement).where(StockMovement.movement_date <= p.date_to)
    for m in db.scalars(stmt):
        row = rows.get(m.item_id)
        if row is None:
            continue
        row["closing"] += m.quantity
        row["value"] += m.value
        if m.movement_date < p.date_from or m.source_type == "OPENING_STOCK":
            row["opening"] += m.quantity
        else:
            bucket = BUCKET_FOR[m.movement_type]
            row[bucket] += -m.quantity if bucket in OUTWARD else m.quantity
    for row in rows.values():
        row["rate"] = money(row["value"] / row["closing"]) if row["closing"] else ZERO
        row["value"] = money(row["value"])
    headings = [("opening", "Opening"), ("purchased", "Purchased"), ("produced", "Produced"), ("issued", "Issued"),
                ("damaged", "Damaged"), ("dispatched", "Dispatched"), ("sales_return", "Sales ret."),
                ("purchase_return", "Purch. ret."), ("adjusted", "Adjusted"), ("closing", "Closing")]
    return Report("Stock summary", [("item", "Item", "text"), ("category", "Category", "text"),
                  ("uom", "Unit", "text"), *[(k, h, "qty") for k, h in headings],
                  ("rate", "Avg rate", "money"), ("value", "Stock value", "money")], list(rows.values()), ("value",),
                  "Closing = opening + purchased + produced - issued - damaged - dispatched + sales returns "
                  "- purchase returns +/- adjustments. Value is weighted average.")


def stock_ledger(db: Session, p: Params) -> Report:
    stmt = (select(StockMovement, User.full_name).join(User, User.id == StockMovement.created_by)
            .where(StockMovement.movement_date.between(p.date_from, p.date_to))
            .order_by(StockMovement.movement_date, StockMovement.id))
    if p.item_id:
        stmt = stmt.where(StockMovement.item_id == p.item_id)
    rows = [{"date": m.movement_date, "item": m.item.name, "type": m.movement_type, "quantity": m.quantity,
             "uom": m.uom, "balance": m.balance_after, "rate": money(m.unit_cost), "value": money(m.value),
             "source_type": m.source_type, "source": m.source_number, "source_id": m.source_id,
             "batch": m.batch_number or "", "user": user} for m, user in db.execute(stmt)]
    return Report("Stock movement ledger", [("date", "Date", "date"), ("item", "Item", "text"),
                  ("type", "Movement", "text"), ("quantity", "Qty", "qty"), ("uom", "Unit", "text"),
                  ("balance", "Balance", "qty"), ("rate", "Rate", "money"), ("value", "Value", "money"),
                  ("source_type", "Source type", "text"), ("source", "Source document", "text"),
                  ("batch", "Batch", "text"), ("user", "User", "text")], rows)


def _runs(db: Session, p: Params) -> list[ProductionRun]:
    return db.scalars(select(ProductionRun)
                      .options(selectinload(ProductionRun.issues), selectinload(ProductionRun.output),
                               selectinload(ProductionRun.wastage))
                      .where(ProductionRun.production_date.between(p.date_from, p.date_to))
                      .order_by(ProductionRun.production_date, ProductionRun.id)).all()


def production_report(db: Session, p: Params) -> Report:
    rows = [{"date": r.production_date, "run": r.run_number, "product": r.product.name, "batch": r.batch_size,
             "expected": r.expected_output, "good": r.output.good_qty, "variance": r.output.yield_variance_pct,
             "flag": "FLAGGED" if r.output.flagged or any(i.flagged for i in r.issues) else "OK",
             "total_cost": r.total_cost, "cost_per_unit": money(r.cost_per_unit)} for r in _runs(db, p)]
    return Report("Production report", [("date", "Date", "date"), ("run", "Run", "text"),
                  ("product", "Product", "text"), ("batch", "Batch size", "qty"), ("expected", "Expected", "qty"),
                  ("good", "Good output", "qty"), ("variance", "Yield variance %", "pct"), ("flag", "Status", "text"),
                  ("total_cost", "Total cost", "money"), ("cost_per_unit", "Cost/unit", "money")],
                  rows, ("expected", "good", "total_cost"))


def consumption_report(db: Session, p: Params) -> Report:
    rows = [{"date": r.production_date, "run": r.run_number, "item": i.item.name, "uom": i.item.base_uom,
             "planned": i.planned_qty, "used": i.actual_qty, "damaged": i.damaged_qty,
             "consumed": i.actual_qty + i.damaged_qty, "variance": i.variance_pct,
             "flag": "FLAGGED" if i.flagged else "OK", "cost": i.cost}
            for r in _runs(db, p) for i in r.issues]
    return Report("Planned versus actual consumption", [("date", "Date", "date"), ("run", "Run", "text"),
                  ("item", "Material", "text"), ("uom", "Unit", "text"), ("planned", "Planned", "qty"),
                  ("used", "Used", "qty"), ("damaged", "Damaged", "qty"), ("consumed", "Total consumed", "qty"),
                  ("variance", "Variance %", "pct"), ("flag", "Status", "text"), ("cost", "Cost", "money")],
                  rows, ("cost",))


def yield_wastage(db: Session, p: Params) -> Report:
    rows = []
    for r in _runs(db, p):
        base = {"date": r.production_date, "run": r.run_number, "expected": r.expected_output,
                "good": r.output.good_qty, "variance": r.output.yield_variance_pct,
                "flag": "FLAGGED" if r.output.flagged else "OK"}
        for w in r.wastage or [None]:
            rows.append({**base, "wastage_type": w.wastage_type if w else "NONE", "item": w.item.name if w else "",
                         "quantity": w.quantity if w else ZERO, "uom": w.item.base_uom if w else ""})
    return Report("Yield and wastage report", [("date", "Date", "date"), ("run", "Run", "text"),
                  ("expected", "Expected", "qty"), ("good", "Good output", "qty"),
                  ("variance", "Yield variance %", "pct"), ("flag", "Status", "text"),
                  ("wastage_type", "Wastage type", "text"), ("item", "Item", "text"), ("quantity", "Qty", "qty"),
                  ("uom", "Unit", "text")], rows)


def collections(db: Session, p: Params) -> Report:
    stmt = (select(PaymentAllocation, Payment, Invoice).join(Payment, Payment.id == PaymentAllocation.payment_id)
            .join(Invoice, Invoice.id == PaymentAllocation.invoice_id)
            .where(Payment.payment_date.between(p.date_from, p.date_to)).order_by(Payment.payment_date, Payment.id))
    rows = [{"date": pay.payment_date, "receipt": pay.payment_number, "customer": inv.customer_name,
             "mode": pay.mode, "reference": pay.reference_number or "", "invoice": inv.invoice_number,
             "amount": alloc.amount} for alloc, pay, inv in db.execute(stmt)]
    return Report("Payment and collection report", [("date", "Date", "date"), ("receipt", "Receipt", "text"),
                  ("customer", "Customer", "text"), ("mode", "Mode", "text"), ("reference", "Reference", "text"),
                  ("invoice", "Invoice", "text"), ("amount", "Amount", "money")], rows, ("amount",))


def open_items(db: Session, as_of: date) -> list[dict]:
    """Invoices with their balance as of a date (payments and credit notes up to that date)."""
    paid = dict(db.execute(select(PaymentAllocation.invoice_id, func.sum(PaymentAllocation.amount))
                           .join(Payment, Payment.id == PaymentAllocation.payment_id)
                           .where(Payment.payment_date <= as_of).group_by(PaymentAllocation.invoice_id)).all())
    credited = dict(db.execute(select(CreditNote.invoice_id, func.sum(CreditNote.total_amount))
                               .where(CreditNote.note_date <= as_of).group_by(CreditNote.invoice_id)).all())
    result = []
    for inv in db.scalars(select(Invoice).where(Invoice.status == "POSTED", Invoice.invoice_date <= as_of)
                          .order_by(Invoice.invoice_date, Invoice.id)):
        result.append({"invoice_id": inv.id, "customer_id": inv.customer_id, "customer": inv.customer_name,
                       "invoice": inv.invoice_number, "date": inv.invoice_date, "due_date": inv.due_date,
                       "invoiced": inv.total_amount, "paid": paid.get(inv.id, ZERO),
                       "credited": credited.get(inv.id, ZERO),
                       "outstanding": inv.total_amount - paid.get(inv.id, ZERO) - credited.get(inv.id, ZERO),
                       "age": (as_of - inv.invoice_date).days})
    return result


def customer_outstanding(db: Session, p: Params) -> Report:
    grouped: dict = {}
    keys = ("invoiced", "paid", "credited", "outstanding")
    for row in open_items(db, p.date_to):
        entry = grouped.setdefault(row["customer_id"], {"customer": row["customer"], **{k: ZERO for k in keys}})
        for key in keys:
            entry[key] += row[key]
    return Report(f"Customer outstanding as of {p.date_to:%d-%m-%Y}", [("customer", "Customer", "text"),
                  ("invoiced", "Invoiced", "money"), ("paid", "Paid", "money"), ("credited", "Credit notes", "money"),
                  ("outstanding", "Outstanding", "money")], list(grouped.values()), keys,
                  "Outstanding = invoice totals - allocated payments - credit notes.")


BUCKETS = (("b0_30", "0-30 days", 30), ("b31_60", "31-60 days", 60), ("b61_90", "61-90 days", 90),
           ("b90", "Above 90 days", None))


def bucket_for(age_days: int) -> str:
    for key, _, limit in BUCKETS:
        if limit is None or age_days <= limit:
            return key
    raise AssertionError("unreachable")


def ageing(db: Session, p: Params) -> Report:
    keys = tuple(b[0] for b in BUCKETS) + ("outstanding",)
    grouped: dict = defaultdict(dict)
    for row in open_items(db, p.date_to):
        if row["outstanding"] == 0:
            continue
        entry = grouped[row["customer_id"]]
        if not entry:
            entry.update(customer=row["customer"], **{k: ZERO for k in keys})
        entry[bucket_for(row["age"])] += row["outstanding"]
        entry["outstanding"] += row["outstanding"]
    return Report(f"Outstanding ageing as of {p.date_to:%d-%m-%Y}", [("customer", "Customer", "text"),
                  *[(k, label, "money") for k, label, _ in BUCKETS], ("outstanding", "Total", "money")],
                  list(grouped.values()), keys, "Age is counted in days from the invoice date.")


def costing(db: Session, p: Params) -> Report:
    rows = []
    for r in _runs(db, p):
        try:
            price = price_for(db, r.product_id, "RETAILER", r.production_date)
        except BusinessError:  # no price defined on that date
            price = None
        cost = money(r.cost_per_unit)
        rows.append({"date": r.production_date, "run": r.run_number, "product": r.product.name,
                     "material": r.material_cost, "packaging": r.packaging_cost, "labour": r.labour_cost,
                     "utilities": r.utility_cost, "other": r.other_cost, "total": r.total_cost,
                     "good": r.output.good_qty, "cost_per_unit": cost, "price": price,
                     "margin": None if price is None else price - cost,
                     "margin_pct": None if price is None else money((price - cost) / price * 100)})
    return Report("Product costing report", [("date", "Date", "date"), ("run", "Run", "text"),
                  ("product", "Product", "text"), ("material", "Material", "money"),
                  ("packaging", "Packaging", "money"), ("labour", "Labour", "money"),
                  ("utilities", "Gas/power", "money"), ("other", "Other", "money"), ("total", "Total cost", "money"),
                  ("good", "Good units", "qty"), ("cost_per_unit", "Cost/unit", "money"),
                  ("price", "Selling price", "money"), ("margin", "Gross margin/unit", "money"),
                  ("margin_pct", "Margin %", "pct")], rows,
                  ("material", "packaging", "labour", "utilities", "other", "total", "good"),
                  "Labour and gas/power are charged directly to the run. Run cost is absorbed by good units only.")


# key -> (builder, roles allowed)
FINANCE = ("ADMIN", "AUDITOR", "OWNER")
STOCK_ROLES = ("ADMIN", "AUDITOR", "OWNER", "PRODUCTION")
REPORTS = {
    "sales-register": (sales_register, FINANCE),
    "customer-sales": (customer_sales, FINANCE),
    "product-sales": (product_sales, FINANCE),
    "gst-summary": (gst_summary, FINANCE),
    "purchase-register": (purchase_register, STOCK_ROLES),
    "stock-summary": (stock_summary, STOCK_ROLES),
    "stock-ledger": (stock_ledger, STOCK_ROLES),
    "production": (production_report, STOCK_ROLES),
    "consumption": (consumption_report, STOCK_ROLES),
    "yield-wastage": (yield_wastage, STOCK_ROLES),
    "collections": (collections, FINANCE),
    "outstanding": (customer_outstanding, FINANCE),
    "ageing": (ageing, FINANCE),
    "costing": (costing, FINANCE),
}
