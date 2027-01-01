"""Transaction-level checks. Each returns flags with a plain-language reason.

`rows` is Ledger.rows: indexed by spreadsheet row, columns amount, vendor, date, invoice.
"""

import math
from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal
from statistics import median

from audit.benford import first_digit

MIN_VENDOR_HISTORY = 10
OUTLIER_SCORE = 3.5  # usual cut-off for the median/MAD "modified z-score"
OUTLIER_MIN_RATIO = 2  # and at least this many times the vendor's typical amount


@dataclass
class Flag:
    row: int
    check: str
    reason: str


@dataclass
class CheckResult:
    check: str
    title: str
    flags: list = field(default_factory=list)
    not_run: str | None = None  # why the check could not run


def key(text):
    return " ".join(text.split()).casefold()


def money(amount):
    return f"{amount:,.2f}"


def row_list(numbers):
    shown = ", ".join(str(n) for n in numbers[:5])
    more = f" and {len(numbers) - 5} more" if len(numbers) > 5 else ""
    return f"row{'s' if len(numbers) > 1 else ''} {shown}{more}"


def missing(columns, *needed):
    absent = [c for c in needed if c not in columns]
    return f"Needs a column for: {', '.join(absent)}" if absent else None


def same_invoice(rows, columns):
    result = CheckResult("same_invoice", "Same vendor, amount and invoice number")
    result.not_run = missing(columns, "vendor", "invoice")
    if result.not_run:
        return result
    groups = defaultdict(list)
    for r in rows.itertuples():
        if r.amount and r.vendor and r.invoice:
            groups[key(r.vendor), r.amount, key(r.invoice)].append(r.Index)
    for numbers in groups.values():
        if len(numbers) > 1:
            for n in numbers:
                others = [o for o in numbers if o != n]
                result.flags.append(
                    Flag(n, result.check, f"Same vendor, amount and invoice number as {row_list(others)}")
                )
    return result


def repeat_payment(rows, columns, days=7):
    """Same vendor and amount close together. Exact invoice matches are left to same_invoice."""
    result = CheckResult("repeat_payment", f"Same vendor and amount within {days} days")
    result.not_run = missing(columns, "vendor", "date")
    if result.not_run:
        return result
    groups = defaultdict(list)
    for r in rows.itertuples():
        if r.amount and r.vendor and r.date:
            groups[key(r.vendor), r.amount].append(r)
    for group in groups.values():
        group.sort(key=lambda r: r.date)
        matches = defaultdict(list)
        for i, a in enumerate(group):
            for b in group[i + 1:]:
                if (b.date - a.date).days > days:
                    break
                if a.invoice and key(a.invoice) == key(b.invoice):
                    continue
                matches[a.Index].append(b.Index)
                matches[b.Index].append(a.Index)
        for n, others in matches.items():
            result.flags.append(
                Flag(n, result.check, f"Same vendor and amount within {days} days of {row_list(sorted(others))}")
            )
    return result


def below_limit(rows, limits, margin_percent=5):
    result = CheckResult("below_limit", "Just below an approval limit")
    limits = sorted(x for x in limits if x > 0)
    if not limits:
        result.not_run = "No approval limits entered"
        return result
    share = 1 - Decimal(str(margin_percent)) / 100
    for n, amount in rows["amount"].items():
        limit = next((x for x in limits if x * share <= amount < x), None)
        if limit is not None:
            result.flags.append(
                Flag(n, result.check, f"{money(limit - amount)} below the {money(limit)} approval limit")
            )
    return result


def round_amount(rows, multiple=1000):
    result = CheckResult("round_amount", f"Round amount (multiple of {multiple:,})")
    for n, amount in rows["amount"].items():
        if amount and amount % multiple == 0:
            result.flags.append(Flag(n, result.check, f"Round amount: a multiple of {multiple:,}"))
    return result


def unusual_for_vendor(rows, columns):
    """Unusually large for the vendor. Uses logs, because amounts are naturally skewed."""
    result = CheckResult("unusual_for_vendor", "Unusually large for this vendor")
    result.not_run = missing(columns, "vendor")
    if result.not_run:
        return result
    vendors = defaultdict(list)
    for r in rows.itertuples():
        if r.amount > 0 and r.vendor:
            vendors[key(r.vendor)].append((r.Index, float(r.amount)))
    for payments in vendors.values():
        if len(payments) < MIN_VENDOR_HISTORY:
            continue
        logs = [math.log(a) for _, a in payments]
        centre = median(logs)
        spread = median(abs(x - centre) for x in logs)
        if spread < 1e-9:
            continue
        typical = math.exp(centre)
        for (n, amount), x in zip(payments, logs):
            if 0.6745 * (x - centre) / spread > OUTLIER_SCORE and amount >= OUTLIER_MIN_RATIO * typical:
                result.flags.append(
                    Flag(n, result.check,
                         f"About {amount / typical:,.0f} times this vendor's typical amount of {typical:,.2f}")
                )
    return result


def common_digit(rows, benford):
    """Context only: scoring ignores this unless another check also flagged the row."""
    result = CheckResult("common_digit", "First digit that is over-represented in this ledger")
    if benford.verdict == "insufficient":
        result.not_run = "Not enough amounts for a Benford test"
    elif benford.narrow:
        result.not_run = "Amounts cover too narrow a range for a Benford test"
    else:
        for n, amount in rows["amount"].items():
            if amount and first_digit(amount) in benford.over_digits:
                result.flags.append(
                    Flag(n, result.check, f"Starts with {first_digit(amount)}, which is unusually common in this ledger")
                )
    return result
