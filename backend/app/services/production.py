"""BOM-based production: planned consumption, actuals, variance, stock posting and costing.

Costing rule: every input actually taken from stock (including damaged pieces) is costed at the
weighted-average rate at the time of issue. Labour, gas/power and other overheads are charged
directly to the run that incurred them. The whole run cost is absorbed by the good packets.
"""
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import BusinessError, InsufficientStock
from app.models import (BomHeader, BomItem, Item, MaterialIssue, OverheadEntry, ProductionOutput, ProductionRun,
                        ProductionWastage)
from app.services import stock
from app.services.common import audit, check_not_future, get_or_404, next_number
from app.services.units import to_base
from app.utils.decimals import ZERO, money, plain, qty, rate


def variance_pct(actual: Decimal, planned: Decimal) -> Decimal | None:
    """((actual - planned) / planned) * 100, unrounded. None when nothing was planned."""
    if planned == 0:
        return None
    return (actual - planned) / planned * 100


def exceeds_tolerance(variance: Decimal | None, tolerance: Decimal) -> bool:
    """Both directions are flagged. Exactly at tolerance is acceptable."""
    return True if variance is None else abs(variance) > tolerance


def planned_quantity(bom_quantity: Decimal, batch_size: Decimal, standard_batch: Decimal) -> Decimal:
    return qty(bom_quantity * batch_size / standard_batch)


def expected_output_for(batch_size: Decimal, yield_pct: Decimal) -> Decimal:
    return qty(batch_size * yield_pct / 100)


def active_bom(db: Session, product_id: int, on: date) -> BomHeader:
    bom = db.scalar(select(BomHeader).where(BomHeader.product_id == product_id, BomHeader.is_active))
    if bom is None:
        raise BusinessError("This product has no active BOM")
    if bom.effective_from > on:
        raise BusinessError(f"BOM version {bom.version} is effective from {bom.effective_from}")
    return bom


def plan_run(db: Session, product_id: int, batch_size: Decimal, on: date) -> dict:
    if batch_size <= 0:
        raise BusinessError("Batch size must be positive")
    bom = active_bom(db, product_id, on)
    lines = []
    for line in bom.items:
        planned = planned_quantity(line.quantity, batch_size, bom.batch_output_qty)
        lines.append({
            "item_id": line.item_id, "item": line.item.name, "item_type": line.item.item_type,
            "uom": line.item.base_uom, "planned_qty": planned, "available_qty": line.item.qty_on_hand,
            "shortage_qty": max(planned - line.item.qty_on_hand, ZERO), "one_per_output": line.one_per_output,
            "standard_rate": line.standard_rate, "average_rate": line.item.avg_cost})
    return {"bom_id": bom.id, "bom_version": bom.version, "batch_size": batch_size,
            "expected_output": expected_output_for(batch_size, bom.expected_yield_pct),
            "tolerance_pct": get_settings().variance_tolerance_pct, "lines": lines}


