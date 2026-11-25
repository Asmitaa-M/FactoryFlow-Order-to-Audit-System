"""Orders, invoices, dispatches and payments."""
from fastapi import APIRouter, Depends, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import ADMIN, AUDITOR, OWNER, SALESMAN, ok, require
from app.api.serializers import columns, history, invoice_summary, order_lines, order_summary
from app.core.database import get_db
from app.core.errors import Conflict, Forbidden
from app.models import CreditNote, Dispatch, Invoice, Item, Payment, SalesOrder, User
from app.reports.pdf import invoice_pdf
from app.schemas.inputs import CreditNoteIn, DispatchIn, OrderIn, OrderUpdate, PaymentIn, Reason
from app.services import dispatching, invoicing, orders, payments
from app.services.common import get_or_404
from app.utils.decimals import plain

router = APIRouter()
READERS = (ADMIN, AUDITOR, OWNER)


def _order_detail(db: Session, order: SalesOrder, user: User) -> dict:
    data = {**order_summary(order), **columns(order, ("client_request_id",)), "items": order_lines(order),
            "tax_preview": invoicing.tax_preview(order), "customer_gstin": order.customer.gstin,
            "history": history(db, ("sales_order", order.id))}
    invoices = db.scalars(select(Invoice).where(Invoice.order_id == order.id).order_by(Invoice.id)).all()
    data["invoices"] = [{"id": i.id, "invoice_number": i.invoice_number, "status": i.status,
                         "total_amount": i.total_amount} for i in invoices]
    if user.role.name != SALESMAN and order.status in ("DRAFT", "SUBMITTED", "APPROVED", "INVOICED",
                                                        "PARTIALLY_DISPATCHED"):
        data["availability"] = orders.availability(db, order)
    return data


@router.get("/orders", tags=["Orders"])
def list_orders(status: str | None = None, db: Session = Depends(get_db),
                user: User = Depends(require(SALESMAN, *READERS))):
    stmt = select(SalesOrder).order_by(SalesOrder.id.desc()).limit(500)
    if user.role.name == SALESMAN:
        stmt = stmt.where(SalesOrder.salesman_id == user.id)
    if status:
        stmt = stmt.where(SalesOrder.status == status)
    return ok([order_summary(o) for o in db.scalars(stmt)])


@router.get("/orders/{order_id}", tags=["Orders"])
def order_detail(order_id: int, db: Session = Depends(get_db), user: User = Depends(require(SALESMAN, *READERS))):
    order = get_or_404(db, SalesOrder, order_id, "Order")
    if user.role.name == SALESMAN and order.salesman_id != user.id:
        raise Forbidden("This order belongs to another salesman")
    return ok(_order_detail(db, order, user))


def _respond(db: Session, order: SalesOrder, user: User, status: int = 200):
    db.commit()
    order = db.get(SalesOrder, order.id, populate_existing=True)
    db.expire(order, ["items"])
    return ok(_order_detail(db, order, user), status)


@router.post("/orders", tags=["Orders"])
def create_order(body: OrderIn, db: Session = Depends(get_db), user: User = Depends(require(SALESMAN, ADMIN))):
    data = body.model_dump()
    return _respond(db, orders.create_order(db, user=user, **data), user, 201)


@router.put("/orders/{order_id}", tags=["Orders"])
def update_order(order_id: int, body: OrderUpdate, db: Session = Depends(get_db),
                 user: User = Depends(require(SALESMAN, ADMIN))):
    return _respond(db, orders.update_order(db, user=user, order_id=order_id, **body.model_dump()), user)


@router.post("/orders/{order_id}/submit", tags=["Orders"])
def submit(order_id: int, db: Session = Depends(get_db), user: User = Depends(require(SALESMAN, ADMIN))):
    return _respond(db, orders.submit_order(db, user=user, order_id=order_id), user)


@router.post("/orders/{order_id}/approve", tags=["Orders"])
def approve(order_id: int, db: Session = Depends(get_db), user: User = Depends(require(ADMIN))):
    return _respond(db, orders.approve_order(db, user=user, order_id=order_id), user)


@router.post("/orders/{order_id}/reject", tags=["Orders"])
def reject(order_id: int, body: Reason, db: Session = Depends(get_db), user: User = Depends(require(ADMIN))):
    return _respond(db, orders.reject_order(db, user=user, order_id=order_id, reason=body.reason), user)


def _invoice_detail(db: Session, invoice: Invoice) -> dict:
    order = db.get(SalesOrder, invoice.order_id, populate_existing=True)
    dispatched = {l.id: l.dispatched_qty for l in order.items}
    dispatches = db.scalars(select(Dispatch).where(Dispatch.invoice_id == invoice.id).order_by(Dispatch.id)).all()
    notes = db.scalars(select(CreditNote).where(CreditNote.invoice_id == invoice.id).order_by(CreditNote.id)).all()
    lines = []
    for line in invoice.items:
        credited = db.scalar(select(func.coalesce(func.sum(CreditNote.quantity), 0))
                             .where(CreditNote.invoice_item_id == line.id))
        lines.append({**columns(line), "dispatched_qty": dispatched.get(line.order_item_id, 0),
                      "credited_qty": credited})
    return {**columns(invoice), **invoice_summary(db, invoice), "items": lines,
            "order_number": order.order_number, "order_status": order.status,
            "dispatches": [{**columns(d, ("client_request_id",)),
                            "quantity": sum(i.quantity for i in d.items)} for d in dispatches],
            "credit_notes": [columns(n) for n in notes],
            "history": history(db, ("invoice", invoice.id), *[("dispatch", d.id) for d in dispatches],
                               *[("credit_note", n.id) for n in notes])}


