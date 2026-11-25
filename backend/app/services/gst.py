"""GST on outward supplies. Same state: CGST + SGST (half the rate each). Other state: IGST.

Each tax component is rounded half-up to the paisa per invoice line; invoice totals are the
sum of the rounded lines. No invoice-level round-off is applied.
"""
from dataclasses import dataclass
from decimal import Decimal

from app.utils.decimals import ZERO, money


@dataclass(frozen=True)
class Tax:
    taxable: Decimal
    cgst: Decimal
    sgst: Decimal
    igst: Decimal

    @property
    def total(self) -> Decimal:
        return self.taxable + self.cgst + self.sgst + self.igst


def compute_tax(taxable: Decimal, gst_rate_pct: Decimal, interstate: bool) -> Tax:
    taxable = money(taxable)
    if interstate:
        return Tax(taxable, ZERO, ZERO, money(taxable * gst_rate_pct / 100))
    half = money(taxable * gst_rate_pct / 200)
    return Tax(taxable, half, half, ZERO)
