"""The single place where stock changes. Nothing else writes balances or ledger rows.

Valuation is perpetual weighted average:
  receipt:  value += qty * incoming rate;  average = value / quantity
  issue:    value -= qty * current average; average is unchanged
"""
from datetime import date
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import BusinessError, InsufficientStock, NotFound
from app.models import Item, StockAdjustment, StockMovement
from app.services.common import audit, check_not_future, next_number
from app.utils.decimals import ZERO, plain, qty, rate

INBOUND_ONLY = {"PURCHASE_RECEIPT", "PRODUCTION_OUTPUT", "SALES_RETURN"}
OUTBOUND_ONLY = {"PRODUCTION_ISSUE", "SALES_DISPATCH", "PURCHASE_RETURN", "DAMAGED_STOCK"}


def lock_items(db: Session, item_ids) -> dict[int, Item]:
    """Lock item rows in id order (a fixed order avoids deadlocks between transactions)."""
    ids = sorted(set(item_ids))
    rows = db.scalars(select(Item).where(Item.id.in_(ids)).order_by(Item.id)
                      .with_for_update().execution_options(populate_existing=True)).all()
    if len(rows) != len(ids):
        raise NotFound("One or more items do not exist")
    return {row.id: row for row in rows}


def post_movement(db: Session, *, item_id: int, movement_type: str, quantity: Decimal, source_type: str,
                  source_id: int, source_line_id: int, source_number: str, movement_date: date,
                  user_id: int, unit_cost: Decimal | None = None, total_value: Decimal | None = None,
                  batch_number: str | None = None) -> StockMovement:
    """Write one ledger row and update the cached balance atomically.

    quantity is signed. For receipts pass unit_cost (or total_value); issues are always
    valued at the current weighted-average rate.
    """
    quantity = qty(quantity)
    if quantity == 0:
        raise BusinessError("Stock movement quantity cannot be zero")
    if (movement_type in INBOUND_ONLY and quantity < 0) or (movement_type in OUTBOUND_ONLY and quantity > 0):
        raise BusinessError(f"Wrong quantity direction for {movement_type}")
    check_not_future(movement_date, "Transaction date")

    item = lock_items(db, [item_id])[item_id]
    latest = db.scalar(select(func.max(StockMovement.movement_date)).where(StockMovement.item_id == item_id))
    if latest and movement_date < latest:
        raise BusinessError(
            f"{item.name}: cannot post dated {movement_date}, a later movement exists on {latest}. "
            "Back-dating would corrupt the running balance and average cost.")

    new_qty = item.qty_on_hand + quantity
    if new_qty < 0:
        raise InsufficientStock(
            f"Insufficient stock of {item.name}: available {plain(item.qty_on_hand)} {item.base_uom}, "
            f"required {plain(-quantity)} {item.base_uom}",
            [{"item_id": item.id, "item": item.name, "available": str(item.qty_on_hand),
              "required": str(-quantity), "shortage": str(-new_qty)}])

    if quantity > 0:
        if total_value is None:
            if unit_cost is None:
                raise BusinessError("A receipt needs a unit cost")
            total_value = quantity * unit_cost
        value = rate(total_value)
        cost = rate(value / quantity)
        new_value = item.stock_value + value
        new_avg = rate(new_value / new_qty)
    else:
        cost = item.avg_cost
        # Emptying the item removes the whole remaining value so no rounding residue stays behind.
        value = -item.stock_value if new_qty == 0 else -min(rate(-quantity * cost), item.stock_value)
        new_value = item.stock_value + value
        new_avg = item.avg_cost

    item.qty_on_hand, item.stock_value, item.avg_cost = new_qty, new_value, new_avg
    movement = StockMovement(
        item_id=item.id, movement_type=movement_type, quantity=quantity, uom=item.base_uom,
        unit_cost=cost, value=value, balance_after=new_qty, avg_cost_after=new_avg,
        source_type=source_type, source_id=source_id, source_line_id=source_line_id,
        source_number=source_number, batch_number=batch_number, movement_date=movement_date,
        created_by=user_id)
    db.add(movement)
    db.flush()
    return movement


def post_adjustment(db: Session, *, user_id: int, item_id: int, kind: str, quantity: Decimal,
                    reason: str, on: date, unit_cost: Decimal | None = None) -> StockAdjustment:
    """Opening stock, count corrections and damaged stock, each with its own source document."""
    item = lock_items(db, [item_id])[item_id]
    quantity = qty(quantity)
    if kind == "DAMAGED" and quantity > 0:
        quantity = -quantity
    if kind == "OPENING":
        if quantity <= 0:
            raise BusinessError("Opening stock must be positive")
        if db.scalar(select(StockMovement.id).where(StockMovement.item_id == item_id).limit(1)):
            raise BusinessError(f"{item.name} already has stock history; use an adjustment instead")
    if quantity > 0 and unit_cost is None:
        unit_cost = item.avg_cost
    number, _ = next_number(db, "ADJ", on)
    doc = StockAdjustment(adjustment_number=number, kind=kind, item_id=item_id, quantity=quantity,
                          unit_cost=unit_cost if quantity > 0 else item.avg_cost, reason=reason,
                          adjustment_date=on, created_by=user_id)
    db.add(doc)
    db.flush()
    before = item.qty_on_hand
    post_movement(db, item_id=item_id,
                  movement_type="DAMAGED_STOCK" if kind == "DAMAGED" else "STOCK_ADJUSTMENT",
                  quantity=quantity, source_type="OPENING_STOCK" if kind == "OPENING" else "STOCK_ADJUSTMENT",
                  source_id=doc.id, source_line_id=doc.id, source_number=number, movement_date=on,
                  user_id=user_id, unit_cost=unit_cost)
    audit(db, user_id, "STOCK_ADJUSTMENT", "stock_adjustment", doc.id,
          old={"qty_on_hand": before}, new={"kind": kind, "item": item.code, "quantity": quantity,
                                            "reason": reason, "qty_on_hand": item.qty_on_hand})
    return doc


def reconcile(db: Session) -> list[dict]:
    """Compare cached balances with the ledger. An empty list means they agree."""
    totals = {row.item_id: (row.q, row.v) for row in db.execute(
        select(StockMovement.item_id, func.sum(StockMovement.quantity).label("q"),
               func.sum(StockMovement.value).label("v")).group_by(StockMovement.item_id))}
    problems = []
    for item in db.scalars(select(Item).order_by(Item.id)):
        ledger_qty, ledger_value = totals.get(item.id, (ZERO, ZERO))
        if ledger_qty != item.qty_on_hand or ledger_value != item.stock_value:
            problems.append({"item": item.code, "cached_qty": str(item.qty_on_hand), "ledger_qty": str(ledger_qty),
                             "cached_value": str(item.stock_value), "ledger_value": str(ledger_value)})
    return problems
