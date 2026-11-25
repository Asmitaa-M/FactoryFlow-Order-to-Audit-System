"""Stock, purchases, BOMs and production."""
from datetime import date

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import ADMIN, AUDITOR, OWNER, PRODUCTION, ok, require
from app.api.serializers import columns, history, run_summary
from app.core.database import get_db
from app.models import (BomHeader, Item, OverheadEntry, ProductionRun, Purchase, PurchaseReturn, StockAdjustment,
                        StockMovement, User)
from app.schemas.inputs import AdjustmentIn, BomIn, PlanIn, ProductionIn, PurchaseIn, PurchaseReturnIn
from app.services import production, purchasing, stock
from app.services.common import get_or_404
from app.services.orders import reserved_quantity
from app.utils.dates import today_ist
from app.utils.decimals import money

router = APIRouter()
VIEWERS = (ADMIN, PRODUCTION, AUDITOR, OWNER)


@router.get("/stock", tags=["Stock"])
def balances(db: Session = Depends(get_db), _: User = Depends(require(*VIEWERS))):
    result = []
    for item in db.scalars(select(Item).order_by(Item.item_type, Item.name)):
        reserved = reserved_quantity(db, item.id) if item.item_type == "FINISHED" else 0
        result.append({**columns(item), "stock_value": money(item.stock_value), "reserved": reserved,
                       "available": item.qty_on_hand - reserved,
                       "low_stock": item.qty_on_hand <= item.reorder_level and item.reorder_level > 0})
    return ok(result)


@router.get("/stock/movements", tags=["Stock"])
def movements(item_id: int | None = None, date_from: date | None = None, date_to: date | None = None,
              limit: int = 500, db: Session = Depends(get_db), _: User = Depends(require(*VIEWERS))):
    stmt = select(StockMovement, User.full_name).join(User, User.id == StockMovement.created_by)
    if item_id:
        stmt = stmt.where(StockMovement.item_id == item_id)
    if date_from:
        stmt = stmt.where(StockMovement.movement_date >= date_from)
    if date_to:
        stmt = stmt.where(StockMovement.movement_date <= date_to)
    stmt = stmt.order_by(StockMovement.id.desc()).limit(min(max(limit, 1), 2000))
    return ok([{**columns(m), "item": m.item.name, "user": name} for m, name in db.execute(stmt)])


@router.get("/stock/adjustments", tags=["Stock"])
def adjustments(db: Session = Depends(get_db), _: User = Depends(require(*VIEWERS))):
    stmt = select(StockAdjustment).order_by(StockAdjustment.id.desc())
    return ok([{**columns(a), "item": a.item.name} for a in db.scalars(stmt)])


@router.post("/stock/adjustments", tags=["Stock"])
def adjust(body: AdjustmentIn, db: Session = Depends(get_db), user: User = Depends(require(ADMIN))):
    doc = stock.post_adjustment(db, user_id=user.id, on=today_ist(), **body.model_dump())
    db.commit()
    return ok({"id": doc.id, "adjustment_number": doc.adjustment_number}, 201)


@router.get("/stock/reconciliation", tags=["Stock"])
def reconciliation(db: Session = Depends(get_db), _: User = Depends(require(*VIEWERS))):
    problems = stock.reconcile(db)
    return ok({"reconciled": not problems, "differences": problems})


def _purchase(p: Purchase) -> dict:
    return {**columns(p, ("client_request_id",)), "supplier": p.supplier.name,
            "items": [{**columns(i), "item": i.item.name, "base_uom": i.item.base_uom} for i in p.items]}


@router.get("/purchases", tags=["Purchases"])
def purchases(db: Session = Depends(get_db), _: User = Depends(require(*VIEWERS))):
    stmt = select(Purchase).options(selectinload(Purchase.items)).order_by(Purchase.id.desc()).limit(500)
    return ok([_purchase(p) for p in db.scalars(stmt)])


@router.post("/purchases", tags=["Purchases"])
def create_purchase(body: PurchaseIn, db: Session = Depends(get_db),
                    user: User = Depends(require(ADMIN, PRODUCTION))):
    purchase = purchasing.post_purchase(db, user_id=user.id, **body.model_dump())
    db.commit()
    return ok(_purchase(purchase), 201)


