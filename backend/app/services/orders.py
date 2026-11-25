"""Sales orders: capture, pricing, approval with stock reservation, rejection."""
from datetime import date
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import BusinessError, Conflict, Forbidden, InsufficientStock
from app.models import Customer, Item, ProductPrice, SalesOrder, SalesOrderItem, User
from app.models.sales import RESERVING_STATES
from app.services import stock
from app.services.common import audit, get_or_404, lock_row, next_number
from app.services.units import to_base
from app.utils.dates import today_ist
from app.utils.decimals import ZERO, money, plain


def price_for(db: Session, product_id: int, customer_type: str, on: date) -> Decimal:
    """Latest effective price: customer-type specific first, then the general list."""
    for type_filter in (ProductPrice.customer_type == customer_type, ProductPrice.customer_type.is_(None)):
        price = db.scalar(select(ProductPrice.price)
                          .where(ProductPrice.product_id == product_id, type_filter, ProductPrice.effective_from <= on)
                          .order_by(ProductPrice.effective_from.desc()).limit(1))
        if price is not None:
            return price
    raise BusinessError("No selling price is defined for this product")


def reserved_quantity(db: Session, product_id: int, exclude_order_id: int | None = None) -> Decimal:
    """Stock already promised to approved orders and not yet dispatched."""
    stmt = (select(func.coalesce(func.sum(SalesOrderItem.quantity - SalesOrderItem.dispatched_qty), 0))
            .join(SalesOrder, SalesOrder.id == SalesOrderItem.order_id)
            .where(SalesOrderItem.product_id == product_id, SalesOrder.status.in_(RESERVING_STATES)))
    if exclude_order_id:
        stmt = stmt.where(SalesOrder.id != exclude_order_id)
    return db.scalar(stmt)


def availability(db: Session, order: SalesOrder) -> list[dict]:
    rows = []
    for line in order.items:
        item = db.get(Item, line.product_id, populate_existing=True)
        reserved = reserved_quantity(db, line.product_id, exclude_order_id=order.id)
        available = max(item.qty_on_hand - reserved, ZERO)
        required = line.quantity - line.dispatched_qty
        rows.append({"product_id": line.product_id, "product": item.name, "uom": item.base_uom,
                     "on_hand": item.qty_on_hand, "reserved_by_others": reserved, "available": available,
                     "required": required, "shortage": max(required - available, ZERO)})
    return rows


def _build_lines(db: Session, customer: Customer, lines: list[dict], allow_price_override: bool) -> list[dict]:
    if not lines:
        raise BusinessError("An order needs at least one product")
    built, seen = [], set()
    for line in lines:
        item = get_or_404(db, Item, line["product_id"], "Product")
        if item.item_type != "FINISHED" or not item.is_active:
            raise BusinessError(f"{item.name} cannot be ordered")
        if item.id in seen:
            raise BusinessError("Each product may appear only once in an order")
        seen.add(item.id)
        quantity = to_base(db, item, line["quantity"], line.get("uom"))
        if quantity <= 0:
            raise BusinessError("Quantity must be positive")
        list_price = price_for(db, item.id, customer.customer_type, today_ist())
        price = list_price
        if line.get("rate") is not None:
            if allow_price_override:
                price = money(line["rate"])
            elif money(line["rate"]) != list_price:
                # The client saw an old price (e.g. captured offline): refuse rather than silently reprice.
                raise Conflict(f"The price of {item.name} is now {list_price}; please review the order")
        if price <= 0:
            raise BusinessError("Rate must be positive")
        built.append({"product_id": item.id, "quantity": quantity, "rate": price,
                      "amount": money(quantity * price)})
    return built


def _snapshot(order: SalesOrder) -> dict:
    return {"status": order.status, "subtotal": order.subtotal,
            "lines": [{"product_id": l.product_id, "quantity": l.quantity, "rate": l.rate} for l in order.items]}


