from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import BusinessError, Conflict
from app.models import Customer, Invoice, Payment, PaymentAllocation, User
from app.services.common import audit, check_not_future, lock_row, next_number
from app.services.invoicing import outstanding_amount
from app.utils.decimals import ZERO, money


def record_payment(db: Session, *, user: User, customer_id: int, amount: Decimal, payment_date: date, mode: str,
                   reference_number: str | None = None, allocations: list[dict] | None = None,
                   client_request_id: str | None = None) -> Payment:
    """Every rupee received is allocated to invoices. Without explicit allocations: oldest first."""
    customer = lock_row(db, Customer, customer_id)  # serialises payments for one customer
    if client_request_id:
        existing = db.scalar(select(Payment).where(Payment.client_request_id == client_request_id))
        if existing:
            if existing.customer_id != customer.id:
                raise Conflict("This request identifier was used for another customer")
            return existing
    check_not_future(payment_date, "Payment date")
    amount = money(amount)
    if amount <= 0:
        raise BusinessError("Payment amount must be positive")
    reference_number = (reference_number or "").strip() or None
    if mode != "CASH" and not reference_number:
        raise BusinessError("A reference number is required for non-cash payments")
    if reference_number and db.scalar(select(Payment.id).where(
            Payment.customer_id == customer.id, Payment.mode == mode,
            Payment.reference_number == reference_number)):
        raise Conflict(f"A {mode} payment with reference {reference_number} is already recorded")

    # Lock the open invoices so a concurrent credit note or cancellation waits (or is seen) before we allocate.
    invoices = db.scalars(select(Invoice).where(Invoice.customer_id == customer.id, Invoice.status == "POSTED")
                          .order_by(Invoice.invoice_date, Invoice.id)
                          .with_for_update().execution_options(populate_existing=True)).all()
    due = {inv.id: outstanding_amount(db, inv) for inv in invoices}
    by_id = {inv.id: inv for inv in invoices}
    if allocations is None:
        allocations, left = [], amount
        for inv in invoices:
            take = min(left, due[inv.id])
            if take > 0:
                allocations.append({"invoice_id": inv.id, "amount": take})
                left -= take
    if len({a["invoice_id"] for a in allocations}) != len(allocations):
        raise BusinessError("Each invoice may be allocated only once per payment")
    total = ZERO
    for allocation in allocations:
        invoice_id, value = allocation["invoice_id"], money(allocation["amount"])
        if invoice_id not in by_id:
            raise BusinessError("Allocation refers to an invoice that is not open for this customer")
        if value <= 0 or value > due[invoice_id]:
            raise BusinessError(f"{by_id[invoice_id].invoice_number}: allocation must be between 0.01 "
                                f"and the outstanding {due[invoice_id]}")
        if payment_date < by_id[invoice_id].invoice_date:
            raise BusinessError("Payment cannot be dated before the invoice it settles")
        total += value
    if total != amount:
        raise BusinessError(f"Allocated {total} does not equal the payment {amount}. "
                            "Advances and over-payments are not supported.")

    number, _ = next_number(db, "RCT", payment_date)
    payment = Payment(payment_number=number, customer_id=customer.id, payment_date=payment_date, mode=mode,
                      reference_number=reference_number, amount=amount, client_request_id=client_request_id,
                      created_by=user.id,
                      allocations=[PaymentAllocation(invoice_id=a["invoice_id"], amount=money(a["amount"]))
                                   for a in allocations])
    db.add(payment)
    db.flush()
    audit(db, user.id, "PAYMENT_ENTRY", "payment", payment.id,
          new={"number": number, "customer": customer.name, "amount": amount, "mode": mode,
               "allocations": allocations})
    return payment
