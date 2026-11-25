"""Helpers shared by all services: audit trail, row locks and document numbering."""
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.errors import BusinessError, NotFound
from app.models import AuditLog, DocumentSequence
from app.utils.dates import financial_year, today_ist


def jsonable(value):
    if isinstance(value, dict):
        return {k: jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [jsonable(v) for v in value]
    if isinstance(value, (Decimal, date, datetime)):
        return str(value)
    return value


def audit(db: Session, user_id: int | None, action: str, entity_type: str, entity_id: int | None,
          old: dict | None = None, new: dict | None = None) -> None:
    db.add(AuditLog(user_id=user_id, action=action, entity_type=entity_type, entity_id=entity_id,
                    old_values=jsonable(old), new_values=jsonable(new)))


def get_or_404(db: Session, model, key, label: str | None = None):
    row = db.get(model, key)
    if row is None:
        raise NotFound(f"{label or model.__name__} not found")
    return row


def lock_row(db: Session, model, key: int, label: str | None = None):
    """SELECT ... FOR UPDATE, then reload so the object reflects the locked row."""
    found = db.execute(select(model.id).where(model.id == key).with_for_update()).first()
    if found is None:
        raise NotFound(f"{label or model.__name__} not found")
    return db.get(model, key, populate_existing=True)


def next_number(db: Session, doc_type: str, on: date) -> tuple[str, str]:
    """Returns (document number, financial year). The counter row stays locked until commit,
    so numbers are unique and a rolled-back transaction leaves no gap."""
    fy = financial_year(on)
    stmt = insert(DocumentSequence).values(doc_type=doc_type, financial_year=fy, last_number=1)
    stmt = stmt.on_conflict_do_update(
        index_elements=["doc_type", "financial_year"],
        set_={"last_number": DocumentSequence.last_number + 1},
    ).returning(DocumentSequence.last_number)
    number = db.execute(stmt).scalar_one()
    return f"{doc_type}/{fy[2:]}/{number:04d}", fy


def check_not_future(day: date, label: str) -> None:
    if day > today_ist():
        raise BusinessError(f"{label} cannot be in the future")
