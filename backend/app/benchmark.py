"""Benchmark master data and scenario. Every transaction goes through the same services the API uses."""
from datetime import date, timedelta
from decimal import Decimal as D

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models import (BomHeader, Customer, Invoice, Item, PackagingMaterial, Product, ProductPrice, RawMaterial,
                        Role, SalesOrder, StockMovement, Supplier, UnitConversion, UnitOfMeasure, User)
from app.services import dispatching, invoicing, orders, payments, production, purchasing, stock
from app.utils.dates import today_ist

ROLES = ("ADMIN", "SALESMAN", "PRODUCTION", "AUDITOR", "OWNER")
USERS = (("admin", "Anitha (Admin)", "ADMIN"), ("salesman_a", "Arun (Salesman A)", "SALESMAN"),
         ("salesman_b", "Bala (Salesman B)", "SALESMAN"), ("production", "Prakash (Production)", "PRODUCTION"),
         ("auditor", "Devi (Auditor)", "AUDITOR"), ("owner", "Murugan (Owner)", "OWNER"))
UNITS = (("KG", "Kilogram", "MASS"), ("G", "Gram", "MASS"), ("L", "Litre", "VOLUME"), ("ML", "Millilitre", "VOLUME"),
         ("PCS", "Piece", "COUNT"), ("PKT", "Packet", "COUNT"), ("CTN", "Carton", "COUNT"))
# code, name, type, unit, reorder level, opening quantity, opening rate
ITEMS = (
    ("RM-FLOUR", "Flour", "RAW", "KG", "50", "100", "42"),
    ("RM-OIL", "Cooking oil", "RAW", "L", "15", "30", "140"),
    ("RM-SPICE", "Salt and spice mix", "RAW", "KG", "2", "5", "200"),
    ("PK-POUCH200", "200 g pouch", "PACKAGING", "PCS", "250", "500", "2.50"),
    ("PK-CARTON", "Carton", "PACKAGING", "PCS", "15", "30", "15"),
    # Assumption: opening finished stock is valued at standard material + packaging cost (Rs 3970 / 200).
    ("FG-MUR200", "Murukku 200 g", "FINISHED", "PKT", "50", "50", "19.85"),
)
BOM = (("RM-FLOUR", "40", "42", False), ("RM-OIL", "10", "140", False), ("RM-SPICE", "1.2", "200", False),
       ("PK-POUCH200", "200", "2.50", True), ("PK-CARTON", "10", "15", False))


def _get_or_create(db: Session, model, lookup: dict, values: dict | None = None):
    row = db.scalar(select(model).filter_by(**lookup))
    if row is None:
        row = model(**lookup, **(values or {}))
        db.add(row)
        db.flush()
    return row


def opening_date() -> date:
    """Last day of the previous month, so the current month's reports show it as opening stock."""
    return today_ist().replace(day=1) - timedelta(days=1)


def item_id(db: Session, code: str) -> int:
    return db.scalar(select(Item.id).where(Item.code == code))


def user(db: Session, username: str) -> User:
    return db.scalar(select(User).where(User.username == username))


def seed_master_data(db: Session, password: str) -> None:
    """Safe to run repeatedly: existing records are left untouched."""
    roles = {name: _get_or_create(db, Role, {"name": name}) for name in ROLES}
    for username, full_name, role in USERS:
        if user(db, username) is None:
            db.add(User(username=username, full_name=full_name, role_id=roles[role].id,
                        password_hash=hash_password(password)))
    db.flush()
    admin = user(db, "admin")
    for code, name, dimension in UNITS:
        _get_or_create(db, UnitOfMeasure, {"code": code}, {"name": name, "dimension": dimension})
    for from_uom, to_uom, factor in (("KG", "G", "1000"), ("L", "ML", "1000")):
        _get_or_create(db, UnitConversion, {"item_id": None, "from_uom": from_uom, "to_uom": to_uom},
                       {"factor": D(factor)})

    for code, name, item_type, uom, reorder, _, _ in ITEMS:
        if item_id(db, code):
            continue
        item = Item(code=code, name=name, item_type=item_type, base_uom=uom, reorder_level=D(reorder),
                    created_by=admin.id)
        db.add(item)
        db.flush()
        if item_type == "FINISHED":
            db.add(Product(item_id=item.id, hsn_code="2106", pack_size="200 g"))
        else:
            db.add((RawMaterial if item_type == "RAW" else PackagingMaterial)(item_id=item.id))
    db.flush()
    murukku = item_id(db, "FG-MUR200")
    # Product-specific: this product's carton holds 20 packets. Other products may differ.
    _get_or_create(db, UnitConversion, {"item_id": murukku, "from_uom": "CTN", "to_uom": "PKT"}, {"factor": D("20")})
    since = opening_date().replace(day=1)
    _get_or_create(db, ProductPrice, {"product_id": murukku, "customer_type": None, "effective_from": since},
                   {"price": D("50"), "created_by": admin.id})

    for code, name, kind, address, state, state_code, gstin, salesman in (
            ("CUST-A", "Retailer A", "RETAILER", "21 Bazaar Street, Madurai 625001", "Tamil Nadu", "33",
             "33DUMMYRETA01Z1", "salesman_a"),
            ("CUST-B", "Distributor B", "DISTRIBUTOR", "88 Market Road, Bengaluru 560002", "Karnataka", "29",
             "29DUMMYDISB01Z2", "salesman_b")):
        _get_or_create(db, Customer, {"code": code}, {
            "name": name, "customer_type": kind, "address": address, "state": state, "state_code": state_code,
            "gstin": gstin, "salesman_id": user(db, salesman).id, "payment_terms_days": 30, "created_by": admin.id})
    for code, name, address in (("SUP-AGRO", "Kaveri Agro Mills (demo)", "SIDCO Estate, Thanjavur"),
                                ("SUP-PACK", "Sri Packaging (demo)", "Ambattur, Chennai")):
        _get_or_create(db, Supplier, {"code": code}, {"name": name, "address": address, "state": "Tamil Nadu",
                                                      "created_by": admin.id})

    if db.scalar(select(BomHeader.id).where(BomHeader.product_id == murukku)) is None:
        production.create_bom(db, user_id=admin.id, product_id=murukku, batch_output_qty=D("200"),
                              expected_yield_pct=D("100"), effective_from=since,
                              lines=[{"item_id": item_id(db, code), "quantity": D(q), "standard_rate": D(r),
                                      "one_per_output": one} for code, q, r, one in BOM])

    for code, _, _, _, _, quantity, rate in ITEMS:
        target = item_id(db, code)
        if db.scalar(select(StockMovement.id).where(StockMovement.item_id == target).limit(1)) is None:
            stock.post_adjustment(db, user_id=admin.id, item_id=target, kind="OPENING", quantity=D(quantity),
                                  unit_cost=D(rate), reason="Benchmark opening stock", on=opening_date())
    db.commit()


