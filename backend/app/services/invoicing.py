"""Tax invoices, cancellation and sales-return credit notes."""
from datetime import timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import BusinessError, Conflict
from app.models import (CreditNote, Dispatch, DispatchItem, Invoice, InvoiceItem, Item, PaymentAllocation, Product,
                        SalesOrder, SalesOrderItem, User)
from app.services import stock
from app.services.common import audit, get_or_404, lock_row, next_number
from app.services.gst import compute_tax
from app.services.units import to_base
from app.utils.dates import today_ist
from app.utils.decimals import ZERO, money, plain, rate


def tax_preview(order: SalesOrder) -> dict:
    """What the invoice would look like. Nothing is saved."""
    settings = get_settings()
    interstate = order.customer.state_code != settings.factory_state_code
    taxes = [compute_tax(line.amount, settings.gst_rate_pct, interstate) for line in order.items]
    return {"is_interstate": interstate,
            "taxable_amount": sum((t.taxable for t in taxes), ZERO),
            "cgst_amount": sum((t.cgst for t in taxes), ZERO),
            "sgst_amount": sum((t.sgst for t in taxes), ZERO),
            "igst_amount": sum((t.igst for t in taxes), ZERO),
            "total_amount": sum((t.total for t in taxes), ZERO)}


def create_invoice(db: Session, *, user: User, order_id: int) -> Invoice:
    order = lock_row(db, SalesOrder, order_id, "Order")
    if order.status != "APPROVED":
        raise Conflict(f"Only APPROVED orders can be invoiced; this one is {order.status}")
    settings = get_settings()
    customer = order.customer
    today = today_ist()
    interstate = customer.state_code != settings.factory_state_code
    totals = tax_preview(order)
    number, fy = next_number(db, "INV", today)
    invoice = Invoice(
        invoice_number=number, financial_year=fy, invoice_date=today,
        due_date=today + timedelta(days=customer.payment_terms_days), order_id=order.id, customer_id=customer.id,
        customer_name=customer.name, customer_address=customer.address, customer_gstin=customer.gstin,
        place_of_supply=customer.state, place_of_supply_code=customer.state_code,
        payment_terms_days=customer.payment_terms_days, status="POSTED", created_by=user.id, **totals)
    db.add(invoice)
    db.flush()
    for line in order.items:
        product = db.get(Product, line.product_id)
        tax = compute_tax(line.amount, settings.gst_rate_pct, interstate)
        db.add(InvoiceItem(
            invoice_id=invoice.id, order_item_id=line.id, product_id=line.product_id,
            description=product.item.name, hsn_code=product.hsn_code, quantity=line.quantity,
            uom=product.item.base_uom, rate=line.rate, gst_rate_pct=settings.gst_rate_pct, taxable_amount=tax.taxable,
            cgst_amount=tax.cgst, sgst_amount=tax.sgst, igst_amount=tax.igst, total_amount=tax.total))
    order.status, order.updated_by = "INVOICED", user.id
    audit(db, user.id, "INVOICE_CREATED", "invoice", invoice.id,
          new={"number": number, "order": order.order_number, "total": invoice.total_amount})
    db.flush()
    db.expire(invoice, ["items"])
    return invoice


def allocated_amount(db: Session, invoice_id: int) -> Decimal:
    return db.scalar(select(func.coalesce(func.sum(PaymentAllocation.amount), 0))
                     .where(PaymentAllocation.invoice_id == invoice_id))


def credited_amount(db: Session, invoice_id: int) -> Decimal:
    return db.scalar(select(func.coalesce(func.sum(CreditNote.total_amount), 0))
                     .where(CreditNote.invoice_id == invoice_id))


def outstanding_amount(db: Session, invoice: Invoice) -> Decimal:
    """Outstanding = invoice total - allocated payments - credit notes (cancelled invoices owe nothing)."""
    if invoice.status == "CANCELLED":
        return ZERO
    return invoice.total_amount - allocated_amount(db, invoice.id) - credited_amount(db, invoice.id)


