from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import BusinessError, Conflict, InsufficientStock
from app.models import Dispatch, DispatchItem, Invoice, SalesOrder, SalesOrderItem, User
from app.services import stock
from app.services.common import audit, check_not_future, get_or_404, lock_row, next_number
from app.services.units import to_base
from app.utils.decimals import ZERO, money, plain


def post_dispatch(db: Session, *, user: User, invoice_id: int, dispatch_date: date,
                  lines: list[dict] | None = None, vehicle_number: str | None = None,
                  client_request_id: str | None = None) -> Dispatch:
    """Dispatch all remaining quantities, or the given {invoice_item_id, quantity} lines (partial)."""
    invoice = get_or_404(db, Invoice, invoice_id)
    order = lock_row(db, SalesOrder, invoice.order_id, "Order")  # serialises dispatches of one order
    invoice = lock_row(db, Invoice, invoice_id)
    if client_request_id:
        existing = db.scalar(select(Dispatch).where(Dispatch.client_request_id == client_request_id))
        if existing:
            if existing.invoice_id != invoice.id:
                raise Conflict("This request identifier was used for another invoice")
            return existing
    if invoice.status != "POSTED":
        raise Conflict("A cancelled invoice cannot be dispatched")
    check_not_future(dispatch_date, "Dispatch date")
    if dispatch_date < invoice.invoice_date:
        raise BusinessError("Dispatch cannot be dated before the invoice")

    invoice_lines = {line.id: line for line in invoice.items}
    order_lines = {line.id: line for line in db.scalars(
        select(SalesOrderItem).where(SalesOrderItem.order_id == order.id)
        .execution_options(populate_existing=True))}
    remaining = {lid: order_lines[l.order_item_id].quantity - order_lines[l.order_item_id].dispatched_qty
                 for lid, l in invoice_lines.items()}
    if all(value == 0 for value in remaining.values()):
        raise Conflict("This invoice has already been fully dispatched")
    if lines is None:
        lines = [{"invoice_item_id": lid, "quantity": value} for lid, value in remaining.items() if value > 0]
    if not lines or len({l["invoice_item_id"] for l in lines}) != len(lines):
        raise BusinessError("Provide each invoice line at most once, and at least one")

    items = stock.lock_items(db, [line.product_id for line in invoice_lines.values()])
    number, _ = next_number(db, "DSP", dispatch_date)
    dispatch = Dispatch(dispatch_number=number, invoice_id=invoice.id, dispatch_date=dispatch_date,
                        vehicle_number=vehicle_number, client_request_id=client_request_id, created_by=user.id)
    db.add(dispatch)
    db.flush()
    for entry in lines:
        line = invoice_lines.get(entry["invoice_item_id"])
        if line is None:
            raise BusinessError("That line does not belong to this invoice")
        item = items[line.product_id]
        quantity: Decimal = to_base(db, item, entry["quantity"], item.base_uom)
        if quantity <= 0 or quantity > remaining[line.id]:
            raise BusinessError(f"{item.name}: only {plain(remaining[line.id])} remain to be dispatched")
        if quantity > item.qty_on_hand:
            raise InsufficientStock(f"Insufficient stock of {item.name}: available {plain(item.qty_on_hand)}, "
                                    f"required {plain(quantity)}")
        unit_cost = item.avg_cost
        row = DispatchItem(dispatch_id=dispatch.id, invoice_item_id=line.id, product_id=item.id, quantity=quantity,
                           unit_cost=money(unit_cost), cost_amount=money(quantity * unit_cost))
        db.add(row)
        db.flush()
        stock.post_movement(db, item_id=item.id, movement_type="SALES_DISPATCH", quantity=-quantity,
                            source_type="DISPATCH", source_id=dispatch.id, source_line_id=row.id,
                            source_number=number, movement_date=dispatch_date, user_id=user.id)
        order_lines[line.order_item_id].dispatched_qty += quantity

    complete = all(l.dispatched_qty >= l.quantity for l in order_lines.values())
    before = order.status
    order.status, order.updated_by = "DISPATCHED" if complete else "PARTIALLY_DISPATCHED", user.id
    audit(db, user.id, "DISPATCH", "dispatch", dispatch.id, {"order_status": before},
          {"number": number, "invoice": invoice.invoice_number, "order_status": order.status,
           "lines": [{"invoice_item_id": l["invoice_item_id"], "quantity": l["quantity"]} for l in lines]})
    db.flush()
    db.expire(dispatch, ["items"])
    return dispatch