@router.post("/orders/{order_id}/invoice", tags=["Invoices"])
def create_invoice(order_id: int, db: Session = Depends(get_db), user: User = Depends(require(ADMIN))):
    invoice = invoicing.create_invoice(db, user=user, order_id=order_id)
    db.commit()
    return ok(_invoice_detail(db, db.get(Invoice, invoice.id, populate_existing=True)), 201)


@router.get("/invoices", tags=["Invoices"])
def list_invoices(db: Session = Depends(get_db), _: User = Depends(require(*READERS))):
    stmt = select(Invoice).order_by(Invoice.id.desc()).limit(500)
    return ok([invoice_summary(db, i) for i in db.scalars(stmt)])


@router.get("/invoices/{invoice_id}", tags=["Invoices"])
def invoice_detail(invoice_id: int, db: Session = Depends(get_db), _: User = Depends(require(*READERS))):
    return ok(_invoice_detail(db, get_or_404(db, Invoice, invoice_id)))


@router.get("/invoices/{invoice_id}/pdf", tags=["Invoices"])
def download_invoice(invoice_id: int, db: Session = Depends(get_db), _: User = Depends(require(*READERS))):
    invoice = get_or_404(db, Invoice, invoice_id)
    content = invoice_pdf(invoice, db.get(SalesOrder, invoice.order_id).order_number)
    name = invoice.invoice_number.replace("/", "-")
    return Response(content, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{name}.pdf"'})


@router.delete("/invoices/{invoice_id}", tags=["Invoices"])
def delete_invoice(invoice_id: int, _: User = Depends(require(ADMIN))):
    raise Conflict("Posted invoices are never deleted. Cancel the invoice or raise a credit note.")


@router.post("/invoices/{invoice_id}/cancel", tags=["Invoices"])
def cancel(invoice_id: int, body: Reason, db: Session = Depends(get_db), user: User = Depends(require(ADMIN))):
    invoicing.cancel_invoice(db, user=user, invoice_id=invoice_id, reason=body.reason)
    db.commit()
    return ok(_invoice_detail(db, db.get(Invoice, invoice_id, populate_existing=True)))


@router.post("/invoices/{invoice_id}/credit-notes", tags=["Invoices"])
def credit_note(invoice_id: int, body: CreditNoteIn, db: Session = Depends(get_db),
                user: User = Depends(require(ADMIN))):
    note = invoicing.create_credit_note(db, user=user, invoice_id=invoice_id, **body.model_dump())
    db.commit()
    return ok({"id": note.id, "credit_note_number": note.credit_note_number,
               "total_amount": note.total_amount}, 201)


@router.post("/invoices/{invoice_id}/dispatches", tags=["Dispatch"])
def dispatch(invoice_id: int, body: DispatchIn, db: Session = Depends(get_db),
             user: User = Depends(require(ADMIN))):
    doc = dispatching.post_dispatch(db, user=user, invoice_id=invoice_id, **body.model_dump())
    db.commit()
    return ok({"id": doc.id, "dispatch_number": doc.dispatch_number}, 201)


@router.get("/dispatches", tags=["Dispatch"])
def dispatches(db: Session = Depends(get_db), _: User = Depends(require(*READERS))):
    stmt = select(Dispatch).options(selectinload(Dispatch.items)).order_by(Dispatch.id.desc()).limit(500)
    result = []
    for d in db.scalars(stmt):
        names = [f"{db.get(Item, i.product_id).name} x {plain(i.quantity)}" for i in d.items]
        result.append({**columns(d, ("client_request_id",)), "invoice_number": d.invoice.invoice_number,
                       "customer": d.invoice.customer_name, "goods": ", ".join(names)})
    return ok(result)


def _payment(p: Payment) -> dict:
    return {**columns(p, ("client_request_id",)), "customer": p.customer.name,
            "allocations": [{"invoice_id": a.invoice_id, "invoice_number": a.invoice.invoice_number,
                             "amount": a.amount} for a in p.allocations]}


@router.get("/payments", tags=["Payments"])
def list_payments(db: Session = Depends(get_db), _: User = Depends(require(*READERS))):
    return ok([_payment(p) for p in db.scalars(select(Payment).order_by(Payment.id.desc()).limit(500))])


@router.post("/payments", tags=["Payments"])
def create_payment(body: PaymentIn, db: Session = Depends(get_db), user: User = Depends(require(ADMIN))):
    payment = payments.record_payment(db, user=user, **body.model_dump())
    db.commit()
    return ok(_payment(db.get(Payment, payment.id)), 201)


@router.get("/customers/{customer_id}/open-invoices", tags=["Payments"])
def open_invoices(customer_id: int, db: Session = Depends(get_db), _: User = Depends(require(*READERS))):
    stmt = select(Invoice).where(Invoice.customer_id == customer_id, Invoice.status == "POSTED").order_by(
        Invoice.invoice_date, Invoice.id)
    rows = [invoice_summary(db, i) for i in db.scalars(stmt)]
    return ok([r for r in rows if r["outstanding"] > 0])