def cancel_invoice(db: Session, *, user: User, invoice_id: int, reason: str) -> Invoice:
    """Allowed only before anything depends on the invoice. Otherwise issue a credit note."""
    invoice = get_or_404(db, Invoice, invoice_id)
    order = lock_row(db, SalesOrder, invoice.order_id, "Order")
    invoice = lock_row(db, Invoice, invoice_id)
    if invoice.status == "CANCELLED":
        raise Conflict("Invoice is already cancelled")
    if db.scalar(select(Dispatch.id).where(Dispatch.invoice_id == invoice.id).limit(1)):
        raise Conflict("Goods have been dispatched against this invoice; use a credit note")
    if allocated_amount(db, invoice.id) or credited_amount(db, invoice.id):
        raise Conflict("Payments or credit notes exist against this invoice; it cannot be cancelled")
    invoice.status, invoice.cancelled_at, invoice.cancel_reason = "CANCELLED", func.now(), reason
    invoice.updated_by = user.id
    order.status, order.updated_by = "APPROVED", user.id
    audit(db, user.id, "INVOICE_CANCELLED", "invoice", invoice.id, {"status": "POSTED"},
          {"status": "CANCELLED", "reason": reason})
    db.flush()
    db.refresh(invoice, ["cancelled_at"])
    return invoice


def create_credit_note(db: Session, *, user: User, invoice_id: int, invoice_item_id: int, quantity: Decimal,
                       restock: bool, reason: str) -> CreditNote:
    """Sales return of dispatched goods. restock=False when the returned goods are unsaleable."""
    invoice = lock_row(db, Invoice, invoice_id)
    if invoice.status != "POSTED":
        raise Conflict("Credit notes can only be raised against posted invoices")
    line = get_or_404(db, InvoiceItem, invoice_item_id, "Invoice line")
    if line.invoice_id != invoice.id:
        raise BusinessError("That line does not belong to this invoice")
    item = db.get(Item, line.product_id)
    quantity = to_base(db, item, quantity, item.base_uom)
    order_line = db.get(SalesOrderItem, line.order_item_id, populate_existing=True)
    prior = db.execute(select(func.coalesce(func.sum(CreditNote.quantity), 0),
                              func.coalesce(func.sum(CreditNote.taxable_amount), 0))
                       .where(CreditNote.invoice_item_id == line.id)).one()
    returnable = order_line.dispatched_qty - prior[0]
    if quantity <= 0 or quantity > returnable:
        raise BusinessError(f"Only {plain(returnable)} dispatched units can be returned")
    # Returning the last units of a line takes the exact remainder, so rounding never over-credits.
    taxable = line.taxable_amount - prior[1] if prior[0] + quantity == line.quantity else money(quantity * line.rate)
    tax = compute_tax(taxable, line.gst_rate_pct, invoice.is_interstate)
    due = outstanding_amount(db, invoice)
    if tax.total > due:
        raise BusinessError(f"Credit of {tax.total} exceeds the outstanding {due}; "
                            "refunds of money already received are not supported")
    today = today_ist()
    number, fy = next_number(db, "CN", today)
    note = CreditNote(credit_note_number=number, financial_year=fy, note_date=today, invoice_id=invoice.id,
                      invoice_item_id=line.id, quantity=quantity, restocked=restock, reason=reason,
                      taxable_amount=tax.taxable, cgst_amount=tax.cgst, sgst_amount=tax.sgst,
                      igst_amount=tax.igst, total_amount=tax.total, cost_amount=ZERO, created_by=user.id)
    db.add(note)
    db.flush()
    if restock:
        cost_qty = db.execute(select(func.sum(DispatchItem.cost_amount), func.sum(DispatchItem.quantity))
                              .where(DispatchItem.invoice_item_id == line.id)).one()
        unit_cost = rate(cost_qty[0] / cost_qty[1])
        note.cost_amount = money(quantity * unit_cost)
        stock.post_movement(db, item_id=line.product_id, movement_type="SALES_RETURN", quantity=quantity,
                            total_value=note.cost_amount, source_type="CREDIT_NOTE", source_id=note.id,
                            source_line_id=line.id, source_number=number, movement_date=today, user_id=user.id)
    audit(db, user.id, "CREDIT_NOTE_CREATED", "credit_note", note.id,
          new={"number": number, "invoice": invoice.invoice_number, "quantity": quantity,
               "total": tax.total, "restocked": restock, "reason": reason})
    db.flush()
    return note
