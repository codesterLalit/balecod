import csv
from datetime import date
from decimal import Decimal as D

import pandas as pd
import pytest

from audit import benford, checks
from audit.parsing import guess_columns, load_csv, prepare_ledger
from audit.scoring import rank, review, safe_cell, to_csv, vendor_benford
from sample_data import make_sample

ALL = {"vendor", "date", "invoice"}


def frame(*rows):
    return pd.DataFrame(rows, columns=["amount", "vendor", "date", "invoice"], index=range(2, len(rows) + 2), dtype=object)


def row(amount, vendor="Acme", day=1, invoice=""):
    return [D(str(amount)), vendor, date(2025, 1, day), invoice]


def flagged(result):
    return sorted(f.row for f in result.flags)


def test_same_invoice():
    rows = frame(row(10, invoice="A1"), row("10.00", " acme ", 20, "a1"), row(10, invoice="A2"),
                 row(11, invoice="A1"), row(10, "Other", invoice="A1"), row(10), row(10))
    assert flagged(checks.same_invoice(rows, ALL)) == [2, 3]


def test_repeat_payment_boundary():
    rows = frame(row(10, day=1, invoice="A"), row(10, day=8, invoice="B"), row(10, day=16, invoice="C"))
    assert flagged(checks.repeat_payment(rows, ALL, days=7)) == [2, 3]
    same = frame(row(10, invoice="A"), row(10, invoice="A"))
    assert flagged(checks.repeat_payment(same, ALL)) == []


def test_below_limit_boundaries():
    rows = frame(row("4749.99"), row(4750), row("4999.99"), row(5000), row(-4800))
    assert flagged(checks.below_limit(rows, [D(5000)], 5)) == [3, 4]


def test_round_amount():
    assert flagged(checks.round_amount(frame(row(1000), row(-2000), row(1500), row("1000.01"), row(0)))) == [2, 3]


def test_unusual_for_vendor():
    usual = [row(a) for a in (90, 95, 100, 105, 110, 92, 98, 103, 108)]
    assert flagged(checks.unusual_for_vendor(frame(*usual, row(900)), ALL)) == [11]
    assert flagged(checks.unusual_for_vendor(frame(*usual, row(150)), ALL)) == []  # under 2x typical
    assert flagged(checks.unusual_for_vendor(frame(*usual[1:], row(900)), ALL)) == []  # 9 payments
    assert flagged(checks.unusual_for_vendor(frame(*[row(50)] * 10, row(900)), ALL)) == []  # no spread


def test_missing_columns_are_not_run():
    rows = frame(row(10), row(10))
    for result in (checks.same_invoice(rows, {"vendor"}), checks.repeat_payment(rows, {"vendor"}),
                   checks.unusual_for_vendor(rows, set()), checks.below_limit(rows, []),
                   checks.common_digit(rows, benford.analyse(rows["amount"]))):
        assert result.not_run and not result.flags


def test_benford_cannot_flag_a_row_alone():
    rows = frame(row(9000), row(9001))
    context = checks.CheckResult("common_digit", "", [checks.Flag(n, "common_digit", "digit") for n in (2, 3)])
    ranked = rank(rows, [context, checks.round_amount(rows)])
    assert ranked["Row"].tolist() == [2]
    assert ranked["Score"].tolist() == [2]


def test_export_escapes_formulas_but_not_amounts():
    rows = frame(row(-1000, '=HYPERLINK("x")', invoice="@x"))
    text = to_csv(rank(rows, [checks.round_amount(rows)])).decode("utf-8-sig")
    record = next(csv.DictReader(text.splitlines()))
    assert record["Vendor"].startswith("'=") and record["Invoice"] == "'@x" and record["Amount"] == "-1000"
    assert [safe_cell(x) for x in ("", "Acme", " +1", "\tx")] == ["", "Acme", "' +1", "'\tx"]


@pytest.fixture(scope="module")
def sample():
    table = load_csv(make_sample.PATH.read_bytes())
    ledger = prepare_ledger(table, guess_columns(table.columns))
    return ledger, review(ledger, [D(make_sample.APPROVAL_LIMIT)])


def test_sample_file_is_current():
    assert load_csv(make_sample.PATH.read_bytes()).values.tolist() == make_sample.build()[0]


def test_every_planted_anomaly_is_found_for_the_right_reason(sample):
    _, result = sample
    found = {c.check: set(flagged(c)) for c in result.checks}
    for check, rows in make_sample.build()[1].items():
        assert set(rows) <= found[check], check


def test_few_ordinary_rows_are_flagged(sample):
    ledger, result = sample
    planted = {r for rows in make_sample.build()[1].values() for r in rows}
    extra = set(result.ranked["Row"]) - planted
    print(f"{len(extra)} ordinary rows flagged of {len(ledger.rows) - len(planted)}")
    assert len(extra) <= 0.02 * len(ledger.rows)
    assert result.ranked["Score"].is_monotonic_decreasing


def test_vendor_benford_only_tests_large_vendors():
    rows = [row(i + 1, "Big") for i in range(300)] + [row(5, "Small")]
    ledger = type("L", (), {"rows": frame(*rows), "columns": ALL})
    assert list(vendor_benford(ledger)) == ["Big"]
