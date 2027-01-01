import numpy as np
import pandas as pd
import pytest

from tk2 import backtest as bt
from tk2.config import Params
from tk2.data import load_csv, resample, synthetic
from tk2.patterns import detect_duo, detect_solo, detect_trio
from tk2.smc import SMCEngine
from tk2.strategy import Signal


def bars(rows, start="2024-01-02 07:00", freq="15min"):
    """rows: list of (open, high, low, close[, volume])."""
    rows = [r if len(r) == 5 else (*r, 100.0) for r in rows]
    idx = pd.date_range(start, periods=len(rows), freq=freq, tz="UTC")
    return pd.DataFrame(rows, columns=["open", "high", "low", "close", "volume"], index=idx)


def arr(df):
    return [df[c].to_numpy(float) for c in ("open", "high", "low", "close", "volume")]


def downtrend(n=6, start=2010.0, step=2.0):
    out, px = [], start
    for _ in range(n):
        out.append((px, px + 0.3, px - step - 0.3, px - step))
        px -= step
    return out, px


def uptrend(n=6, start=1990.0, step=2.0):
    out, px = [], start
    for _ in range(n):
        out.append((px, px + step + 0.3, px - 0.3, px + step))
        px += step
    return out, px


# ---------------------------------------------------------------- data
def test_load_mt5_export(tmp_path):
    f = tmp_path / "x.csv"
    f.write_text("<DATE>\t<TIME>\t<OPEN>\t<HIGH>\t<LOW>\t<CLOSE>\t<TICKVOL>\t<VOL>\t<SPREAD>\n"
                 "2024.01.02\t10:00:00\t2060.1\t2061.0\t2059.5\t2060.8\t120\t0\t20\n"
                 "2024.01.02\t10:15:00\t2060.8\t2062.0\t2060.0\t2061.5\t150\t0\t20\n")
    df = load_csv(str(f), tz="Etc/GMT-2")
    assert list(df.columns) == ["open", "high", "low", "close", "volume"]
    assert df.index[0] == pd.Timestamp("2024-01-02 08:00", tz="UTC")
    assert df["volume"].tolist() == [120, 150]


def test_load_generic_and_resample(tmp_path):
    f = tmp_path / "g.csv"
    f.write_text("time,open,high,low,close,volume\n"
                 "2024-01-02 10:00,1,3,0.5,2,10\n2024-01-02 10:05,2,4,1,3,20\n2024-01-02 10:10,3,3.5,2,2.5,5\n")
    df = resample(load_csv(str(f)), "15min")
    assert len(df) == 1
    row = df.iloc[0]
    assert (row.open, row.high, row.low, row.close, row.volume) == (1, 4, 0.5, 2.5, 35)


# ---------------------------------------------------------------- patterns
def test_hammer_after_decline():
    rows, px = downtrend()
    rows.append((px, px + 0.45, px - 3.0, px + 0.4))   # body 0.4, lower wick 3.0, upper wick 0.05
    o, h, l, c, v = arr(bars(rows))
    pat = detect_solo(o, h, l, c, len(rows) - 1, Params())
    assert pat is not None and pat.name == "Hammer" and pat.direction == 1 and pat.grade == "B"
    assert detect_solo(o, h, l, c, len(rows) - 1, Params(), at_zone=True).grade == "A"


def test_hammer_needs_prior_decline():
    rows, px = uptrend()
    rows.append((px, px + 0.45, px - 3.0, px + 0.4))
    o, h, l, c, v = arr(bars(rows))
    pat = detect_solo(o, h, l, c, len(rows) - 1, Params())
    assert pat is None or pat.name != "Hammer"


def test_bullish_engulfing():
    rows, px = downtrend()
    rows.append((px, px + 0.2, px - 1.2, px - 1.0, 100))      # red
    rows.append((px - 1.1, px + 1.5, px - 1.3, px + 1.2, 300))  # green engulfs body and range
    o, h, l, c, v = arr(bars(rows))
    pat = detect_duo(o, h, l, c, v, len(rows) - 1, Params())
    assert pat.name == "Bullish Engulfing" and pat.grade == "B"
    assert detect_duo(o, h, l, c, v, len(rows) - 1, Params(), at_zone=True).grade == "A"


def test_morning_star_50pct_rule():
    rows, px = downtrend()
    rows.append((px, px + 0.2, px - 4.2, px - 4.0))            # big red: body 4
    rows.append((px - 4.3, px - 4.0, px - 4.8, px - 4.5))      # small body, gapped below
    good = rows + [(px - 4.4, px - 1.0, px - 4.5, px - 1.5)]   # closes above candle-1 body midpoint (px-2)
    o, h, l, c, v = arr(bars(good))
    pat = detect_trio(o, h, l, c, v, len(good) - 1, Params())
    assert pat.name.startswith("Morning Star") and pat.grade == "B"
    weak = rows + [(px - 4.4, px - 2.5, px - 4.5, px - 2.6)]   # fails to reach 50% -> grade C
    o, h, l, c, v = arr(bars(weak))
    assert detect_trio(o, h, l, c, v, len(weak) - 1, Params()).grade == "C"


