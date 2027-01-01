"""First-digit analysis of a population of amounts. No Streamlit here."""

import math
from collections import Counter
from dataclasses import dataclass, field

import numpy as np
from scipy.stats import chisquare

DIGITS = range(1, 10)
MIN_SAMPLE = 300
MAX_P_VALUE = 0.01
MIN_ORDERS = 2.0
# Nigrini's first-digit bands for mean absolute deviation (MAD)
BANDS = [(0.006, "Close conformity"), (0.012, "Acceptable conformity"), (0.015, "Marginal conformity")]
NONCONFORMITY = BANDS[-1][0]

INSUFFICIENT, CONSISTENT, DEVIATES = "insufficient", "consistent", "deviates"


def first_digit(amount):
    """First significant digit of a non-zero Decimal: 0.052 -> 5."""
    return amount.as_tuple().digits[0]


def magnitude(amount):
    """log10 of the absolute amount; float maths, but safe for any size of Decimal."""
    exponent = amount.adjusted()
    return exponent + math.log10(float(abs(amount).scaleb(-exponent)))


def benford_distribution():
    return [float(np.log10(1 + 1 / d)) for d in DIGITS]


def calculate_benford_deviation(observed, expected):
    return float(np.mean(np.abs(np.asarray(observed) - np.asarray(expected))))


def mad_band(mad):
    return next((label for limit, label in BANDS if mad <= limit), "Nonconformity")


@dataclass
class BenfordResult:
    n: int
    counts: list
    observed: list
    expected: list
    verdict: str
    mad: float | None = None
    band: str | None = None
    p_value: float | None = None
    orders: float | None = None  # powers of ten covered by the middle 98% of amounts
    over_digits: list = field(default_factory=list)

    @property
    def narrow(self):
        """True when the amounts cover too small a range for the law to be a fair test."""
        return self.orders is not None and self.orders < MIN_ORDERS


def analyse(amounts):
    amounts = [a for a in amounts if a != 0]
    n = len(amounts)
    tally = Counter(map(first_digit, amounts))
    counts = [tally[d] for d in DIGITS]
    expected = benford_distribution()
    observed = [c / n if n else 0.0 for c in counts]
    if n < MIN_SAMPLE:
        return BenfordResult(n, counts, observed, expected, INSUFFICIENT)

    mad = calculate_benford_deviation(observed, expected)
    p_value = float(chisquare(counts, [p * n for p in expected]).pvalue)
    # Percentiles rather than min/max, so one stray value can't hide a narrow range.
    low, high = np.percentile([magnitude(a) for a in amounts], [1, 99])
    deviates = mad > NONCONFORMITY and p_value < MAX_P_VALUE
    over = []
    if deviates:
        over = [
            d for d, o, e in zip(DIGITS, observed, expected)
            if (o - e) / np.sqrt(e * (1 - e) / n) > 2.58
        ]
    return BenfordResult(
        n, counts, observed, expected, DEVIATES if deviates else CONSISTENT,
        mad, mad_band(mad), p_value, float(high - low), over,
    )
