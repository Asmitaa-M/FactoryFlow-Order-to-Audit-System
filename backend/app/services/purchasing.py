from datetime import date
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import BusinessError, Conflict
from app.models import Purchase, PurchaseItem, PurchaseReturn, Supplier
from app.services import stock
from app.services.common import audit, check_not_future, get_or_404, lock_row, next_number
from app.services.units import to_base
from app.utils.decimals import ZERO, money, qty, rate


def post_purchase(db: Session, *, user_id: int, supplier_id: int, supplier_invoice_no: str,
                  purchase_date: date, lines: list[dict], client_request_id: str | None = None) -> Purchase:
    """Record a purchase and receive the goods into stock in one transaction.

    lines: {item_id, quantity, uom, rate (per entered uom, before tax), tax_rate_pct}.
    Tax is recorded separately and is NOT part of stock value (assumed recoverable as input credit).
    """
    if client_request_id:
        existing = db.scalar(select(Purchase).where(Purchase.client_request_id == client_request_id))
        if existing:
            return existing
    check_not_future(purchase_date, "Purchase date")
    supplier = get_or_404(db, Supplier, supplier_id)
    if not supplier.is_active:
        raise BusinessError("Supplier is inactive")
    if db.scalar(select(Purchase.id).where(Purchase.supplier_id == supplier_id,
                                           Purchase.supplier_invoice_no == supplier_invoice_no)):
        raise Conflict(f"Supplier invoice {supplier_invoice_no} is already recorded for {supplier.name}")
    if not lines:
        raise BusinessError("A purchase needs at least one item")
    if len({line["item_id"] for line in lines}) != len(lines):
        raise BusinessError("Each item may appear only once in a purchase")

    items = stock.lock_items(db, [line["item_id"] for line in lines])
    number, _ = next_number(db, "PUR", purchase_date)
    purchase = Purchase(purchase_number=number, supplier_id=supplier_id, supplier_invoice_no=supplier_invoice_no,
                        purchase_date=purchase_date, taxable_amount=ZERO, tax_amount=ZERO, total_amount=ZERO,
                        client_request_id=client_request_id, created_by=user_id)
    db.add(purchase)
    db.flush()

    for line in lines:
        item = items[line["item_id"]]
        if item.item_type == "FINISHED":
            raise BusinessError(f"{item.name} is a finished product; it is produced, not purchased")
        entered, price = line["quantity"], line["rate"]
        if entered <= 0 or price <= 0:
            raise BusinessError("Quantity and rate must be positive")
        uom = line.get("uom") or item.base_uom
        base_quantity = to_base(db, item, entered, uom)
        taxable = money(entered * price)
        tax_pct = line.get("tax_rate_pct") or ZERO
        row = PurchaseItem(purchase_id=purchase.id, item_id=item.id, quantity=qty(entered), uom=uom, rate=price,
                           base_quantity=base_quantity, base_rate=rate(entered * price / base_quantity),
                           tax_rate_pct=tax_pct, taxable_amount=taxable,
                           tax_amount=money(taxable * tax_pct / 100))
        db.add(row)
        db.flush()
        stock.post_movement(db, item_id=item.id, movement_type="PURCHASE_RECEIPT", quantity=base_quantity,
                            total_value=entered * price, source_type="PURCHASE", source_id=purchase.id,
                            source_line_id=row.id, source_number=number, movement_date=purchase_date,
                            user_id=user_id)
        purchase.taxable_amount += row.taxable_amount
        purchase.tax_amount += row.tax_amount

    purchase.total_amount = purchase.taxable_amount + purchase.tax_amount
    audit(db, user_id, "PURCHASE_ENTRY", "purchase", purchase.id,
          new={"number": number, "supplier": supplier.name, "total": purchase.total_amount,
               "lines": [{"item_id": l["item_id"], "quantity": l["quantity"], "rate": l["rate"]} for l in lines]})
    db.flush()
    db.expire(purchase, ["items"])
    return purchase


def post_purchase_return(db: Session, *, user_id: int, purchase_item_id: int, quantity: Decimal,
                         reason: str, on: date) -> PurchaseReturn:
    """Return goods to the supplier. Stock leaves at the current weighted-average rate."""
    line = lock_row(db, PurchaseItem, purchase_item_id, "Purchase line")
    base_quantity = to_base(db, line.item, quantity, line.item.base_uom)
    returned = db.scalar(select(func.coalesce(func.sum(PurchaseReturn.base_quantity), 0))
                         .where(PurchaseReturn.purchase_item_id == line.id))
    if base_quantity <= 0 or base_quantity > line.base_quantity - returned:
        raise BusinessError("Return quantity exceeds the quantity still returnable on this purchase line")
    number, _ = next_number(db, "PRT", on)
    doc = PurchaseReturn(return_number=number, purchase_item_id=line.id, base_quantity=base_quantity,
                         return_date=on, reason=reason, created_by=user_id)
    db.add(doc)
    db.flush()
    stock.post_movement(db, item_id=line.item_id, movement_type="PURCHASE_RETURN", quantity=-base_quantity,
                        source_type="PURCHASE_RETURN", source_id=doc.id, source_line_id=line.id,
                        source_number=number, movement_date=on, user_id=user_id)
    audit(db, user_id, "PURCHASE_RETURN", "purchase_return", doc.id,
          new={"number": number, "quantity": base_quantity, "reason": reason})
    return doc
