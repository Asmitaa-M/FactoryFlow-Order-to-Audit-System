from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Audited, Base, Rate
from app.models.masters import Item

MOVEMENT_TYPES = (
    "PURCHASE_RECEIPT", "PRODUCTION_ISSUE", "PRODUCTION_OUTPUT", "SALES_DISPATCH",
    "SALES_RETURN", "PURCHASE_RETURN", "STOCK_ADJUSTMENT", "DAMAGED_STOCK",
)


class StockMovement(Base):
    """Append-only stock ledger (a database trigger blocks UPDATE and DELETE).

    quantity and value are signed: positive adds stock, negative removes it.
    """

    __tablename__ = "stock_movements"
    __table_args__ = (
        CheckConstraint(f"movement_type IN {MOVEMENT_TYPES}", name="type"),
        CheckConstraint("quantity <> 0", name="quantity_not_zero"),
        CheckConstraint("balance_after >= 0", name="balance_not_negative"),
        UniqueConstraint("source_type", "source_id", "source_line_id", "item_id", "movement_type",
                         name="uq_stock_movements_source_line"),
        Index("ix_stock_movements_item_date", "item_id", "movement_date", "id"),
        Index("ix_stock_movements_source", "source_type", "source_id"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("items.id"))
    movement_type: Mapped[str] = mapped_column(String(20))
    quantity: Mapped[Decimal]
    uom: Mapped[str] = mapped_column(ForeignKey("units_of_measure.code"))
    unit_cost: Mapped[Decimal] = mapped_column(Rate)
    value: Mapped[Decimal] = mapped_column(Rate)
    balance_after: Mapped[Decimal]
    avg_cost_after: Mapped[Decimal] = mapped_column(Rate)
    source_type: Mapped[str] = mapped_column(String(30))
    source_id: Mapped[int]
    source_line_id: Mapped[int]
    source_number: Mapped[str] = mapped_column(String(40))
    batch_number: Mapped[str | None] = mapped_column(String(40))
    movement_date: Mapped[date]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    item: Mapped[Item] = relationship(lazy="joined")


class StockAdjustment(Audited, Base):
    """Source document for opening balances, manual corrections and damaged stock."""

    __tablename__ = "stock_adjustments"
    __table_args__ = (
        CheckConstraint("kind IN ('OPENING','ADJUSTMENT','DAMAGED')", name="kind"),
        CheckConstraint("quantity <> 0", name="quantity_not_zero"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    adjustment_number: Mapped[str] = mapped_column(String(30), unique=True)
    kind: Mapped[str] = mapped_column(String(12))
    item_id: Mapped[int] = mapped_column(ForeignKey("items.id"))
    quantity: Mapped[Decimal]
    unit_cost: Mapped[Decimal] = mapped_column(Rate)
    reason: Mapped[str] = mapped_column(String(300))
    adjustment_date: Mapped[date]
    item: Mapped[Item] = relationship(lazy="joined")
