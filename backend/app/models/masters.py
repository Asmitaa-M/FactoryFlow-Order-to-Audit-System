from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, ForeignKey, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Audited, Base, Money, Rate


class Role(Base):
    __tablename__ = "roles"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(20), unique=True)


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(50), unique=True)
    full_name: Mapped[str] = mapped_column(String(100))
    password_hash: Mapped[str] = mapped_column(String(100))
    role_id: Mapped[int] = mapped_column(ForeignKey("roles.id"))
    is_active: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    role: Mapped[Role] = relationship(lazy="joined")


class Customer(Audited, Base):
    __tablename__ = "customers"
    __table_args__ = (CheckConstraint("customer_type IN ('RETAILER','DISTRIBUTOR')", name="type"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(20), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    customer_type: Mapped[str] = mapped_column(String(20))
    address: Mapped[str] = mapped_column(String(300))
    state: Mapped[str] = mapped_column(String(60))
    state_code: Mapped[str] = mapped_column(String(2))
    gstin: Mapped[str | None] = mapped_column(String(15))
    phone: Mapped[str | None] = mapped_column(String(20))
    payment_terms_days: Mapped[int] = mapped_column(default=30)
    salesman_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), index=True)
    is_active: Mapped[bool] = mapped_column(default=True)


class Supplier(Audited, Base):
    __tablename__ = "suppliers"
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(20), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    address: Mapped[str] = mapped_column(String(300))
    state: Mapped[str] = mapped_column(String(60))
    gstin: Mapped[str | None] = mapped_column(String(15))
    phone: Mapped[str | None] = mapped_column(String(20))
    is_active: Mapped[bool] = mapped_column(default=True)


class UnitOfMeasure(Base):
    __tablename__ = "units_of_measure"
    __table_args__ = (CheckConstraint("dimension IN ('MASS','VOLUME','COUNT')", name="dimension"),)
    code: Mapped[str] = mapped_column(String(5), primary_key=True)
    name: Mapped[str] = mapped_column(String(30))
    dimension: Mapped[str] = mapped_column(String(10))


class Item(Audited, Base):
    """Supertype of everything that can be stocked.

    qty_on_hand / stock_value / avg_cost are cached balances. They are changed only by
    services.stock.post_movement, in the same transaction as the ledger row, under a row lock.
    """

    __tablename__ = "items"
    __table_args__ = (
        CheckConstraint("item_type IN ('RAW','PACKAGING','FINISHED')", name="type"),
        CheckConstraint("qty_on_hand >= 0", name="qty_not_negative"),
        CheckConstraint("stock_value >= 0", name="value_not_negative"),
        CheckConstraint("reorder_level >= 0", name="reorder_not_negative"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(20), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    item_type: Mapped[str] = mapped_column(String(10), index=True)
    base_uom: Mapped[str] = mapped_column(ForeignKey("units_of_measure.code"))
    reorder_level: Mapped[Decimal] = mapped_column(default=Decimal("0"))
    qty_on_hand: Mapped[Decimal] = mapped_column(default=Decimal("0"))
    stock_value: Mapped[Decimal] = mapped_column(Rate, default=Decimal("0"))
    avg_cost: Mapped[Decimal] = mapped_column(Rate, default=Decimal("0"))
    is_active: Mapped[bool] = mapped_column(default=True)


class Product(Base):
    __tablename__ = "products"
    item_id: Mapped[int] = mapped_column(ForeignKey("items.id"), primary_key=True)
    hsn_code: Mapped[str] = mapped_column(String(8))
    pack_size: Mapped[str] = mapped_column(String(30))
    item: Mapped[Item] = relationship(lazy="joined")


class RawMaterial(Base):
    __tablename__ = "raw_materials"
    item_id: Mapped[int] = mapped_column(ForeignKey("items.id"), primary_key=True)
    hsn_code: Mapped[str | None] = mapped_column(String(8))


class PackagingMaterial(Base):
    __tablename__ = "packaging_materials"
    item_id: Mapped[int] = mapped_column(ForeignKey("items.id"), primary_key=True)
    hsn_code: Mapped[str | None] = mapped_column(String(8))


class UnitConversion(Base):
    """1 from_uom = factor to_uom. item_id NULL means the rule applies to every item."""

    __tablename__ = "unit_conversions"
    __table_args__ = (
        UniqueConstraint("item_id", "from_uom", "to_uom", postgresql_nulls_not_distinct=True),
        CheckConstraint("factor > 0", name="factor_positive"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    item_id: Mapped[int | None] = mapped_column(ForeignKey("items.id"))
    from_uom: Mapped[str] = mapped_column(ForeignKey("units_of_measure.code"))
    to_uom: Mapped[str] = mapped_column(ForeignKey("units_of_measure.code"))
    factor: Mapped[Decimal] = mapped_column(Rate)


class ProductPrice(Audited, Base):
    """customer_type NULL is the general price list."""

    __tablename__ = "product_price_lists"
    __table_args__ = (
        UniqueConstraint("product_id", "customer_type", "effective_from", postgresql_nulls_not_distinct=True),
        CheckConstraint("price > 0", name="price_positive"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.item_id"), index=True)
    customer_type: Mapped[str | None] = mapped_column(String(20))
    price: Mapped[Decimal] = mapped_column(Money)
    effective_from: Mapped[date]