# ---------------------------------------------------------------- SMC engine
def test_bullish_fvg_created_and_touched():
    p = Params(fvg_use_volume=False, min_fvg_size_points=50)
    rows = [(2000, 2001, 1999, 2000.5)] * 3 + [
        (2000.5, 2001.0, 2000.0, 2000.8),   # t=3: high 2001.0
        (2000.8, 2004.0, 2000.7, 2003.8),   # t=4: displacement
        (2003.8, 2004.5, 2002.0, 2004.2),   # t=5: low 2002.0 -> gap 2001.0..2002.0 (100 points)
        (2004.2, 2004.3, 2001.4, 2002.0),   # t=6: dips to 2001.4 <= mid 2001.5 -> touch
    ]
    eng = SMCEngine(bars(rows), p)
    feats = [eng.step(t) for t in range(len(rows))]
    assert any(z.kind == "FVG" and z.direction == 1 for z in [feats[6].bull_zone] if z)
    assert not eng.fvgs   # filled at midpoint -> removed


def test_killzone_bangkok_time():
    df = bars([(1, 1, 1, 1)] * 8, start="2024-01-02 06:30", freq="30min")  # 13:30..17:00 BKK
    eng = SMCEngine(df, Params())
    kz = [eng.step(t).in_killzone for t in range(len(df))]
    # 13:30 no, 14:00..16:30 yes, 17:00 no
    assert kz == [False, True, True, True, True, True, True, False]


def test_engine_has_no_lookahead():
    df = synthetic(1500, seed=3)
    p = Params()
    full = SMCEngine(df, p)
    full_feats = [full.step(t) for t in range(len(df))]
    for cut in (300, 777, 1499):
        part = SMCEngine(df.iloc[:cut + 1], p)
        for t in range(cut + 1):
            f = part.step(t)
        g = full_feats[cut]
        assert (f.swing_trend, f.internal_event, f.in_killzone, f.vol_spike, f.ssl_swept, f.bsl_swept) == \
               (g.swing_trend, g.internal_event, g.in_killzone, g.vol_spike, g.ssl_swept, g.bsl_swept)
        assert (np.isnan(f.pd) and np.isnan(g.pd)) or f.pd == pytest.approx(g.pd)
        assert (f.bull_zone is None) == (g.bull_zone is None)


# ---------------------------------------------------------------- backtester fills
class _OneSignal:
    """Strategy stub that emits a single signal at bar `at`."""

    def __init__(self, at, direction, stop, targets=()):
        self.at, self.direction, self.stop, self.targets = at, direction, stop, list(targets)

    def __call__(self, df, p):
        stub = self

        class S:
            def __init__(self):
                eng = SMCEngine(df, p)
                self.engine = eng
                self.o, self.h, self.l, self.c = eng.o, eng.h, eng.l, eng.c

            def on_bar(self, t):
                return Signal(t, stub.direction, stub.stop, 100, 5, "test", stub.targets) if t == stub.at else None
        return S()


def _run(monkeypatch, rows, at, d, stop, targets=(), **kw):
    monkeypatch.setattr(bt, "Strategy", _OneSignal(at, d, stop, targets))
    p = Params(spread=0.0, **kw)
    return bt.run(bars(rows), p)


def test_long_hits_tp1_then_tp2(monkeypatch):
    rows = [(2000, 2001, 1999, 2000)] * 2 + [
        (2000, 2000.5, 1999.5, 2000),   # entry bar open 2000, stop 1998 -> R = 2
        (2000, 2002.5, 1999.9, 2002),   # TP1 2002
        (2002, 2004.5, 2001.0, 2004),   # TP2 2004
    ]
    trades, curve = _run(monkeypatch, rows, at=1, d=1, stop=1998.0)
    t = trades[0]
    assert t.exit_reason == "TP2"
    assert t.r_multiple == pytest.approx(0.5 * 1 + 0.5 * 2)
    assert curve.iloc[-1] == pytest.approx(10_000 + 150)


def test_tp1_then_breakeven(monkeypatch):
    rows = [(2000, 2001, 1999, 2000)] * 2 + [
        (2000, 2000.5, 1999.5, 2000),
        (2000, 2002.5, 2000.5, 2002),   # TP1, stop -> 2000
        (2002, 2002.2, 1999.0, 1999.5), # back to entry -> BE
    ]
    trades, _ = _run(monkeypatch, rows, at=1, d=1, stop=1998.0)
    assert trades[0].exit_reason == "BE" and trades[0].r_multiple == pytest.approx(0.5)


