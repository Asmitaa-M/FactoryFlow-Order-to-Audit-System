"""ORM objects to plain dicts."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AuditLog, User
from app.services.invoicing import allocated_amount, credited_amount, outstanding_amount


def row(obj, *fields: str) -> dict:
    return {name: getattr(obj, name) for name in fields}


def columns(obj, exclude: tuple[str, ...] = ()) -> dict:
    return {c.key: getattr(obj, c.key) for c in obj.__table__.columns if c.key not in exclude}


def history(db: Session, *entities: tuple[str, int]) -> list[dict]:
    entries = []
    for entity_type, entity_id in entities:
        stmt = (select(AuditLog, User.full_name).outerjoin(User, User.id == AuditLog.user_id)
                .where(AuditLog.entity_type == entity_type, AuditLog.entity_id == entity_id))
        entries += [{**columns(log), "user": name} for log, name in db.execute(stmt)]
    return sorted(entries, key=lambda e: e["id"])


def order_summary(o) -> dict:
    return {**row(o, "id", "order_number", "status", "order_date", "subtotal", "customer_id"),
            "customer": o.customer.name, "state": o.customer.state, "salesman": o.salesman.full_name}


def order_lines(o) -> list[dict]:
    return [{**row(l, "id", "product_id", "quantity", "rate", "amount", "dispatched_qty"),
             "product": l.product.name, "uom": l.product.base_uom} for l in o.items]


def invoice_summary(db: Session, i) -> dict:
    return {**row(i, "id", "invoice_number", "invoice_date", "due_date", "status", "customer_id", "customer_name",
                  "place_of_supply", "order_id", "taxable_amount", "cgst_amount", "sgst_amount", "igst_amount",
                  "total_amount"),
            "paid_amount": allocated_amount(db, i.id), "credited_amount": credited_amount(db, i.id),
            "outstanding": outstanding_amount(db, i)}


def run_summary(r) -> dict:
    return {**row(r, "id", "run_number", "production_date", "batch_size", "expected_output", "total_cost",
                  "cost_per_unit"),
            "product": r.product.name, "good_output": r.output.good_qty,
            "yield_variance_pct": r.output.yield_variance_pct, "yield_flagged": r.output.flagged,
            "flagged_materials": [i.item.name for i in r.issues if i.flagged]}