def create_order(db: Session, *, user: User, customer_id: int, lines: list[dict], notes: str | None = None,
                 submit: bool = True, client_request_id: str | None = None) -> SalesOrder:
    if client_request_id:
        existing = db.scalar(select(SalesOrder).where(SalesOrder.client_request_id == client_request_id))
        if existing:
            if existing.created_by != user.id:
                raise Conflict("This request identifier is already in use")
            return existing  # a retried or re-synchronised request never creates a second order
    customer = get_or_404(db, Customer, customer_id)
    is_salesman = user.role.name == "SALESMAN"
    if is_salesman and customer.salesman_id != user.id:
        raise Forbidden("This customer is not assigned to you")
    if not customer.is_active:
        raise BusinessError("Customer is inactive")
    built = _build_lines(db, customer, lines, allow_price_override=not is_salesman)
    number, _ = next_number(db, "SO", today_ist())
    order = SalesOrder(order_number=number, customer_id=customer.id,
                       salesman_id=user.id if is_salesman else (customer.salesman_id or user.id),
                       status="SUBMITTED" if submit else "DRAFT", order_date=today_ist(),
                       subtotal=sum((b["amount"] for b in built), ZERO), notes=notes,
                       client_request_id=client_request_id, created_by=user.id,
                       items=[SalesOrderItem(**b) for b in built])
    db.add(order)
    db.flush()
    audit(db, user.id, "ORDER_CREATED", "sales_order", order.id, new=_snapshot(order))
    return order


def _check_owner(user: User, order: SalesOrder) -> None:
    if user.role.name == "SALESMAN" and order.salesman_id != user.id:
        raise Forbidden("This order belongs to another salesman")


def update_order(db: Session, *, user: User, order_id: int, version: int, lines: list[dict],
                 notes: str | None) -> SalesOrder:
    """Salesmen edit their own drafts; the admin adjusts quantities and prices of submitted orders."""
    order = lock_row(db, SalesOrder, order_id, "Order")
    _check_owner(user, order)
    required = "DRAFT" if user.role.name == "SALESMAN" else "SUBMITTED"
    if order.status != required:
        raise Conflict(f"Only {required} orders can be edited; this one is {order.status}")
    if order.version != version:
        raise Conflict("The order was changed by someone else; reload and try again")
    built = _build_lines(db, order.customer, lines, allow_price_override=user.role.name == "ADMIN")
    before = _snapshot(order)
    order.items.clear()
    db.flush()
    order.items.extend(SalesOrderItem(**b) for b in built)
    order.subtotal = sum((b["amount"] for b in built), ZERO)
    order.notes, order.version, order.updated_by = notes, order.version + 1, user.id
    db.flush()
    audit(db, user.id, "ORDER_MODIFIED", "sales_order", order.id, old=before, new=_snapshot(order))
    return order


def submit_order(db: Session, *, user: User, order_id: int) -> SalesOrder:
    order = lock_row(db, SalesOrder, order_id, "Order")
    _check_owner(user, order)
    if order.status != "DRAFT":
        raise Conflict(f"Only DRAFT orders can be submitted; this one is {order.status}")
    order.status, order.updated_by = "SUBMITTED", user.id
    audit(db, user.id, "ORDER_SUBMITTED", "sales_order", order.id, {"status": "DRAFT"}, {"status": "SUBMITTED"})
    return order


def approve_order(db: Session, *, user: User, order_id: int) -> SalesOrder:
    """Approve and reserve stock.

    The product rows are locked before reservations are summed, so two simultaneous approvals
    are serialised and cannot both claim the same packets.
    """
    order = lock_row(db, SalesOrder, order_id, "Order")
    if order.status != "SUBMITTED":
        raise Conflict(f"Only SUBMITTED orders can be approved; this one is {order.status}")
    stock.lock_items(db, [line.product_id for line in order.items])
    short = [row for row in availability(db, order) if row["shortage"] > 0]
    if short:
        text = "; ".join(f"{r['product']}: available {plain(r['available'])}, required {plain(r['required'])}, "
                         f"shortage {plain(r['shortage'])} {r['uom']}" for r in short)
        raise InsufficientStock(f"Insufficient stock. {text}",
                                [{k: str(v) for k, v in row.items()} for row in short])
    order.status, order.approved_by, order.approved_at, order.updated_by = "APPROVED", user.id, func.now(), user.id
    audit(db, user.id, "ORDER_APPROVED", "sales_order", order.id, {"status": "SUBMITTED"}, {"status": "APPROVED"})
    db.flush()
    db.refresh(order, ["approved_at"])
    return order


def reject_order(db: Session, *, user: User, order_id: int, reason: str) -> SalesOrder:
    order = lock_row(db, SalesOrder, order_id, "Order")
    if order.status not in ("SUBMITTED", "APPROVED"):
        raise Conflict(f"An order that is {order.status} cannot be rejected")
    before = order.status
    order.status, order.rejection_reason, order.updated_by = "REJECTED", reason, user.id
    audit(db, user.id, "ORDER_REJECTED", "sales_order", order.id, {"status": before},
          {"status": "REJECTED", "reason": reason})
    return order
