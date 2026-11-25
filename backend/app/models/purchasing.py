from datetime import date
from decimal import Decimal

from sqlalchemy import CheckConstraint, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Audited, Base, Money, Rate
from app.models.masters import Item, Supplier


class Purchase(Audited, Base):
    """A purchase entry and its goods receipt, posted together."""

    __tablename__ = "purchases"
    __table_args__ = (UniqueConstraint("supplier_id", "supplier_invoice_no"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    purchase_number: Mapped[str] = mapped_column(String(30), unique=True)
    supplier_id: Mapped[int] = mapped_column(ForeignKey("suppliers.id"), index=True)
    supplier_invoice_no: Mapped[str] = mapped_column(String(40))
    purchase_date: Mapped[date] = mapped_column(index=True)
    taxable_amount: Mapped[Decimal] = mapped_column(Money)
    tax_amount: Mapped[Decimal] = mapped_column(Money)
    total_amount: Mapped[Decimal] = mapped_column(Money)
    client_request_id: Mapped[str | None] = mapped_column(String(64), unique=True)
    supplier: Mapped[Supplier] = relationship(lazy="joined")
    items: Mapped[list["PurchaseItem"]] = relationship(order_by="PurchaseItem.id")


class PurchaseItem(Base):
    __tablename__ = "purchase_items"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="quantity_positive"),
        CheckConstraint("rate > 0", name="rate_positive"),
        CheckConstraint("tax_rate_pct >= 0", name="tax_not_negative"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    purchase_id: Mapped[int] = mapped_column(ForeignKey("purchases.id"), index=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("items.id"), index=True)
    quantity: Mapped[Decimal]  # as entered
    uom: Mapped[str] = mapped_column(ForeignKey("units_of_measure.code"))
    rate: Mapped[Decimal] = mapped_column(Rate)  # price per entered unit, before tax
    base_quantity: Mapped[Decimal]
    base_rate: Mapped[Decimal] = mapped_column(Rate)  # what enters weighted-average valuation
    tax_rate_pct: Mapped[Decimal] = mapped_column(Money)
    taxable_amount: Mapped[Decimal] = mapped_column(Money)
    tax_amount: Mapped[Decimal] = mapped_column(Money)
    item: Mapped[Item] = relationship(lazy="joined")


class PurchaseReturn(Audited, Base):
    __tablename__ = "purchase_returns"
    __table_args__ = (CheckConstraint("base_quantity > 0", name="quantity_positive"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    return_number: Mapped[str] = mapped_column(String(30), unique=True)
    purchase_item_id: Mapped[int] = mapped_column(ForeignKey("purchase_items.id"), index=True)
    base_quantity: Mapped[Decimal]
    return_date: Mapped[date]
    reason: Mapped[str] = mapped_column(String(300))
