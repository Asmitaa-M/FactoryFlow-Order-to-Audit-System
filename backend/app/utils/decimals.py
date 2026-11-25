"""All money and quantity arithmetic uses Decimal with ROUND_HALF_UP. Floats are never used."""
from decimal import ROUND_HALF_UP, Decimal

ZERO = Decimal("0")


def money(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def qty(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)


def rate(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)


def plain(value: Decimal) -> str:
    """Readable quantity: 120.0000 -> '120', 19.5000 -> '19.5'."""
    text = f"{value:f}"
    return text.rstrip("0").rstrip(".") if "." in text else text
