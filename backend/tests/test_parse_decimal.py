"""Numbers the API takes as text (sheet.parse_decimal), as each form reads them."""

from decimal import Decimal

import pytest

from planlayer.item_lists import ItemIn, ListError, _rows
from planlayer.sheet import EditError, parse_amount, parse_decimal


def test_blank_is_none_and_an_amount_has_two_decimals() -> None:
    assert parse_decimal(None) is None and parse_decimal("  ") is None
    assert parse_amount("12.50") == Decimal("12.50")
    for wrong, why in (("12.345", "decimal places"), ("abc", "not a number"), ("", "not a number")):
        with pytest.raises(EditError, match=why):
            parse_amount(wrong)
    with pytest.raises(EditError, match="too large"):
        parse_amount("1" * 17)


def test_options_for_rates_and_percentages() -> None:
    assert parse_decimal("2,5 %", "percentage", comma=True, percent=True) == Decimal("2.5")
    assert parse_decimal("0.12345", "rate", scale=4, places=False) == Decimal("0.12345")
    with pytest.raises(EditError, match=r"rate: 0\.12345 has more than 4 decimal places"):
        parse_decimal("0.12345", "rate", scale=4)
    with pytest.raises(EditError, match="percentage: 1000 is too large"):
        parse_decimal("1000", "percentage", precision=5, scale=2)
    with pytest.raises(EditError, match="too large"):  # stored as 1000.0000, past numeric(7, 4)
        parse_decimal("999.99999", "salaries", precision=7, scale=4, places=False)
    with pytest.raises(EditError, match="below 0"):
        parse_decimal("-1", "minimum deviation", minimum=Decimal(0))
    with pytest.raises(EditError, match="not a number"):
        parse_decimal("NaN")


def test_item_amount_past_decimal_quantize_precision_is_refused() -> None:
    huge = ItemIn(name="Huge", quantity="99999999999999", unit_price="9999999999999999")
    with pytest.raises(ListError, match="too large"):
        _rows([huge])
