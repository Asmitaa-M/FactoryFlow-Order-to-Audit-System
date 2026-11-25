from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Audited, Base, Money
from app.models.masters import Customer, Item, User

ORDER_STATES = ("DRAFT", "SUBMITTED", "APPROVED", "REJECTED", "INVOICED", "PARTIALLY_DISPATCHED", "DISPATCHED")
# Orders in these states hold a claim on finished-goods stock until dispatched.
RESERVING_STATES = ("APPROVED", "INVOICED", "PARTIALLY_DISPATCHED")
PAYMENT_MODES = ("CASH", "UPI", "BANK_TRANSFER", "CHEQUE")


class SalesOrder(Audited, Base):
    __tablename__ = "sales_orders"
    __table_args__ = (CheckConstraint(f"status IN {ORDER_STATES}", name="status"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    order_number: Mapped[str] = mapped_column(String(30), unique=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"), index=True)
    salesman_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    status: Mapped[str] = mapped_column(String(25), index=True)
    order_date: Mapped[date] = mapped_column(index=True)
    subtotal: Mapped[Decimal] = mapped_column(Money)
    notes: Mapped[str | None] = mapped_column(String(500))
    rejection_reason: Mapped[str | None] = mapped_column(String(300))
    approved_at: Mapped[datetime | None]
    approved_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    client_request_id: Mapped[str | None] = mapped_column(String(64), unique=True)
    version: Mapped[int] = mapped_column(default=1)  # optimistic concurrency for edits
    customer: Mapped[Customer] = relationship(lazy="joined")
    salesman: Mapped[User] = relationship(foreign_keys=[salesman_id], lazy="joined")
    items: Mapped[list["SalesOrderItem"]] = relationship(order_by="SalesOrderItem.id", cascade="all, delete-orphan")


class SalesOrderItem(Base):
    __tablename__ = "sales_order_items"
    __table_args__ = (
        UniqueConstraint("order_id", "product_id"),
        CheckConstraint("quantity > 0", name="quantity_positive"),
        CheckConstraint("rate > 0", name="rate_positive"),
        CheckConstraint("dispatched_qty >= 0 AND dispatched_qty <= quantity", name="dispatched_range"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("sales_orders.id"), index=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.item_id"), index=True)
    quantity: Mapped[Decimal]
    rate: Mapped[Decimal] = mapped_column(Money)
    amount: Mapped[Decimal] = mapped_column(Money)
    dispatched_qty: Mapped[Decimal] = mapped_column(default=Decimal("0"))
    product: Mapped[Item] = relationship(
        primaryjoin="SalesOrderItem.product_id == Item.id",
        foreign_keys="SalesOrderItem.product_id", viewonly=True, lazy="joined")


class DocumentSequence(Base):
    """Gap-free numbering per document type and financial year (row-locked on use)."""

    __tablename__ = "document_sequences"
    doc_type: Mapped[str] = mapped_column(String(10), primary_key=True)
    financial_year: Mapped[str] = mapped_column(String(7), primary_key=True)
    last_number: Mapped[int]


class Invoice(Audited, Base):
    """Posted tax invoice. Never deleted (database trigger); cancelled or credit-noted instead.

    Customer and factory details are copied so that later master edits do not alter old invoices.
    """

    __tablename__ = "invoices"
    __table_args__ = (
        UniqueConstraint("financial_year", "invoice_number"),
        CheckConstraint("status IN ('POSTED','CANCELLED')", name="status"),
        CheckConstraint("total_amount = taxable_amount + cgst_amount + sgst_amount + igst_amount", name="total"),
        Index("uq_invoice_one_posted_per_order", "order_id", unique=True,
              postgresql_where=text("status = 'POSTED'")),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    invoice_number: Mapped[str] = mapped_column(String(16))
    financial_year: Mapped[str] = mapped_column(String(7))
    invoice_date: Mapped[date] = mapped_column(index=True)
    due_date: Mapped[date]
    order_id: Mapped[int] = mapped_column(ForeignKey("sales_orders.id"), index=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"), index=True)
    customer_name: Mapped[str] = mapped_column(String(120))
    customer_address: Mapped[str] = mapped_column(String(300))
    customer_gstin: Mapped[str | None] = mapped_column(String(15))
    place_of_supply: Mapped[str] = mapped_column(String(60))
    place_of_supply_code: Mapped[str] = mapped_column(String(2))
    is_interstate: Mapped[bool]
    taxable_amount: Mapped[Decimal] = mapped_column(Money)
    cgst_amount: Mapped[Decimal] = mapped_column(Money)
    sgst_amount: Mapped[Decimal] = mapped_column(Money)
    igst_amount: Mapped[Decimal] = mapped_column(Money)
    total_amount: Mapped[Decimal] = mapped_column(Money)
    payment_terms_days: Mapped[int]
    status: Mapped[str] = mapped_column(String(10), default="POSTED")
    cancelled_at: Mapped[datetime | None]
    cancel_reason: Mapped[str | None] = mapped_column(String(300))
    items: Mapped[list["InvoiceItem"]] = relationship(order_by="InvoiceItem.id")
    order: Mapped[SalesOrder] = relationship()


class InvoiceItem(Base):
    __tablename__ = "invoice_items"
    __table_args__ = (CheckConstraint("quantity > 0", name="quantity_positive"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    invoice_id: Mapped[int] = mapped_column(ForeignKey("invoices.id"), index=True)
    order_item_id: Mapped[int] = mapped_column(ForeignKey("sales_order_items.id"), index=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.item_id"), index=True)
    description: Mapped[str] = mapped_column(String(150))
    hsn_code: Mapped[str] = mapped_column(String(8))
    quantity: Mapped[Decimal]
    uom: Mapped[str] = mapped_column(ForeignKey("units_of_measure.code"))
    rate: Mapped[Decimal] = mapped_column(Money)
    gst_rate_pct: Mapped[Decimal] = mapped_column(Money)
    taxable_amount: Mapped[Decimal] = mapped_column(Money)
    cgst_amount: Mapped[Decimal] = mapped_column(Money)
    sgst_amount: Mapped[Decimal] = mapped_column(Money)
    igst_amount: Mapped[Decimal] = mapped_column(Money)
    total_amount: Mapped[Decimal] = mapped_column(Money)


class Dispatch(Audited, Base):
    __tablename__ = "dispatches"
    id: Mapped[int] = mapped_column(primary_key=True)
    dispatch_number: Mapped[str] = mapped_column(String(30), unique=True)
    invoice_id: Mapped[int] = mapped_column(ForeignKey("invoices.id"), index=True)
    dispatch_date: Mapped[date] = mapped_column(index=True)
    vehicle_number: Mapped[str | None] = mapped_column(String(20))
    client_request_id: Mapped[str | None] = mapped_column(String(64), unique=True)
    items: Mapped[list["DispatchItem"]] = relationship(order_by="DispatchItem.id")
    invoice: Mapped[Invoice] = relationship()


class DispatchItem(Base):
    __tablename__ = "dispatch_items"
    __table_args__ = (
        UniqueConstraint("dispatch_id", "invoice_item_id"),
        CheckConstraint("quantity > 0", name="quantity_positive"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    dispatch_id: Mapped[int] = mapped_column(ForeignKey("dispatches.id"), index=True)
    invoice_item_id: Mapped[int] = mapped_column(ForeignKey("invoice_items.id"), index=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.item_id"))
    quantity: Mapped[Decimal]
    unit_cost: Mapped[Decimal] = mapped_column(Money)  # weighted-average cost of goods sold, per unit
    cost_amount: Mapped[Decimal] = mapped_column(Money)
    invoice_item: Mapped[InvoiceItem] = relationship()


class Payment(Audited, Base):
    __tablename__ = "payments"
    __table_args__ = (
        CheckConstraint("amount > 0", name="amount_positive"),
        CheckConstraint(f"mode IN {PAYMENT_MODES}", name="mode"),
        Index("uq_payments_customer_reference", "customer_id", "mode", "reference_number", unique=True,
              postgresql_where=text("reference_number IS NOT NULL")),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    payment_number: Mapped[str] = mapped_column(String(30), unique=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"), index=True)
    payment_date: Mapped[date] = mapped_column(index=True)
    mode: Mapped[str] = mapped_column(String(15))
    reference_number: Mapped[str | None] = mapped_column(String(50))
    amount: Mapped[Decimal] = mapped_column(Money)
    client_request_id: Mapped[str | None] = mapped_column(String(64), unique=True)
    customer: Mapped[Customer] = relationship()
    allocations: Mapped[list["PaymentAllocation"]] = relationship(order_by="PaymentAllocation.id")


class PaymentAllocation(Base):
    __tablename__ = "payment_allocations"
    __table_args__ = (
        UniqueConstraint("payment_id", "invoice_id"),
        CheckConstraint("amount > 0", name="amount_positive"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    payment_id: Mapped[int] = mapped_column(ForeignKey("payments.id"), index=True)
    invoice_id: Mapped[int] = mapped_column(ForeignKey("invoices.id"), index=True)
    amount: Mapped[Decimal] = mapped_column(Money)
    invoice: Mapped[Invoice] = relationship()


class CreditNote(Audited, Base):
    """Sales-return credit note for one invoice line."""

    __tablename__ = "credit_notes"
    __table_args__ = (
        UniqueConstraint("financial_year", "credit_note_number"),
        CheckConstraint("quantity > 0", name="quantity_positive"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    credit_note_number: Mapped[str] = mapped_column(String(16))
    financial_year: Mapped[str] = mapped_column(String(7))
    note_date: Mapped[date] = mapped_column(index=True)
    invoice_id: Mapped[int] = mapped_column(ForeignKey("invoices.id"), index=True)
    invoice_item_id: Mapped[int] = mapped_column(ForeignKey("invoice_items.id"), index=True)
    quantity: Mapped[Decimal]
    restocked: Mapped[bool]
    reason: Mapped[str] = mapped_column(String(300))
    taxable_amount: Mapped[Decimal] = mapped_column(Money)
    cgst_amount: Mapped[Decimal] = mapped_column(Money)
    sgst_amount: Mapped[Decimal] = mapped_column(Money)
    igst_amount: Mapped[Decimal] = mapped_column(Money)
    total_amount: Mapped[Decimal] = mapped_column(Money)
    cost_amount: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))  # COGS reversed if restocked
    invoice: Mapped[Invoice] = relationship()
    invoice_item: Mapped[InvoiceItem] = relationship()
