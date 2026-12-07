"""Rounding rule shared by every numeric comparison (plan 7.1).

A reported value with `d` decimals is consistent with a recomputed value `x` when
`|x - reported| <= 0.5 * 10**-d + epsilon`. When the recomputed value depends on rounded inputs, the whole
interval of results over the inputs' rounding ranges is computed and the reported value passes if it falls
anywhere inside it. With unknown decimals the tolerance is relative (config `numeric`).
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Callable, Sequence

from sei.config import NumericConfig

Interval = tuple[float, float]


def half_ulp(decimals: int | None, value: float, num: NumericConfig) -> float:
    """Largest rounding error of a value reported with `decimals` digits (plan 7.1)."""
    if decimals is None:
        return num.fallback_relative_tolerance * abs(value)
    return 0.5 * 10.0 ** (-decimals) + num.rounding_epsilon


def input_interval(value: float, decimals: int | None, num: NumericConfig) -> Interval:
    """Range of true values that would be reported as `value` with `decimals` digits."""
    h = half_ulp(decimals, value, num)
    return (value - h, value + h)


def consistent(reported: float, decimals: int | None, interval: Interval, num: NumericConfig) -> bool:
    """Is `reported` consistent with a recomputed result known to lie in `interval`?"""
    tol = half_ulp(decimals, reported, num)
    return interval[0] - tol <= reported <= interval[1] + tol


def propagate(fn: Callable[..., float], ranges: Sequence[Interval]) -> Interval:
    """Interval of `fn` over the rounding ranges of its inputs, taken over the corners of the box.

    Exact for functions monotone in each argument separately (differences, ratios, pooled statistics with
    positive spreads), which covers every use in the checks. Corners that raise (division by zero) are skipped.
    """
    values: list[float] = []
    for corner in itertools.product(*[(lo, hi) for lo, hi in ranges]):
        try:
            v = fn(*corner)
        except (ZeroDivisionError, ValueError):
            continue
        if math.isfinite(v):
            values.append(v)
    if not values:
        raise ValueError("no finite value over the rounding ranges")
    return (min(values), max(values))