def test_stop_assumed_first_when_bar_hits_both(monkeypatch):
    rows = [(2000, 2001, 1999, 2000)] * 2 + [(2000, 2005, 1997, 2003)]
    trades, _ = _run(monkeypatch, rows, at=1, d=1, stop=1998.0)
    assert trades[0].exit_reason == "SL" and trades[0].r_multiple == pytest.approx(-1)


def test_short_gap_through_stop_fills_at_open(monkeypatch):
    rows = [(2000, 2001, 1999, 2000)] * 2 + [
        (2000, 2000.5, 1999.5, 2000),   # short entry 2000, stop 2002
        (2003, 2004, 2002.5, 2003.5),   # gaps above stop -> fill 2003 = -1.5R
    ]
    trades, _ = _run(monkeypatch, rows, at=1, d=-1, stop=2002.0)
    assert trades[0].exit_reason == "SL" and trades[0].r_multiple == pytest.approx(-1.5)


def test_smoke_all_modes_run():
    df = synthetic(3000, seed=11)
    for m in ("smc", "pattern", "combined"):
        trades, curve = bt.run(df, Params(mode=m))
        assert len(curve) == len(df)
        assert all(abs(t.r_multiple) < 10 for t in trades)


# ---------------------------------------------------------------- liquidity take-profit
LIQ = Params(tp_mode="liquidity")


def test_plan_targets_r_mode_ignores_liquidity():
    assert bt.plan_targets(2000, 2, 1, [(2001, "BSL")], Params()) == (2002, 2004, "R")


def test_plan_targets_near_pool_becomes_tp1_and_far_pool_tp2():
    # R = 2: pool at 1.5 (0.75R) -> TP1, pool at 2007 (3.5R) -> TP2
    tp1, tp2, src = bt.plan_targets(2000, 2, 1, [(2001.5, "INT_HIGH"), (2007, "BSL")], LIQ)
    assert (tp1, tp2, src) == (2001.5, 2007, "INT_HIGH/BSL")


def test_plan_targets_short_and_fallbacks():
    # only liquidity at 1.5R below: TP1 stays 1R, TP2 = that pool (farthest beyond TP1)
    assert bt.plan_targets(2000, 2, -1, [(1997, "SSL")], LIQ) == (1998, 1997, "R/SSL")
    # pools too close (<0.5R) or too far (>5R) are ignored -> plain R targets
    assert bt.plan_targets(2000, 2, 1, [(2000.5, "BSL"), (2020, "SWING_HIGH")], LIQ) == (2002, 2004, "R")


def test_has_room_filter():
    p = Params(min_room_r=1.0)
    assert not bt.has_room(2000, 2, 1, [(2001, "BSL")], p)
    assert bt.has_room(2000, 2, 1, [(2003, "BSL")], p)
    assert bt.has_room(2000, 2, 1, [(2001, "BSL")], Params())   # off by default


def test_backtest_exits_at_liquidity_target(monkeypatch):
    rows = [(2000, 2001, 1999, 2000)] * 2 + [
        (2000, 2000.5, 1999.5, 2000),   # entry 2000, stop 1998 (R = 2)
        (2000, 2001.6, 1999.9, 2001.5), # INT_HIGH 2001.5 -> TP1 (0.75R)
        (2001.5, 2007.2, 2001.0, 2007), # BSL 2007 -> TP2 (3.5R)
    ]
    trades, _ = _run(monkeypatch, rows, at=1, d=1, stop=1998.0,
                     targets=[(2001.5, "INT_HIGH"), (2007, "BSL")], tp_mode="liquidity")
    t = trades[0]
    assert (t.exit_reason, t.tp1, t.tp2, t.tp_source) == ("TP2", 2001.5, 2007, "INT_HIGH/BSL")
    assert t.r_multiple == pytest.approx(0.5 * 0.75 + 0.5 * 3.5)


def test_engine_liquidity_targets_sorted_and_on_correct_side():
    df = synthetic(2000, seed=4)
    eng = SMCEngine(df, Params())
    c = df["close"].to_numpy()
    seen = 0
    for t in range(len(df)):
        f = eng.step(t)
        ups, downs = [x for x, _ in f.liq_up], [x for x, _ in f.liq_down]
        assert all(x > c[t] for x in ups) and ups == sorted(ups)
        assert all(x < c[t] for x in downs) and downs == sorted(downs, reverse=True)
        seen += bool(ups) + bool(downs)
    assert seen > 0
