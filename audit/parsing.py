"""Turn uploaded files and pasted text into clean amounts. No Streamlit here."""

import csv
import io
import math
import re
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

import pandas as pd

CURRENCY = re.compile(
    r"(?:US\$|C\$|A\$|Rs\.?|USD|EUR|GBP|INR|NPR|CAD|AUD|JPY|CHF|[$€£¥₹])", re.IGNORECASE
)
# 1,234,567 or the South Asian 12,34,567
GROUPED = r"(?:\d{1,3}(?:,\d{3})+|\d{1,2}(?:,\d{2})+,\d{3})"
PLAIN_AMOUNT = re.compile(rf"(?:{GROUPED}|\d+)(?:\.\d*)?|\.\d+")

MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
NOT_AMOUNTS = re.compile(
    rf"""\b\d{{4}}[-/.]\d{{1,2}}[-/.]\d{{1,2}}\b      # 2024-03-15
      | \b\d{{1,2}}([-/.])\d{{1,2}}\1\d{{2,4}}\b      # 15/03/2024
      | \b\d{{1,2}}\s+{MONTH},?\s+\d{{4}}\b           # 15 March 2024
      | \b{MONTH}\s+\d{{1,2}},?\s+\d{{4}}\b           # March 15, 2024
      | \b[a-z]+-\d[\w-]*                             # INV-0012
    """,
    re.IGNORECASE | re.VERBOSE,
)
TEXT_AMOUNT = re.compile(rf"(?<![\w.])(?:{GROUPED}|\d+)(?:\.\d+)?(?!\w)")


class LedgerError(ValueError):
    """A file problem the user can fix; the message is safe to show."""


def is_blank(value):
    return (
        value is None
        or (isinstance(value, float) and math.isnan(value))
        or (isinstance(value, str) and not value.strip())
    )


def parse_amount(value, decimal="."):
    """Return a Decimal, or raise ValueError. Never guesses the decimal separator."""
    if isinstance(value, bool) or is_blank(value):
        raise ValueError("no amount")
    if isinstance(value, (int, float, Decimal)):
        amount = Decimal(str(value))
        if not amount.is_finite():
            raise ValueError("not a number")
        return amount

    text = str(value).strip().replace("\u2212", "-")
    negative = False
    if text.startswith("(") and text.endswith(")"):
        negative, text = True, text[1:-1]
    text = CURRENCY.sub("", text).strip()
    if text.startswith(("-", "+")):
        if negative:
            raise ValueError("not a number")
        negative, text = text[0] == "-", text[1:]
    elif text.endswith("-"):
        if negative:
            raise ValueError("not a number")
        negative, text = True, text[:-1]
    text = re.sub(r"(?<=\d)[\s'\u2019](?=\d{3}(?!\d))", "", text.strip())
    if decimal == ",":
        text = text.translate(str.maketrans(".,", ",."))
    if not PLAIN_AMOUNT.fullmatch(text):
        raise ValueError("not a number in the chosen format")
    try:
        amount = Decimal(text.replace(",", ""))
    except InvalidOperation as exc:
        raise ValueError("not a number") from exc
    return -amount if negative else amount