@router.get("/purchases/{purchase_id}", tags=["Purchases"])
def purchase_detail(purchase_id: int, db: Session = Depends(get_db), _: User = Depends(require(*VIEWERS))):
    purchase = get_or_404(db, Purchase, purchase_id)
    returns = db.scalars(select(PurchaseReturn).where(
        PurchaseReturn.purchase_item_id.in_([i.id for i in purchase.items])))
    return ok({**_purchase(purchase), "returns": [columns(r) for r in returns],
               "history": history(db, ("purchase", purchase.id))})


@router.post("/purchase-returns", tags=["Purchases"])
def purchase_return(body: PurchaseReturnIn, db: Session = Depends(get_db), user: User = Depends(require(ADMIN))):
    doc = purchasing.post_purchase_return(db, user_id=user.id, on=today_ist(), **body.model_dump())
    db.commit()
    return ok({"id": doc.id, "return_number": doc.return_number}, 201)


def _bom(db: Session, bom: BomHeader) -> dict:
    product = db.get(Item, bom.product_id)
    lines = [{**columns(l), "item": l.item.name, "uom": l.item.base_uom, "item_type": l.item.item_type,
              "standard_cost": money(l.quantity * l.standard_rate)} for l in bom.items]
    total = sum(l["standard_cost"] for l in lines)
    return {**columns(bom), "product": product.name, "items": lines, "standard_material_cost": total,
            "expected_output": production.expected_output_for(bom.batch_output_qty, bom.expected_yield_pct)}


@router.get("/boms", tags=["Production"])
def boms(db: Session = Depends(get_db), _: User = Depends(require(*VIEWERS))):
    stmt = select(BomHeader).order_by(BomHeader.product_id, BomHeader.version.desc())
    return ok([_bom(db, b) for b in db.scalars(stmt)])


@router.post("/boms", tags=["Production"])
def create_bom(body: BomIn, db: Session = Depends(get_db), user: User = Depends(require(ADMIN))):
    data = body.model_dump()
    bom = production.create_bom(db, user_id=user.id, **data)
    db.commit()
    return ok(_bom(db, bom), 201)


@router.post("/production/plan", tags=["Production"])
def plan(body: PlanIn, db: Session = Depends(get_db), _: User = Depends(require(PRODUCTION, ADMIN))):
    return ok(production.plan_run(db, body.product_id, body.batch_size, body.production_date))


@router.get("/production-runs", tags=["Production"])
def runs(db: Session = Depends(get_db), _: User = Depends(require(*VIEWERS))):
    stmt = select(ProductionRun).order_by(ProductionRun.id.desc()).limit(500)
    return ok([run_summary(r) for r in db.scalars(stmt)])


def _run_detail(db: Session, run: ProductionRun) -> dict:
    supervisor = db.get(User, run.supervisor_id)
    bom = db.get(BomHeader, run.bom_id)
    return {**columns(run, ("client_request_id",)), **run_summary(run), "supervisor": supervisor.full_name,
            "bom_version": bom.version, "batch_number": run.output.batch_number,
            "issues": [{**columns(i), "item": i.item.name, "uom": i.item.base_uom,
                        "item_type": i.item.item_type} for i in run.issues],
            "wastage": [{**columns(w), "item": w.item.name, "uom": w.item.base_uom} for w in run.wastage],
            "overheads": [columns(o) for o in db.scalars(
                select(OverheadEntry).where(OverheadEntry.run_id == run.id).order_by(OverheadEntry.id))],
            "movements": [{**columns(m), "item": m.item.name} for m in db.scalars(
                select(StockMovement).where(StockMovement.source_type == "PRODUCTION_RUN",
                                            StockMovement.source_id == run.id).order_by(StockMovement.id))],
            "history": history(db, ("production_run", run.id))}


@router.get("/production-runs/{run_id}", tags=["Production"])
def run_detail(run_id: int, db: Session = Depends(get_db), _: User = Depends(require(*VIEWERS))):
    return ok(_run_detail(db, get_or_404(db, ProductionRun, run_id, "Production run")))


@router.post("/production-runs", tags=["Production"])
def create_run(body: ProductionIn, db: Session = Depends(get_db), user: User = Depends(require(PRODUCTION))):
    run = production.post_run(db, user_id=user.id, **body.model_dump())
    db.commit()
    return ok(_run_detail(db, run), 201)
