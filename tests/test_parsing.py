import io
from datetime import date, datetime
from decimal import Decimal as D

import pytest
from openpyxl import Workbook

from audit.parsing import (
    LedgerError, amounts_from_text, guess_columns, load_csv, load_xlsx,
    parse_amount, parse_date, prepare_ledger, sheet_names, text_from_docx, text_from_pdf,
)


@pytest.mark.parametrize("raw, expected", [
    ("$1,234.56", "1234.56"), ("(500.00)", "-500"), ("($1,500.00)", "-1500"), ("0.052", "0.052"),
    ("-5", "-5"), ("-$5", "-5"), ("$-5", "-5"), ("5-", "-5"), ("12,34,567.50", "1234567.50"),
    ("1,234", "1234"), ("1 234.50", "1234.50"), ("USD 99", "99"), (".5", "0.5"),
    (12.5, "12.5"), (7, "7"),
])
def test_amounts(raw, expected):
    assert parse_amount(raw) == D(expected)


@pytest.mark.parametrize("raw, expected", [
    ("1.234,56 €", "1234.56"), ("1,234", "1.234"), ("(2.000,00)", "-2000"), (12.5, "12.5"),
])
def test_decimal_comma(raw, expected):
    assert parse_amount(raw, decimal=",") == D(expected)


@pytest.mark.parametrize("raw", ["", "  ", None, float("nan"), float("inf"), "n/a", "1.234,56", "1,23", "12abc", "1.2.3", "(-5)", True])
def test_rejects_rather_than_guesses(raw):
    with pytest.raises(ValueError):
        parse_amount(raw)


def test_dates():
    assert parse_date("2024-03-05", day_first=True) == date(2024, 3, 5)
    assert parse_date("05/03/2024", day_first=True) == date(2024, 3, 5)
    assert parse_date("05/03/2024") == date(2024, 5, 3)
    assert parse_date("25/03/2024") is None  # not silently swapped
    assert parse_date("15 Mar 2024") == date(2024, 3, 15)
    assert parse_date(datetime(2024, 3, 5, 9)) == date(2024, 3, 5)
    assert parse_date("soon") is None


def test_csv_keeps_ids_and_reports_bad_rows():
    table = load_csv(b"Invoice No,Vendor,Amount,Date\n0012,Acme,\"1,200.50\",2024-01-02\n\n0013,Acme,oops,2024-01-03\n0014,NA,5,junk\n")
    mapping = guess_columns(table.columns)
    assert mapping == {"amount": "Amount", "vendor": "Vendor", "date": "Date", "invoice": "Invoice No"}
    ledger = prepare_ledger(table, mapping)
    assert ledger.rows.loc[2, "invoice"] == "0012"
    assert ledger.rows.loc[2, "amount"] == D("1200.50")
    assert ledger.rows.loc[5, "vendor"] == "NA"
    assert ledger.skipped.to_dict("records")[0]["row"] == 4
    assert ledger.bad_dates == [5]


def test_semicolon_csv_duplicate_headers_and_long_rows():
    assert list(load_csv(b"a;a;\n1;2;\n").columns) == ["a", "a (2)"]
    with pytest.raises(LedgerError, match="Row 2"):
        load_csv(b"a,b\n1,2,3\n")
    with pytest.raises(LedgerError):
        load_csv(b"")


def test_guess_prefers_invoice_number_over_invoice_amount_and_date():
    assert guess_columns(["Invoice Date", "Invoice Amount", "Invoice Number"]) == {
        "date": "Invoice Date", "amount": "Invoice Amount", "invoice": "Invoice Number", "vendor": None,
    }


def test_xlsx():
    book = Workbook()
    book.active.title = "Notes"
    sheet = book.create_sheet("Ledger")
    sheet.append(["Invoice", "Amount", "Date"])
    sheet.append(["0007", 1234.5, datetime(2024, 1, 2)])
    buffer = io.BytesIO()
    book.save(buffer)
    data = buffer.getvalue()
    assert sheet_names(data) == ["Notes", "Ledger"]
    table = load_xlsx(data, "Ledger")
    ledger = prepare_ledger(table, guess_columns(table.columns), decimal=",")
    assert ledger.rows.iloc[0].to_dict() == {
        "amount": D("1234.5"), "vendor": "", "date": date(2024, 1, 2), "invoice": "0007",
    }
    with pytest.raises(LedgerError):
        sheet_names(b"not a workbook")


def test_text_keeps_amounts_whole_and_skips_dates():
    text = "INV-0012 on 2024-03-15 and March 15, 2024: total $1,234.56, rate 0.052, 15/03/2024, 7 items."
    assert amounts_from_text(text) == [D("1234.56"), D("0.052"), D("7")]
    assert amounts_from_text("1.234,56 EUR", decimal=",") == [D("1234.56")]


def test_docx_tables_and_pdf():
    import docx
    import fitz

    doc = docx.Document()
    doc.add_paragraph("Paid 10")
    doc.add_table(1, 1).cell(0, 0).text = "2,500.75"
    buffer = io.BytesIO()
    doc.save(buffer)
    assert amounts_from_text(text_from_docx(buffer.getvalue())) == [D("10"), D("2500.75")]

    pdf = fitz.open()
    pdf.new_page().insert_text((72, 72), "Total 1,999.99")
    assert amounts_from_text(text_from_pdf(pdf.tobytes())) == [D("1999.99")]