def post_run(db: Session, *, user_id: int, product_id: int, batch_size: Decimal, production_date: date,
             good_output: Decimal, consumption: list[dict], labour_cost: Decimal = ZERO,
             utility_cost: Decimal = ZERO, other_cost: Decimal = ZERO, notes: str | None = None,
             client_request_id: str | None = None) -> ProductionRun:
    """consumption: {item_id, actual_qty, damaged_qty, uom}. Everything posts or nothing does."""
    if client_request_id:
        existing = db.scalar(select(ProductionRun).where(ProductionRun.client_request_id == client_request_id))
        if existing:
            return existing
    check_not_future(production_date, "Production date")
    if min(labour_cost, utility_cost, other_cost) < 0:
        raise BusinessError("Overhead amounts cannot be negative")
    product = get_or_404(db, Item, product_id, "Product")
    if product.item_type != "FINISHED":
        raise BusinessError("Only finished products can be produced")
    if batch_size <= 0:
        raise BusinessError("Batch size must be positive")
    bom = active_bom(db, product_id, production_date)
    good_output = to_base(db, product, good_output, product.base_uom)
    if good_output <= 0:
        raise BusinessError("Actual good output must be positive")

    entries = {entry["item_id"]: entry for entry in consumption}
    if len(entries) != len(consumption):
        raise BusinessError("Each material may appear only once")
    bom_lines = {line.item_id: line for line in bom.items}
    missing = [line.item.name for item_id, line in bom_lines.items() if item_id not in entries]
    if missing:
        raise BusinessError(f"Actual consumption is missing for: {', '.join(missing)}")

    items = stock.lock_items(db, [*entries, product_id])
    prepared, shortages = [], []
    for item_id, entry in sorted(entries.items()):
        item = items[item_id]
        if item.item_type == "FINISHED":
            raise BusinessError("Finished goods cannot be issued to production")
        uom = entry.get("uom") or item.base_uom
        actual = to_base(db, item, entry["actual_qty"], uom)
        damaged = to_base(db, item, entry.get("damaged_qty") or ZERO, uom)
        if actual < 0 or damaged < 0:
            raise BusinessError("Consumption quantities cannot be negative")
        line = bom_lines.get(item_id)
        if line and line.one_per_output and actual < good_output:
            raise BusinessError(f"{item.name}: at least {plain(good_output)} are needed for "
                                f"{plain(good_output)} good units (damaged ones are entered separately)")
        total = actual + damaged
        if total > item.qty_on_hand:
            shortages.append({"item_id": item_id, "item": item.name, "required": str(total),
                              "available": str(item.qty_on_hand), "shortage": str(total - item.qty_on_hand)})
        planned = planned_quantity(line.quantity, batch_size, bom.batch_output_qty) if line else ZERO
        prepared.append((item, planned, actual, damaged))
    if shortages:
        names = ", ".join(f"{s['item']} (short by {plain(Decimal(s['shortage']))})" for s in shortages)
        raise InsufficientStock(f"Insufficient stock for production: {names}", shortages)

    tolerance = get_settings().variance_tolerance_pct
    expected = expected_output_for(batch_size, bom.expected_yield_pct)
    number, _ = next_number(db, "PRD", production_date)
    run = ProductionRun(
        run_number=number, product_id=product_id, bom_id=bom.id, batch_size=batch_size, expected_output=expected,
        production_date=production_date, supervisor_id=user_id, tolerance_pct=tolerance, material_cost=ZERO,
        packaging_cost=ZERO, labour_cost=money(labour_cost), utility_cost=money(utility_cost),
        other_cost=money(other_cost), total_cost=ZERO, cost_per_unit=ZERO, notes=notes,
        client_request_id=client_request_id, created_by=user_id)
    db.add(run)
    db.flush()

    for item, planned, actual, damaged in prepared:
        unit_cost = item.avg_cost  # rate at the time of issue
        total = actual + damaged
        cost = money(total * unit_cost)
        variance = variance_pct(total, planned)
        issue = MaterialIssue(run_id=run.id, item_id=item.id, planned_qty=planned, actual_qty=actual,
                              damaged_qty=damaged, unit_cost=unit_cost, cost=cost,
                              variance_pct=None if variance is None else money(variance),
                              flagged=exceeds_tolerance(variance, tolerance) if total or planned else False)
        db.add(issue)
        db.flush()
        for movement_type, amount in (("PRODUCTION_ISSUE", actual), ("DAMAGED_STOCK", damaged)):
            if amount:
                stock.post_movement(db, item_id=item.id, movement_type=movement_type, quantity=-amount,
                                    source_type="PRODUCTION_RUN", source_id=run.id, source_line_id=issue.id,
                                    source_number=number, movement_date=production_date, user_id=user_id,
                                    batch_number=number)
        if damaged:
            db.add(ProductionWastage(
                run_id=run.id, item_id=item.id, quantity=damaged,
                wastage_type="DAMAGED_PACKAGING" if item.item_type == "PACKAGING" else "DAMAGED_MATERIAL"))
        if item.item_type == "PACKAGING":
            run.packaging_cost += cost
        else:
            run.material_cost += cost

    run.total_cost = (run.material_cost + run.packaging_cost + run.labour_cost
                      + run.utility_cost + run.other_cost)
    run.cost_per_unit = rate(run.total_cost / good_output)

    yield_variance = variance_pct(good_output, expected)
    output = ProductionOutput(run_id=run.id, good_qty=good_output, yield_variance_pct=money(yield_variance),
                              flagged=exceeds_tolerance(yield_variance, tolerance), batch_number=number)
    db.add(output)
    db.flush()
    stock.post_movement(db, item_id=product_id, movement_type="PRODUCTION_OUTPUT", quantity=good_output,
                        total_value=run.total_cost, source_type="PRODUCTION_RUN", source_id=run.id,
                        source_line_id=output.id, source_number=number, movement_date=production_date,
                        user_id=user_id, batch_number=number)
    if good_output < expected:
        db.add(ProductionWastage(run_id=run.id, item_id=product_id, quantity=expected - good_output,
                                 wastage_type="YIELD_LOSS"))
    for category, label, amount in (("LABOUR", "Direct labour", run.labour_cost),
                                    ("UTILITIES", "Gas and power", run.utility_cost),
                                    ("OTHER", "Other overheads", run.other_cost)):
        if amount:
            db.add(OverheadEntry(run_id=run.id, category=category, description=label, amount=amount,
                                 entry_date=production_date, created_by=user_id))

    audit(db, user_id, "PRODUCTION_POSTED", "production_run", run.id,
          new={"number": number, "product": product.code, "batch_size": batch_size, "good_output": good_output,
               "total_cost": run.total_cost, "yield_variance_pct": output.yield_variance_pct,
               "consumption": [{"item": i.code, "planned": p, "actual": a, "damaged": d}
                               for i, p, a, d in prepared]})
    db.flush()
    db.expire(run, ["issues", "output", "wastage"])
    return run


