"""Single-pass SMC feature engine (docs/strategy-spec.md section 2).

`SMCEngine.step(t)` must be called for t = 0, 1, 2, ... in order. It only
uses bars <= t, so features at bar t are available at that bar's close
(no look-ahead). Pivots of length L are confirmed L bars after they form.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from .config import Params


@dataclass
class Zone:
    direction: int     # +1 bullish (demand), -1 bearish (supply)
    bottom: float
    top: float
    created: int
    kind: str          # "OB" | "FVG"

    @property
    def mid(self) -> float:
        return (self.bottom + self.top) / 2


@dataclass
class Features:
    swing_trend: int = 0          # +1 bull, -1 bear, 0 unknown
    swing_event: int = 0          # +1/-1 swing BOS/CHoCH on this bar
    internal_event: int = 0       # +1/-1 internal BOS/CHoCH on this bar
    internal_choch: bool = False
    pd: float = float("nan")      # 0 = range low, 1 = range high
    range_low: float = float("nan")
    range_high: float = float("nan")
    in_killzone: bool = False
    vol_spike: bool = False
    bull_zone: Zone | None = None  # demand zone touched on this bar
    bear_zone: Zone | None = None  # supply zone touched on this bar
    near_bull_ob: bool = False
    near_bear_ob: bool = False
    ssl_swept: bool = False        # SSL swept within sweep_memory_bars
    bsl_swept: bool = False
    bsl_levels: list = field(default_factory=list)
    ssl_levels: list = field(default_factory=list)
    liq_up: list = field(default_factory=list)     # [(price, label)] resting liquidity above close, nearest first
    liq_down: list = field(default_factory=list)   # [(price, label)] resting liquidity below close, nearest first


class _Structure:
    """Tracks pivots of one length and the BOS/CHoCH they produce."""

    def __init__(self, length: int):
        self.length = length
        self.trend = 0
        self.high = None   # [price, idx, crossed]
        self.low = None

    def pivot(self, h, l, t):
        """Return (pivot_high, pivot_low) confirmed at t, as (idx, price) or None."""
        L = self.length
        k = t - L
        if k - L < 0:
            return None, None
        ph = pl = None
        win_h = h[k - L:t + 1]
        win_l = l[k - L:t + 1]
        if h[k] == win_h.max() and np.argmax(win_h) == L:
            ph = (k, h[k])
            self.high = [h[k], k, False]
        if l[k] == win_l.min() and np.argmin(win_l) == L:
            pl = (k, l[k])
            self.low = [l[k], k, False]
        return ph, pl

    def breaks(self, c, t):
        """Return (+1/-1/0, is_choch, broken_pivot_idx)."""
        if self.high is not None and not self.high[2] and c[t] > self.high[0]:
            self.high[2] = True
            choch = self.trend == -1
            self.trend = 1
            return 1, choch, self.high[1]
        if self.low is not None and not self.low[2] and c[t] < self.low[0]:
            self.low[2] = True
            choch = self.trend == 1
            self.trend = -1
            return -1, choch, self.low[1]
        return 0, False, None


class SMCEngine:
    def __init__(self, df: pd.DataFrame, p: Params):
        self.p = p
        self.o = df["open"].to_numpy(float)
        self.h = df["high"].to_numpy(float)
        self.l = df["low"].to_numpy(float)
        self.c = df["close"].to_numpy(float)
        self.v = df["volume"].to_numpy(float)
        idx = df.index
        if idx.tz is None:
            idx = idx.tz_localize(p.data_tz)
        local = idx.tz_convert("Asia/Bangkok")
        hours = local.hour.to_numpy()
        kz = np.zeros(len(df), dtype=bool)
        for start, end in p.killzones:
            kz |= (hours >= start) & (hours < end)
        self.killzone = kz
        self.local_date = local.date

        self.swing = _Structure(p.swing_length)
        self.internal = _Structure(p.internal_length)
        self.obs: list[Zone] = []
        self.fvgs: list[Zone] = []
        self.int_highs: list[tuple[int, float]] = []
        self.int_lows: list[tuple[int, float]] = []
        self.bsl: list[float] = []
        self.ssl: list[float] = []
        self.last_ssl_sweep = -10**9
        self.last_bsl_sweep = -10**9
        self.range_high = np.nan
        self.range_low = np.nan

    # ------------------------------------------------------------------ helpers
    def _order_block(self, direction: int, pivot_idx: int, t: int) -> Zone | None:
        o, c, h, l = self.o, self.c, self.h, self.l
        lo = max(pivot_idx, 0)
        # last opposite-colour candle before the displacement that broke structure
        for k in range(t - 1, lo - 1, -1):
            if (direction == 1 and c[k] < o[k]) or (direction == -1 and c[k] > o[k]):
                return Zone(direction, l[k], h[k], t, "OB")
        if t - 1 < lo:
            return None
        seg = slice(lo, t)
        k = lo + (int(np.argmin(l[seg])) if direction == 1 else int(np.argmax(h[seg])))
        return Zone(direction, l[k], h[k], t, "OB")

    def _register_liquidity(self, pivots, new_price, levels, t, is_high):
        p = self.p
        pivots[:] = [(i, x) for i, x in pivots if t - i <= p.liq_lookback]
        tol = new_price * p.liq_tolerance_pct / 100
        cluster = [x for _, x in pivots if abs(x - new_price) <= tol]
        if len(cluster) >= p.liq_min_touches:
            level = max(cluster) if is_high else min(cluster)
            if all(abs(level - x) > tol for x in levels):
                levels.append(level)

    def _liquidity_targets(self, price: float):
        """Resting liquidity a trade could target: equal-high/low pools (BSL/SSL),
        the swing range extremes and the unbroken internal structure high/low."""
        up = [(x, "BSL") for x in self.bsl]
        down = [(x, "SSL") for x in self.ssl]
        if np.isfinite(self.range_high):
            up.append((float(self.range_high), "SWING_HIGH"))
        if np.isfinite(self.range_low):
            down.append((float(self.range_low), "SWING_LOW"))
        ih, il = self.internal.high, self.internal.low
        if ih is not None and not ih[2]:
            up.append((float(ih[0]), "INT_HIGH"))
        if il is not None and not il[2]:
            down.append((float(il[0]), "INT_LOW"))
        up = sorted({(x, lab) for x, lab in up if x > price})
        down = sorted({(x, lab) for x, lab in down if x < price}, reverse=True)
        return up, down

    # --------------------------------------------------------------------- step
    def step(self, t: int) -> Features:
        p, o, h, l, c, v = self.p, self.o, self.h, self.l, self.c, self.v
        f = Features(in_killzone=bool(self.killzone[t]))
        f.vol_spike = bool(t >= 1 and v[t] > p.vol_spike_mult * v[t - 1])

        # ---- pivots (confirmed now) -> liquidity pools, PD range
        _ph, _pl = self.swing.pivot(h, l, t)
        if self.swing.high is not None:
            self.range_high = max(self.swing.high[0], float(h[self.swing.high[1]:t + 1].max()))
        if self.swing.low is not None:
            self.range_low = min(self.swing.low[0], float(l[self.swing.low[1]:t + 1].min()))
        iph, ipl = self.internal.pivot(h, l, t)
        if iph is not None:
            self.int_highs.append(iph)
            self._register_liquidity(self.int_highs, iph[1], self.bsl, t, True)
        if ipl is not None:
            self.int_lows.append(ipl)
            self._register_liquidity(self.int_lows, ipl[1], self.ssl, t, False)

        # ---- liquidity sweeps
        keep = []
        for lvl in self.bsl:
            if h[t] > lvl:
                if c[t] < lvl or not p.sweep_requires_close_back:
                    self.last_bsl_sweep = t
                continue  # swept or broken: remove
            keep.append(lvl)
        self.bsl = keep
        keep = []
        for lvl in self.ssl:
            if l[t] < lvl:
                if c[t] > lvl or not p.sweep_requires_close_back:
                    self.last_ssl_sweep = t
                continue
            keep.append(lvl)
        self.ssl = keep
        f.bsl_swept = t - self.last_bsl_sweep <= p.sweep_memory_bars
        f.ssl_swept = t - self.last_ssl_sweep <= p.sweep_memory_bars
        f.bsl_levels, f.ssl_levels = list(self.bsl), list(self.ssl)

        # ---- zone touches (zones that existed before this bar)
        for z in self.obs + self.fvgs:
            if z.direction == 1 and l[t] <= z.top and c[t] >= z.bottom:
                if z.kind == "FVG" and l[t] > z.mid:
                    continue
                if f.bull_zone is None or z.kind == "OB":
                    f.bull_zone = z
            if z.direction == -1 and h[t] >= z.bottom and c[t] <= z.top:
                if z.kind == "FVG" and h[t] < z.mid:
                    continue
                if f.bear_zone is None or z.kind == "OB":
                    f.bear_zone = z
        f.near_bull_ob = any(z.direction == 1 and l[t] <= z.top and c[t] >= z.bottom for z in self.obs)
        f.near_bear_ob = any(z.direction == -1 and h[t] >= z.bottom and c[t] <= z.top for z in self.obs)

        # ---- mitigate / expire zones
        self.obs = [z for z in self.obs
                    if not ((z.direction == 1 and c[t] < z.bottom) or (z.direction == -1 and c[t] > z.top))]
        self.fvgs = [z for z in self.fvgs
                     if t - z.created <= p.fvg_extension_bars
                     and not ((z.direction == 1 and l[t] <= z.mid) or (z.direction == -1 and h[t] >= z.mid))]

        # ---- structure breaks
        ev, _choch, _piv = self.swing.breaks(c, t)
        f.swing_event = ev
        iev, ichoch, ipiv = self.internal.breaks(c, t)
        f.internal_event, f.internal_choch = iev, ichoch
        if iev != 0 and ipiv is not None:
            ob = self._order_block(iev, ipiv, t)
            if ob is not None:
                self.obs.append(ob)
                self.obs = self.obs[-p.max_ob:]
        f.swing_trend = self.swing.trend

        # ---- new FVG formed by bars t-2, t-1, t
        if t >= 2:
            min_size = p.min_fvg_size_points * p.point
            vol_ok = (not p.fvg_use_volume) or v[t - 1] > p.vol_spike_mult * v[t - 2] or v[t - 1] > v[t - 2:t + 1].mean()
            if vol_ok and l[t] - h[t - 2] >= min_size:
                self.fvgs.append(Zone(1, h[t - 2], l[t], t, "FVG"))
            elif vol_ok and l[t - 2] - h[t] >= min_size:
                self.fvgs.append(Zone(-1, h[t], l[t - 2], t, "FVG"))
            self.fvgs = self.fvgs[-p.max_fvg:]

        # ---- premium / discount
        f.range_high, f.range_low = self.range_high, self.range_low
        f.liq_up, f.liq_down = self._liquidity_targets(c[t])
        rng = self.range_high - self.range_low
        if np.isfinite(rng) and rng > 0:
            f.pd = float(np.clip((c[t] - self.range_low) / rng, 0.0, 1.0))
        return f
