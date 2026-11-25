"""Amount in words using the Indian numbering system (thousand, lakh, crore)."""
from decimal import Decimal

ONES = ["", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten", "Eleven",
        "Twelve", "Thirteen", "Fourteen", "Fifteen", "Sixteen", "Seventeen", "Eighteen", "Nineteen"]
TENS = ["", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety"]


def _below_thousand(n: int) -> str:
    parts = []
    if n >= 100:
        parts.append(f"{ONES[n // 100]} Hundred")
        n %= 100
    if n >= 20:
        parts.append(TENS[n // 10])
        n %= 10
    if n:
        parts.append(ONES[n])
    return " ".join(parts)


def _integer_words(n: int) -> str:
    if n == 0:
        return "Zero"
    parts = []
    if n >= 10_000_000:
        parts.append(f"{_integer_words(n // 10_000_000)} Crore")
        n %= 10_000_000
    for size, name in ((100_000, "Lakh"), (1_000, "Thousand")):
        if n >= size:
            parts.append(f"{_below_thousand(n // size)} {name}")
            n %= size
    if n:
        parts.append(_below_thousand(n))
    return " ".join(parts)


def amount_in_words(amount: Decimal) -> str:
    paise_total = int((amount * 100).to_integral_value())
    rupees, paise = divmod(paise_total, 100)
    text = f"Rupees {_integer_words(rupees)}"
    if paise:
        text += f" and {_integer_words(paise)} Paise"
    return text + " Only"
