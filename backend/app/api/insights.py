"""Dashboards, reports, salesman history and the audit trail."""
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import ADMIN, AUDITOR, OWNER, SALESMAN, current_user, ok, require
from app.api.serializers import columns
from app.core.database import get_db
from app.models import AuditLog, Customer, Invoice, InvoiceItem, Item, SalesOrder, User
from app.reports import export
from app.reports.definitions import REPORTS, Params
from app.services.dashboards import dashboard
from app.utils.dates import today_ist

router = APIRouter()


@router.get("/dashboard", tags=["Dashboards"])
def get_dashboard(db: Session = Depends(get_db), user: User = Depends(current_user)):
    return ok(dashboard(db, user))


@router.get("/my-sales", tags=["Dashboards"])
def my_sales(db: Session = Depends(get_db), user: User = Depends(require(SALESMAN))):
    """Invoiced (not merely ordered) sales from the signed-in salesman's orders."""
    base = (select(Invoice, SalesOrder.order_number).join(SalesOrder, SalesOrder.id == Invoice.order_id)
            .where(SalesOrder.salesman_id == user.id, Invoice.status == "POSTED").order_by(Invoice.id.desc()))
    history = [{"invoice_number": i.invoice_number, "date": i.invoice_date, "customer": i.customer_name,
                "order_number": number, "taxable": i.taxable_amount, "total": i.total_amount}
               for i, number in db.execute(base)]
    by_customer = (select(Customer.name, func.count(Invoice.id), func.sum(Invoice.taxable_amount),
                          func.sum(Invoice.total_amount))
                   .join(Invoice, Invoice.customer_id == Customer.id)
                   .join(SalesOrder, SalesOrder.id == Invoice.order_id)
                   .where(SalesOrder.salesman_id == user.id, Invoice.status == "POSTED").group_by(Customer.name))
    by_product = (select(Item.name, func.sum(InvoiceItem.quantity)).join(InvoiceItem, InvoiceItem.product_id == Item.id)
                  .join(Invoice, Invoice.id == InvoiceItem.invoice_id)
                  .join(SalesOrder, SalesOrder.id == Invoice.order_id)
                  .where(SalesOrder.salesman_id == user.id, Invoice.status == "POSTED").group_by(Item.name))
    return ok({"history": history,
               "by_customer": [{"customer": c, "invoices": n, "taxable": t, "total": g}
                               for c, n, t, g in db.execute(by_customer)],
               "by_product": [{"product": p, "quantity": q} for p, q in db.execute(by_product)]})


@router.get("/reports", tags=["Reports"])
def report_list(user: User = Depends(current_user)):
    return ok([key for key, (_, roles) in REPORTS.items() if user.role.name in roles])


@router.get("/reports/{key}", tags=["Reports"])
def run_report(key: str, date_from: date | None = None, date_to: date | None = None, item_id: int | None = None,
               format: str = "json", db: Session = Depends(get_db), user: User = Depends(current_user)):
    if key not in REPORTS:
        raise HTTPException(404, "Unknown report")
    builder, roles = REPORTS[key]
    if user.role.name not in roles:
        raise HTTPException(403, "You do not have permission to view this report")
    date_to = date_to or today_ist()
    date_from = date_from or date_to.replace(day=1)
    if date_from > date_to:
        raise HTTPException(422, "'From' date must not be after 'To' date")
    params = Params(date_from, date_to, item_id)
    report = builder(db, params)
    if format == "json":
        return ok({"title": report.title, "note": report.note, "date_from": date_from, "date_to": date_to,
                   "columns": [{"key": k, "label": l, "type": t} for k, l, t in report.columns],
                   "rows": report.rows, "totals": report.totals})
    if format not in export.MEDIA:
        raise HTTPException(422, "format must be json, csv, xlsx or pdf")
    content = (export.to_csv(report) if format == "csv"
               else export.to_xlsx(report, params) if format == "xlsx" else export.to_pdf(report, params))
    name = f"{key}_{date_from}_{date_to}.{format}"
    return Response(content, media_type=export.MEDIA[format],
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.get("/audit-logs", tags=["Audit"])
def audit_logs(action: str | None = None, entity_type: str | None = None, limit: int = 200,
               db: Session = Depends(get_db), _: User = Depends(require(ADMIN, AUDITOR, OWNER))):
    stmt = select(AuditLog, User.full_name).outerjoin(User, User.id == AuditLog.user_id)
    if action:
        stmt = stmt.where(AuditLog.action == action)
    if entity_type:
        stmt = stmt.where(AuditLog.entity_type == entity_type)
    stmt = stmt.order_by(AuditLog.id.desc()).limit(min(max(limit, 1), 1000))
    return ok([{**columns(log), "user": name} for log, name in db.execute(stmt)])
