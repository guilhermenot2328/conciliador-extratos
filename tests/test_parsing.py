from datetime import date

import pytest

from conciliador.loaders import load_saft_sales, load_statement, parse_amount, parse_date
from conciliador.nif import find_nifs, is_valid_nif
from tests.conftest import SAMPLE


@pytest.mark.parametrize(
    "raw, expected",
    [("1.234,56", 1234.56), ("-89,90 €", -89.90), ("1234.56", 1234.56), ("(12,00)", -12.0), ("1,234.56", 1234.56), ("", 0.0)],
)
def test_parse_amount(raw, expected):
    assert parse_amount(raw) == pytest.approx(expected)


def test_parse_date_formats():
    assert parse_date("05-11-2026") == parse_date("05/11/2026") == parse_date("2026-11-05") == date(2026, 11, 5)


def test_nif_check_digit():
    assert is_valid_nif("514771208")
    assert not is_valid_nif("514771209")  # wrong check digit
    assert not is_valid_nif("12345")
    assert find_nifs("TRF 513066543 CAFE CENTRAL 999999999") == ["513066543"]


def test_both_bank_layouts_give_the_same_movements():
    signed = load_statement(SAMPLE / "extrato_novembro_2026.csv")[:4]
    split = load_statement(SAMPLE / "extrato_formato_debito_credito.csv", profile="debito_credito")
    assert [(t.date, t.amount) for t in split] == [(t.date, t.amount) for t in signed]


def test_saft_skips_cancelled_documents():
    invoices = load_saft_sales(SAMPLE / "saft_vendas_2026-11.xml")
    numbers = {i.number for i in invoices}
    assert "FT 2026/117" not in numbers  # InvoiceStatus = A
    assert len(invoices) == 8
    assert all(is_valid_nif(i.counterparty_nif) for i in invoices)