def run_scenario(db: Session) -> None:
    """Steps 1-8 of the benchmark, dated today. Re-running does not duplicate anything."""
    today = today_ist()
    admin, supervisor = user(db, "admin"), user(db, "production")
    customer = {c.code: c for c in db.scalars(select(Customer))}

    # Step 1: purchase 60 kg flour at Rs 45
    purchasing.post_purchase(
        db, user_id=admin.id, supplier_id=db.scalar(select(Supplier.id).where(Supplier.code == "SUP-AGRO")),
        supplier_invoice_no="KAM-1001", purchase_date=today, client_request_id="BENCH-PURCHASE-1",
        lines=[{"item_id": item_id(db, "RM-FLOUR"), "quantity": D("60"), "uom": "KG", "rate": D("45")}])
    db.commit()

    # Steps 2 and 8: production run with labour and gas/power
    used = (("RM-FLOUR", "40", "0"), ("RM-OIL", "10.5", "0"), ("RM-SPICE", "1.2", "0"),
            ("PK-POUCH200", "188", "6"), ("PK-CARTON", "9", "0"))
    production.post_run(
        db, user_id=supervisor.id, product_id=item_id(db, "FG-MUR200"), batch_size=D("200"), production_date=today,
        good_output=D("188"), labour_cost=D("1200"), utility_cost=D("600"), client_request_id="BENCH-RUN-1",
        consumption=[{"item_id": item_id(db, c), "actual_qty": D(a), "damaged_qty": D(d)} for c, a, d in used])
    db.commit()

    def order(salesman: str, code: str, quantity: str, key: str) -> SalesOrder:
        result = orders.create_order(db, user=user(db, salesman), customer_id=customer[code].id,
                                     lines=[{"product_id": item_id(db, "FG-MUR200"), "quantity": D(quantity)}],
                                     client_request_id=key)
        db.commit()
        return result

    # Step 5: Retailer A - approve, invoice, dispatch 150
    order_a = order("salesman_a", "CUST-A", "150", "BENCH-ORDER-A")
    if order_a.status == "SUBMITTED":
        orders.approve_order(db, user=admin, order_id=order_a.id)
        db.commit()
    if db.get(SalesOrder, order_a.id, populate_existing=True).status == "APPROVED":
        invoicing.create_invoice(db, user=admin, order_id=order_a.id)
        db.commit()
    invoice = db.scalar(select(Invoice).where(Invoice.order_id == order_a.id, Invoice.status == "POSTED"))
    if db.get(SalesOrder, order_a.id, populate_existing=True).status == "INVOICED":
        dispatching.post_dispatch(db, user=admin, invoice_id=invoice.id, dispatch_date=today,
                                  client_request_id="BENCH-DISPATCH-A")
        db.commit()

    # Step 6: Distributor B wants 120 but only 88 remain - it stays SUBMITTED
    order("salesman_b", "CUST-B", "120", "BENCH-ORDER-B")

    # Step 7: Rs 4,000 received from Retailer A
    payments.record_payment(db, user=admin, customer_id=customer["CUST-A"].id, amount=D("4000"), payment_date=today,
                            mode="UPI", reference_number="UPI-DEMO-4000", client_request_id="BENCH-PAYMENT-1")
    db.commit()
