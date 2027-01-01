from decimal import Decimal as D

import numpy as np
import pytest

from audit.benford import CONSISTENT, DEVIATES, INSUFFICIENT, analyse, benford_distribution, first_digit, mad_band


def sample(rng, n, probabilities):
    """Amounts with the given first-digit odds, spread over five orders of magnitude."""
    digits = rng.choice(np.arange(1, 10), n, p=probabilities)
    return [D(int(d)).scaleb(int(e)) for d, e in zip(digits, rng.integers(0, 5, n))]


def test_first_digit():
    assert [first_digit(D(x)) for x in ("0.052", "-310", "9", "1000")] == [5, 3, 9, 1]


@pytest.mark.parametrize("n", [300, 1000, 5000])
def test_false_alarm_rate(n):
    rng = np.random.default_rng(1)
    runs = 1000
    alarms = sum(analyse(sample(rng, n, benford_distribution())).verdict == DEVIATES for _ in range(runs))
    assert alarms / runs <= 0.02


@pytest.mark.parametrize("n", [1000, 5000])
def test_uniform_digits_are_reported(n):
    rng = np.random.default_rng(2)
    for _ in range(50):
        result = analyse(sample(rng, n, [1 / 9] * 9))
        assert result.verdict == DEVIATES
        assert 9 in result.over_digits and 1 not in result.over_digits


def test_minimum_sample_ignores_zeros():
    assert analyse([D(1)] * 299 + [D(0)] * 50).verdict == INSUFFICIENT
    assert analyse([D(1)] * 300).verdict == DEVIATES
    assert analyse([]).verdict == INSUFFICIENT


def test_narrow_range_survives_one_stray_value():
    assert analyse([D(100 + i % 400) for i in range(1000)] + [D(10**9)]).narrow
    wide = analyse(sample(np.random.default_rng(3), 1000, benford_distribution()))
    assert not wide.narrow and wide.verdict == CONSISTENT


def test_bands():
    assert [mad_band(m) for m in (0.006, 0.0121, 0.0151)] == [
        "Close conformity", "Marginal conformity", "Nonconformity"]
