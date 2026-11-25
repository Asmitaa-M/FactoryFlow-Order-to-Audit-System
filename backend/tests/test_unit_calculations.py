"""Pure calculation rules and unit conversions."""
from datetime import date
from decimal import Decimal as D

import pytest

from app.core.errors import BusinessError
from app.models import Item, Product, UnitConversion
from app.reports.definitions import bucket_for
from app.reports.pdf import inr
from app.services.gst import compute_tax
from app.services.production import exceeds_tolerance, expected_output_for, planned_quantity, variance_pct
from app.services.units import convert, to_base
from app.utils.dates import financial_year
from app.utils.words import amount_in_words


def test_mass_and_volume_conversions_both_directions(db):
    assert convert(db, D("1"), "KG", "G") == D("1000")
    assert convert(db, D("250"), "G", "KG") == D("0.25")
    assert convert(db, D("1"), "L", "ML") == D("1000")
    assert convert(db, D("500"), "ML", "L") == D("0.5")


def test_carton_conversion_is_product_specific(db, ids):
    other = Item(code="FG-MIX", name="Mixture 500 g", item_type="FINISHED", base_uom="PKT")
    db.add(other)
    db.flush()
    db.add(Product(item_id=other.id, hsn_code="2106", pack_size="500 g"))
    with pytest.raises(BusinessError, match="No conversion"):  # never assume 20 per carton
        convert(db, D("1"), "CTN", "PKT", other.id)
    db.add(UnitConversion(item_id=other.id, from_uom="CTN", to_uom="PKT", factor=D("12")))
    db.flush()
    assert convert(db, D("2"), "CTN", "PKT", other.id) == D("24")
    assert convert(db, D("2"), "CTN", "PKT", ids["FG-MUR200"]) == D("40")


def test_incompatible_units_are_rejected(db, ids):
    with pytest.raises(BusinessError):
        convert(db, D("1"), "KG", "L", ids["RM-FLOUR"])


def test_countable_items_must_be_whole(db, ids):
    with pytest.raises(BusinessError, match="whole number"):
        to_base(db, db.get(Item, ids["FG-MUR200"]), D("1.5"), "PKT")


def test_bom_scaling_and_expected_output():
    assert planned_quantity(D("40"), D("200"), D("200")) == D("40")
    assert planned_quantity(D("1.2"), D("300"), D("200")) == D("1.8")
    assert expected_output_for(D("200"), D("100")) == D("200")
    assert expected_output_for(D("200"), D("97.5")) == D("195")


@pytest.mark.parametrize("actual,planned,expected,flagged", [
    ("188", "200", "-6", True), ("10.5", "10", "5", True), ("40", "40", "0", False), ("1.2", "1.2", "0", False),
    ("103", "100", "3", False), ("97", "100", "-3", False),  # exactly at tolerance
    ("103.001", "100", "3.001", True), ("96.999", "100", "-3.001", True)])
def test_variance_and_tolerance(actual, planned, expected, flagged):
    variance = variance_pct(D(actual), D(planned))
    assert variance == D(expected)
    assert exceeds_tolerance(variance, D("3")) is flagged


def test_unplanned_consumption_is_flagged():
    assert variance_pct(D("1"), D("0")) is None
    assert exceeds_tolerance(None, D("3")) is True


def test_gst_intrastate_and_interstate():
    local = compute_tax(D("7500"), D("5"), interstate=False)
    assert (local.cgst, local.sgst, local.igst, local.total) == (D("187.50"), D("187.50"), D("0"), D("7875.00"))
    other = compute_tax(D("6000"), D("5"), interstate=True)
    assert (other.cgst, other.sgst, other.igst, other.total) == (D("0"), D("0"), D("300.00"), D("6300.00"))


def test_gst_rounds_half_up_to_paisa():
    tax = compute_tax(D("100.20"), D("5"), interstate=False)  # 2.505 per half
    assert (tax.cgst, tax.sgst, tax.total) == (D("2.51"), D("2.51"), D("105.22"))


def test_amount_in_words_indian_system():
    assert amount_in_words(D("7875.00")) == "Rupees Seven Thousand Eight Hundred Seventy Five Only"
    assert amount_in_words(D("12345678.05")) == (
        "Rupees One Crore Twenty Three Lakh Forty Five Thousand Six Hundred Seventy Eight and Five Paise Only")


def test_indian_digit_grouping():
    assert inr(D("1234567.5")) == "12,34,567.50"
    assert inr(D("-999")) == "-999.00"


def test_financial_year_boundary():
    assert financial_year(date(2026, 3, 31)) == "2025-26"
    assert financial_year(date(2026, 4, 1)) == "2026-27"


@pytest.mark.parametrize("age,bucket", [(0, "b0_30"), (30, "b0_30"), (31, "b31_60"), (60, "b31_60"),
                                        (61, "b61_90"), (90, "b61_90"), (91, "b90")])
def test_ageing_buckets(age, bucket):
    assert bucket_for(age) == bucket