def create_bom(db: Session, *, user_id: int, product_id: int, batch_output_qty: Decimal,
               expected_yield_pct: Decimal, effective_from: date, lines: list[dict]) -> BomHeader:
    """BOMs are versioned and never edited in place, so old runs keep the recipe they used."""
    product = get_or_404(db, Item, product_id, "Product")
    if product.item_type != "FINISHED":
        raise BusinessError("BOMs can only be defined for finished products")
    stock.lock_items(db, [product_id])
    if not lines or len({line["item_id"] for line in lines}) != len(lines):
        raise BusinessError("A BOM needs at least one line and each material only once")
    previous = db.scalars(select(BomHeader).where(BomHeader.product_id == product_id)
                          .order_by(BomHeader.version.desc())).all()
    for old in previous:
        old.is_active = False
    db.flush()
    bom = BomHeader(product_id=product_id, version=previous[0].version + 1 if previous else 1,
                    batch_output_qty=batch_output_qty, expected_yield_pct=expected_yield_pct,
                    effective_from=effective_from, is_active=True, created_by=user_id)
    db.add(bom)
    db.flush()
    for line in lines:
        item = get_or_404(db, Item, line["item_id"], "Material")
        if item.item_type == "FINISHED":
            raise BusinessError("A finished product cannot be a BOM material")
        db.add(BomItem(bom_id=bom.id, item_id=item.id,
                       quantity=to_base(db, item, line["quantity"], line.get("uom")),
                       standard_rate=line["standard_rate"], one_per_output=line.get("one_per_output", False)))
    audit(db, user_id, "BOM_CREATED", "bom", bom.id, new={"product": product.code, "version": bom.version})
    db.flush()
    db.expire(bom, ["items"])
    return bom