def parse_date(value, day_first=False):
    """Return a date, or None when the value is blank or not recognised."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if is_blank(value):
        return None
    text = str(value).strip()
    try:
        return datetime.fromisoformat(text).date()
    except ValueError:
        pass
    text = re.sub(r"[ T]\d{1,2}:\d{2}.*$", "", text)
    text = re.sub(r"[-/.,\s]+", " ", text)
    numeric = ["%d %m %Y", "%d %m %y"] if day_first else ["%m %d %Y", "%m %d %y"]
    for fmt in ["%Y %m %d", *numeric, "%d %b %Y", "%d %B %Y", "%d %b %y", "%b %d %Y", "%B %d %Y"]:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


# --- Files ---------------------------------------------------------------


def _table(rows):
    """Build a frame indexed by spreadsheet row number. The first non-empty row is the header."""
    numbered = [(n, list(r)) for n, r in enumerate(rows, 1) if not all(is_blank(c) for c in r)]
    if len(numbered) < 2:
        raise LedgerError("The file needs a header row and at least one transaction.")
    header = numbered[0][1]
    while header and is_blank(header[-1]):
        header.pop()
    names = []
    for i, cell in enumerate(header, 1):
        base = name = f"Column {i}" if is_blank(cell) else str(cell).strip()
        suffix = 2
        while name in names:
            name, suffix = f"{base} ({suffix})", suffix + 1
        names.append(name)
    body = []
    for n, row in numbered[1:]:
        if any(not is_blank(c) for c in row[len(names):]):
            raise LedgerError(f"Row {n} has more values than the header row has columns.")
        body.append((row + [None] * len(names))[: len(names)])
    return pd.DataFrame(body, columns=names, index=[n for n, _ in numbered[1:]], dtype=object)


def load_csv(data):
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("cp1252", errors="replace")
    first = next((line for line in text.splitlines() if line.strip()), "")
    delimiter = max(",;\t|", key=lambda d: len(next(csv.reader([first], delimiter=d), [])))
    try:
        return _table(csv.reader(io.StringIO(text, newline=""), delimiter=delimiter))
    except csv.Error as exc:
        raise LedgerError(f"This CSV could not be read: {exc}") from exc


def _workbook(data):
    from openpyxl import load_workbook

    try:
        return load_workbook(io.BytesIO(data), data_only=True)
    except Exception as exc:
        raise LedgerError("This file could not be opened as an .xlsx workbook.") from exc


def sheet_names(data):
    return [sheet.title for sheet in _workbook(data).worksheets]


def load_xlsx(data, sheet):
    return _table(_workbook(data)[sheet].iter_rows(values_only=True))


GUESSES = {
    "amount": ["amount", "total", "net", "gross", "debit", "value", "price"],
    "vendor": ["vendor", "supplier", "payee", "merchant", "employee", "name"],
    "date": ["date", "posted"],
    "invoice": ["invoice", "reference", "ref", "document", "bill"],
}


def guess_columns(columns):
    """Suggest a column per field. Invoice goes before amount/date so names don't clash."""
    words = {c: re.findall(r"[a-z]+", str(c).lower()) for c in columns}
    guesses, taken = {}, set()
    for field in ("date", "vendor", "amount", "invoice"):
        guesses[field] = next(
            (c for key in GUESSES[field] for c in columns if c not in taken and key in words[c]),
            None,
        )
        taken.add(guesses[field])
    return guesses


@dataclass
class Ledger:
    rows: pd.DataFrame  # index: spreadsheet row; columns: amount, vendor, date, invoice
    skipped: pd.DataFrame  # row, value, reason
    bad_dates: list  # spreadsheet rows with a date we could not read
    columns: set  # optional fields the user mapped


def prepare_ledger(table, mapping, decimal=".", day_first=False):
    records, index, skipped, bad_dates = [], [], [], []
    columns = {f for f in ("vendor", "date", "invoice") if mapping.get(f)}

    def text(row, field):
        value = row[mapping[field]] if field in columns else None
        if is_blank(value):
            return ""
        if isinstance(value, float) and value.is_integer():
            value = int(value)
        return str(value).strip()

    for number, row in zip(table.index, table.to_dict("records")):
        raw = row[mapping["amount"]]
        try:
            amount = parse_amount(raw, decimal)
        except ValueError as exc:
            skipped.append({"row": number, "value": "" if is_blank(raw) else str(raw), "reason": str(exc)})
            continue
        when = None
        if "date" in columns:
            raw_date = row[mapping["date"]]
            when = parse_date(raw_date, day_first)
            if when is None and not is_blank(raw_date):
                bad_dates.append(number)
        index.append(number)
        records.append(
            {"amount": amount, "vendor": text(row, "vendor"), "date": when, "invoice": text(row, "invoice")}
        )
    return Ledger(
        rows=pd.DataFrame(records, index=index, columns=["amount", "vendor", "date", "invoice"], dtype=object),
        skipped=pd.DataFrame(skipped, columns=["row", "value", "reason"]),
        bad_dates=bad_dates,
        columns=columns,
    )


# --- Free text (Quick check) ---------------------------------------------


def amounts_from_text(text, decimal="."):
    text = NOT_AMOUNTS.sub(" ", text)
    if decimal == ",":
        text = text.translate(str.maketrans(".,", ",."))
    text = CURRENCY.sub(" ", text)
    return [Decimal(m.replace(",", "")) for m in TEXT_AMOUNT.findall(text)]


def text_from_pdf(data):
    import fitz

    with fitz.open(stream=data, filetype="pdf") as doc:
        return "\n".join(page.get_text() for page in doc)


def text_from_docx(data):
    import docx

    doc = docx.Document(io.BytesIO(data))
    parts = [p.text for p in doc.paragraphs]
    for table in doc.tables:
        for row in table.rows:
            parts.extend(cell.text for cell in row.cells)
    return "\n".join(parts)
