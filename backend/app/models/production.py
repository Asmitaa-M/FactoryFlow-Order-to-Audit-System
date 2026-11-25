from datetime import date
from decimal import Decimal

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Audited, Base, Money, Rate
from app.models.masters import Item


class BomHeader(Audited, Base):
    __tablename__ = "bom_headers"
    __table_args__ = (
        UniqueConstraint("product_id", "version"),
        CheckConstraint("batch_output_qty > 0", name="batch_positive"),
        CheckConstraint("expected_yield_pct > 0 AND expected_yield_pct <= 100", name="yield_range"),
        Index("uq_bom_one_active_per_product", "product_id", unique=True, postgresql_where=text("is_active")),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.item_id"))
    version: Mapped[int]
    batch_output_qty: Mapped[Decimal]  # standard batch size, in product base units
    expected_yield_pct: Mapped[Decimal] = mapped_column(Money, default=Decimal("100"))
    effective_from: Mapped[date]
    is_active: Mapped[bool] = mapped_column(default=True)
    items: Mapped[list["BomItem"]] = relationship(order_by="BomItem.id")


class BomItem(Base):
    __tablename__ = "bom_items"
    __table_args__ = (
        UniqueConstraint("bom_id", "item_id"),
        CheckConstraint("quantity > 0", name="quantity_positive"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    bom_id: Mapped[int] = mapped_column(ForeignKey("bom_headers.id"), index=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("items.id"))
    quantity: Mapped[Decimal]  # per standard batch, in item base unit
    standard_rate: Mapped[Decimal] = mapped_column(Rate)
    one_per_output: Mapped[bool] = mapped_column(default=False)  # e.g. one pouch per good packet
    item: Mapped[Item] = relationship(lazy="joined")


class ProductionRun(Audited, Base):
    """A posted production run. Immutable once created."""

    __tablename__ = "production_runs"
    __table_args__ = (
        CheckConstraint("batch_size > 0", name="batch_positive"),
        CheckConstraint("expected_output > 0", name="expected_positive"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    run_number: Mapped[str] = mapped_column(String(30), unique=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.item_id"), index=True)
    bom_id: Mapped[int] = mapped_column(ForeignKey("bom_headers.id"))
    batch_size: Mapped[Decimal]
    expected_output: Mapped[Decimal]
    production_date: Mapped[date] = mapped_column(index=True)
    supervisor_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    tolerance_pct: Mapped[Decimal] = mapped_column(Money)
    material_cost: Mapped[Decimal] = mapped_column(Money)
    packaging_cost: Mapped[Decimal] = mapped_column(Money)
    labour_cost: Mapped[Decimal] = mapped_column(Money)
    utility_cost: Mapped[Decimal] = mapped_column(Money)
    other_cost: Mapped[Decimal] = mapped_column(Money)
    total_cost: Mapped[Decimal] = mapped_column(Money)
    cost_per_unit: Mapped[Decimal] = mapped_column(Rate)
    notes: Mapped[str | None] = mapped_column(String(500))
    client_request_id: Mapped[str | None] = mapped_column(String(64), unique=True)
    product: Mapped[Item] = relationship(
        primaryjoin="ProductionRun.product_id == Item.id",
        foreign_keys="ProductionRun.product_id", viewonly=True, lazy="joined")
    issues: Mapped[list["MaterialIssue"]] = relationship(order_by="MaterialIssue.id")
    output: Mapped["ProductionOutput"] = relationship()
    wastage: Mapped[list["ProductionWastage"]] = relationship(order_by="ProductionWastage.id")


class MaterialIssue(Base):
    """Planned versus actual consumption for one input. actual_qty excludes damaged_qty."""

    __tablename__ = "production_material_issues"
    __table_args__ = (
        UniqueConstraint("run_id", "item_id"),
        CheckConstraint("planned_qty >= 0 AND actual_qty >= 0 AND damaged_qty >= 0", name="not_negative"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("production_runs.id"), index=True)
    item_id: Mapped[int] = mapped_column(ForeignKey("items.id"))
    planned_qty: Mapped[Decimal]
    actual_qty: Mapped[Decimal]
    damaged_qty: Mapped[Decimal]
    unit_cost: Mapped[Decimal] = mapped_column(Rate)  # weighted-average rate at time of issue
    cost: Mapped[Decimal] = mapped_column(Money)  # (actual + damaged) * unit_cost
    variance_pct: Mapped[Decimal | None] = mapped_column(Money)  # NULL when nothing was planned
    flagged: Mapped[bool]
    item: Mapped[Item] = relationship(lazy="joined")


class ProductionOutput(Base):
    __tablename__ = "production_outputs"
    __table_args__ = (CheckConstraint("good_qty >= 0", name="good_not_negative"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("production_runs.id"), unique=True)
    good_qty: Mapped[Decimal]
    yield_variance_pct: Mapped[Decimal] = mapped_column(Money)
    flagged: Mapped[bool]
    batch_number: Mapped[str] = mapped_column(String(40))


class ProductionWastage(Base):
    __tablename__ = "production_wastage"
    __table_args__ = (
        CheckConstraint("wastage_type IN ('DAMAGED_PACKAGING','DAMAGED_MATERIAL','YIELD_LOSS')", name="type"),
        CheckConstraint("quantity > 0", name="quantity_positive"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("production_runs.id"), index=True)
    wastage_type: Mapped[str] = mapped_column(String(20))
    item_id: Mapped[int] = mapped_column(ForeignKey("items.id"))
    quantity: Mapped[Decimal]
    item: Mapped[Item] = relationship(lazy="joined")


class OverheadEntry(Audited, Base):
    __tablename__ = "overhead_entries"
    __table_args__ = (
        CheckConstraint("category IN ('LABOUR','UTILITIES','OTHER')", name="category"),
        CheckConstraint("amount > 0", name="amount_positive"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("production_runs.id"), index=True)
    category: Mapped[str] = mapped_column(String(10))
    description: Mapped[str] = mapped_column(String(200))
    amount: Mapped[Decimal] = mapped_column(Money)
    entry_date: Mapped[date]
