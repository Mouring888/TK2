"""SOLO-DUO-TRIO candlestick pattern detection (docs/strategy-spec.md section 4).

Each detector looks only at bars up to and including index `i` (the last bar
of the pattern). The confirmation candle is handled by the strategy.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .config import Params

GRADE_ORDER = {"A": 3, "B": 2, "C": 1}


@dataclass
class Pattern:
    kind: str        # "SOLO" | "DUO" | "TRIO"
    name: str        # e.g. "Hammer", "Bullish Engulfing", "Morning Star (TRIO-1)"
    direction: int   # +1 buy, -1 sell
    grade: str       # "A" | "B" | "C"
    start: int       # index of the first bar of the pattern
    end: int         # index of the last bar of the pattern
    high: float      # pattern high (for sell SL / buy entry trigger)
    low: float       # pattern low


def grade_ok(grade: str, min_grade: str) -> bool:
    return GRADE_ORDER[grade] >= GRADE_ORDER[min_grade]


def _prior_trend(c: np.ndarray, start: int, n: int) -> int:
    """+1 if price rose over the n bars before `start`, -1 if it fell, 0 otherwise."""
    if start - n < 0:
        return 0
    diff = c[start - 1] - c[start - n]
    return 1 if diff > 0 else (-1 if diff < 0 else 0)


def detect_solo(o, h, l, c, i: int, p: Params, at_zone: bool = False) -> Pattern | None:
    rng = h[i] - l[i]
    if rng <= 0:
        return None
    body = abs(c[i] - o[i])
    upper = h[i] - max(o[i], c[i])
    lower = min(o[i], c[i]) - l[i]
    if body >= p.max_body_ratio * rng:
        return None
    body_ref = max(body, 1e-9)
    trend = _prior_trend(c, i, p.prior_trend_bars)

    # Hammer: long lower wick after a decline
    if lower >= p.min_wick_body * body_ref and upper <= p.max_opp_wick_body * body_ref and trend < 0:
        grade = "B"
        if lower >= p.grade_a_wick_body * body_ref and upper <= 0.05 * rng and c[i] > o[i] and at_zone:
            grade = "A"
        return Pattern("SOLO", "Hammer", 1, grade, i, i, h[i], l[i])
    # Shooting star: long upper wick after a rise
    if upper >= p.min_wick_body * body_ref and lower <= p.max_opp_wick_body * body_ref and trend > 0:
        grade = "B"
        if upper >= p.grade_a_wick_body * body_ref and lower <= 0.05 * rng and c[i] < o[i] and at_zone:
            grade = "A"
        return Pattern("SOLO", "Shooting Star", -1, grade, i, i, h[i], l[i])
    return None


def detect_duo(o, h, l, c, v, i: int, p: Params, at_zone: bool = False) -> Pattern | None:
    if i < 1:
        return None
    j = i - 1
    body1, body2 = abs(c[j] - o[j]), abs(c[i] - o[i])
    if body1 <= 0 or body2 <= 0:
        return None
    trend = _prior_trend(c, j, p.prior_trend_bars)
    hi, lo = max(h[i], h[j]), min(l[i], l[j])

    bull = c[j] < o[j] and c[i] > o[i] and o[i] <= c[j] and c[i] >= o[j]
    bear = c[j] > o[j] and c[i] < o[i] and o[i] >= c[j] and c[i] <= o[j]
    if not (bull or bear):
        return None
    direction = 1 if bull else -1
    strong = body2 >= p.engulf_a_ratio * body1 and h[i] >= h[j] and l[i] <= l[j] and v[i] > v[j]
    if strong and at_zone:
        grade = "A"
    elif trend == -direction or at_zone:
        grade = "B"
    else:
        grade = "C"
    name = "Bullish Engulfing" if bull else "Bearish Engulfing"
    return Pattern("DUO", name, direction, grade, j, i, hi, lo)


def detect_trio(o, h, l, c, v, i: int, p: Params, at_zone: bool = False) -> Pattern | None:
    if i < 2:
        return None
    a, b = i - 2, i - 1
    r1 = h[a] - l[a]
    if r1 <= 0:
        return None
    body1, body2, body3 = abs(c[a] - o[a]), abs(c[b] - o[b]), abs(c[i] - o[i])
    if body1 <= 0 or body2 > 0.5 * body1 or body3 < body2:
        return None
    trend = _prior_trend(c, a, p.prior_trend_bars)
    hi, lo = max(h[a], h[b], h[i]), min(l[a], l[b], l[i])

    # Morning star: bear candle, small body, bull candle closing past 50% of candle 1's body
    if c[a] < o[a] and c[i] > o[i]:
        threshold = c[a] + p.star_close_pct * body1
        closes_past = c[i] >= threshold
        gap = max(o[b], c[b]) < c[a]
        direction, name = 1, "Morning Star"
        opp2 = c[b] > o[b]
    elif c[a] > o[a] and c[i] < o[i]:
        threshold = c[a] - p.star_close_pct * body1
        closes_past = c[i] <= threshold
        gap = min(o[b], c[b]) > c[a]
        direction, name = -1, "Evening Star"
        opp2 = c[b] < o[b]
    else:
        return None

    if not closes_past:
        grade = "C"
    elif gap and v[i] > v[b] and at_zone:
        grade = "A"
    elif trend == -direction:
        grade = "B"
    else:
        grade = "C"

    big1 = body1 >= 0.5 * r1
    sub = "TRIO-3" if opp2 else ("TRIO-1" if big1 else "TRIO-2")
    return Pattern("TRIO", f"{name} ({sub})", direction, grade, a, i, hi, lo)


def detect_any(o, h, l, c, v, i: int, p: Params, at_zone: bool = False) -> Pattern | None:
    """Return the strongest pattern ending at bar i (TRIO > DUO > SOLO)."""
    for fn in (detect_trio, detect_duo):
        pat = fn(o, h, l, c, v, i, p, at_zone)
        if pat is not None and grade_ok(pat.grade, p.min_grade):
            return pat
    pat = detect_solo(o, h, l, c, i, p, at_zone)
    if pat is not None and grade_ok(pat.grade, p.min_grade):
        return pat
    return None
