"""Signal generation: SMC 5-step flow, candlestick patterns, or both
(docs/strategy-spec.md sections 1, 3, 4, 5)."""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .config import Params
from .patterns import Pattern, detect_any
from .smc import Features, SMCEngine


@dataclass
class Signal:
    t: int               # bar index whose close produced the signal; entry is at bar t+1 open
    direction: int       # +1 buy, -1 sell
    stop: float          # stop-loss price
    score: int
    factors: int
    reason: str
    targets: list = field(default_factory=list)   # [(price, label)] liquidity in the trade's direction, nearest first


def score(f: Features, direction: int, p: Params) -> tuple[int, int]:
    """Confluence score and number of factors for a direction."""
    parts = []
    if f.swing_trend == direction:
        parts.append(p.w_structure)
    if np.isfinite(f.pd) and ((direction == 1 and f.pd <= p.discount_max) or (direction == -1 and f.pd >= p.premium_min)):
        parts.append(p.w_pd)
    if (direction == 1 and f.near_bull_ob) or (direction == -1 and f.near_bear_ob):
        parts.append(p.w_ob)
    if f.in_killzone:
        parts.append(p.w_killzone)
    if f.vol_spike:
        parts.append(p.w_volume)
    return sum(parts), len(parts)


def _smc_setup(f: Features, direction: int, p: Params):
    """Steps 1-4: bias, PD, zone, kill zone. Returns the touched zone or None."""
    if f.swing_trend != direction or not f.in_killzone or not np.isfinite(f.pd):
        return None
    if direction == 1 and f.pd <= p.discount_max:
        return f.bull_zone
    if direction == -1 and f.pd >= p.premium_min:
        return f.bear_zone
    return None


class Strategy:
    def __init__(self, df: pd.DataFrame, p: Params):
        self.df, self.p = df, p
        self.engine = SMCEngine(df, p)
        self.o = self.engine.o
        self.h, self.l, self.c, self.v = self.engine.h, self.engine.l, self.engine.c, self.engine.v
        self.pending: Pattern | None = None   # pattern waiting for its confirmation candle
        self.pending_zone = None
        self.recent_zone: dict[int, tuple[int, object]] = {}  # direction -> (t, zone)

    def _buffer(self) -> float:
        return self.p.sl_buffer_pips * self.p.pip

    def on_bar(self, t: int) -> Signal | None:
        p, f = self.p, self.engine.step(t)
        buf = self._buffer()

        if p.mode == "smc":
            for d in (1, -1):
                zone = _smc_setup(f, d, p)
                if zone is None:
                    continue
                trigger = (d == 1 and f.ssl_swept) or (d == -1 and f.bsl_swept) or f.internal_event == d \
                    or (f.vol_spike and np.sign(self.c[t] - self.o[t]) == d)
                if not trigger:
                    continue
                s, n = score(f, d, p)
                if s < p.min_score or n < p.min_factors:
                    continue
                stop = (min(zone.bottom, self.l[t]) - buf) if d == 1 else (max(zone.top, self.h[t]) + buf)
                return Signal(t, d, stop, s, n, f"SMC {zone.kind} d={d}", f.liq_up if d == 1 else f.liq_down)
            return None

        # ---- pattern based modes: confirm a pending pattern first
        sig = None
        pat = self.pending
        if pat is not None and t == pat.end + 1:
            confirmed = (pat.direction == 1 and self.c[t] > pat.high) or (pat.direction == -1 and self.c[t] < pat.low)
            if confirmed:
                d = pat.direction
                s, n = score(f, d, p)
                ok = f.swing_trend == d and s >= p.min_score and n >= p.min_factors
                if p.pattern_require_killzone:
                    ok = ok and f.in_killzone
                if p.mode == "combined":
                    ok = ok and self.pending_zone is not None
                if ok:
                    stop = (pat.low - buf) if d == 1 else (pat.high + buf)
                    sig = Signal(t, d, stop, s, n, f"{pat.kind} {pat.name} grade {pat.grade}",
                                 f.liq_up if d == 1 else f.liq_down)
        self.pending, self.pending_zone = None, None

        # ---- look for a new pattern ending on this bar
        at_zone_bull = f.bull_zone is not None
        at_zone_bear = f.bear_zone is not None
        for d in (1, -1):
            z = f.bull_zone if d == 1 else f.bear_zone
            if z is not None:
                self.recent_zone[d] = (t, z)
        new = detect_any(self.o, self.h, self.l, self.c, self.v, t, p, at_zone=at_zone_bull or at_zone_bear)
        if new is not None:
            self.pending = new
            if p.mode == "combined":
                zt = self.recent_zone.get(new.direction)
                setup_ok = f.swing_trend == new.direction and np.isfinite(f.pd) and (
                    (new.direction == 1 and f.pd <= p.discount_max) or (new.direction == -1 and f.pd >= p.premium_min))
                if zt is not None and t - zt[0] <= (new.end - new.start) + 1 and setup_ok:
                    self.pending_zone = zt[1]
        return sig
