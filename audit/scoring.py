"""Combine flags into one ranked review list, and export it."""

from collections import defaultdict
from dataclasses import dataclass

import pandas as pd

from audit import benford, checks

# Judgement calls, not probabilities. Tune them with feedback from real reviewers.
WEIGHTS = {
    "same_invoice": 5,
    "repeat_payment": 3,
    "below_limit": 2,
    "unusual_for_vendor": 3,
    "round_amount": 1,
    "common_digit": 1,
}
CONTEXT_ONLY = {"common_digit"}
PRIORITIES = [(5, "High"), (3, "Medium"), (1, "Low")]
COLUMNS = ["Priority", "Row", "Vendor", "Date", "Invoice", "Amount", "Reasons", "Score"]


@dataclass
class Review:
    ranked: pd.DataFrame
    checks: list
    benford: benford.BenfordResult


def rank(rows, results):
    by_row = defaultdict(list)
    for result in results:
        for flag in result.flags:
            by_row[flag.row].append(flag)
    records = []
    for n, flags in by_row.items():
        if all(f.check in CONTEXT_ONLY for f in flags):
            continue
        flags.sort(key=lambda f: -WEIGHTS[f.check])
        score = sum(WEIGHTS[f.check] for f in flags)
        row = rows.loc[n]
        records.append({
            "Priority": next(label for least, label in PRIORITIES if score >= least),
            "Row": n, "Vendor": row["vendor"], "Date": row["date"], "Invoice": row["invoice"],
            "Amount": row["amount"], "Reasons": "; ".join(f.reason for f in flags), "Score": score,
        })
    records.sort(key=lambda r: (-r["Score"], -abs(r["Amount"]), r["Row"]))
    return pd.DataFrame(records, columns=COLUMNS)


def review(ledger, limits=(), margin_percent=5, days=7, multiple=1000):
    rows, columns = ledger.rows, ledger.columns
    population = benford.analyse(rows["amount"])
    results = [
        checks.same_invoice(rows, columns),
        checks.repeat_payment(rows, columns, days),
        checks.below_limit(rows, limits, margin_percent),
        checks.unusual_for_vendor(rows, columns),
        checks.round_amount(rows, multiple),
        checks.common_digit(rows, population),
    ]
    return Review(rank(rows, results), results, population)


def vendor_benford(ledger):
    """Benford result for each vendor with enough transactions to test."""
    if "vendor" not in ledger.columns:
        return {}
    named = ledger.rows[ledger.rows["vendor"] != ""]
    results = {}
    for _, group in named.groupby(named["vendor"].map(checks.key)):
        result = benford.analyse(group["amount"])
        if result.verdict != benford.INSUFFICIENT:
            results[group["vendor"].iloc[0]] = result
    return results


def safe_cell(text):
    """Stop spreadsheets from running ledger text as a formula."""
    text = str(text)
    risky = text.startswith(("\t", "\r", "\n")) or text.lstrip().startswith(("=", "+", "-", "@"))
    return "'" + text if risky else text


def to_csv(ranked):
    out = ranked.copy()
    for column in ("Vendor", "Invoice", "Reasons"):
        out[column] = out[column].map(safe_cell)
    return out.to_csv(index=False).encode("utf-8-sig")
