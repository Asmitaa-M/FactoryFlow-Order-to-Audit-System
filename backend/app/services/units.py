"""Unit conversion. Item-specific rules (e.g. 1 carton = 20 packets for one product) win over global ones."""
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import BusinessError
from app.models import Item, UnitConversion, UnitOfMeasure
from app.utils.decimals import qty


def conversion_factor(db: Session, item_id: int | None, from_uom: str, to_uom: str) -> tuple[Decimal, bool]:
    """Returns (factor, inverted): converted = q / factor if inverted else q * factor."""
    if from_uom == to_uom:
        return Decimal("1"), False
    scopes = [item_id, None] if item_id is not None else [None]
    for scope in scopes:
        scope_filter = UnitConversion.item_id.is_(None) if scope is None else UnitConversion.item_id == scope
        for a, b, inverted in ((from_uom, to_uom, False), (to_uom, from_uom, True)):
            factor = db.scalar(select(UnitConversion.factor).where(
                scope_filter, UnitConversion.from_uom == a, UnitConversion.to_uom == b))
            if factor is not None:
                return factor, inverted
    raise BusinessError(f"No conversion from {from_uom} to {to_uom} is configured for this item")


def convert(db: Session, quantity: Decimal, from_uom: str, to_uom: str, item_id: int | None = None) -> Decimal:
    factor, inverted = conversion_factor(db, item_id, from_uom, to_uom)
    return qty(quantity / factor if inverted else quantity * factor)


def to_base(db: Session, item: Item, quantity: Decimal, uom: str | None) -> Decimal:
    """Quantity expressed in the item's stock unit. Countable items must come out whole."""
    result = convert(db, quantity, uom or item.base_uom, item.base_uom, item.id)
    unit = db.get(UnitOfMeasure, item.base_uom)
    if unit.dimension == "COUNT" and result != result.to_integral_value():
        raise BusinessError(f"{item.name}: quantity must be a whole number of {item.base_uom}")
    return result
