# Ledger review

Upload a ledger of invoices or expenses and get a ranked list of transactions worth a second look, with the reason for each one.

It is a screening aid. A flag is a reason to look, not evidence of fraud or error, and a clean result does not prove a ledger is correct.

## Run it

Needs Python 3.10+ and [Poetry](https://python-poetry.org/).

```bash
poetry install
poetry run streamlit run app.py
```

Choose **Try sample data** to see it work on an invented ledger with problems planted in it.

## Using your own ledger

Use a `.csv` or `.xlsx` file with column names in the first row. Only an amount column is required. Vendor, date and invoice number columns let more checks run. Rows with unreadable amounts are listed, not silently dropped.

Check the number format and date order settings: `1,234` and `03/04/2025` mean different things in different countries, and the app does not guess.

## What it checks

| Check | Points | Needs |
|---|---|---|
| Same vendor, amount and invoice number | 5 | Vendor, invoice |
| Same vendor and amount within 7 days | 3 | Vendor, date |
| Unusually large for the vendor (10+ payments) | 3 | Vendor |
| Within 5% below an approval limit | 2 | Limits you enter |
| Round amount (multiple of 1,000) | 1 | |
| First digit that is over-represented in the ledger | 1 | 300+ amounts |

Points add up to a priority: High is 5 or more, Medium 3 to 4, Low 1 to 2. The points are judgement calls, not probabilities. They live in `audit/scoring.py`.

## Benford's law

In many natural sets of numbers, about 30% start with 1 and under 5% start with 9. The app compares your ledger with that pattern, with some safeguards:

- It gives no verdict on fewer than 300 amounts.
- It reports a difference only when the mean absolute deviation is above 0.015 (Nigrini's nonconformity level) and the chi-square p-value is below 0.01.
- It warns when the amounts cover too narrow a range for the law to apply.
- It never flags a transaction by itself. It only adds a point to one that another check flagged.

**Quick check**, in the sidebar, runs just this comparison on pasted text, a PDF with selectable text, or a Word file.

## Privacy

Files are processed in memory on the computer running the app. They are not saved or sent to other services, and Streamlit usage statistics are turned off. By default the app only accepts connections from the same computer. There is no login, so add one before hosting it for others.

## Limitations

- The checks have been tested on invented data, not yet on real ledgers.
- Regular bills can look like repeat payments, and vendors with fewer than 10 payments get no size check.
- Spelling variations of a vendor name are treated as different vendors.
- Scanned documents are not supported.

## Development

```bash
poetry run pytest
poetry run python -m sample_data.make_sample   # rebuild the sample ledger
```

`app.py` is only the interface. The logic is in `audit/` and does not depend on Streamlit.
