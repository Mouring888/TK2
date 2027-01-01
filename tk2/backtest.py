"""Bar-by-bar backtester (docs/strategy-spec.md sections 5, 6, 8).

Fill rules (conservative):
- Signals come from a bar's close; entry is at the next bar's open, plus spread.
- One position at a time; at most `max_trades_per_day` entries per Bangkok date.
- If a bar touches both the stop and a target, the stop is assumed hit first.
- A bar that gaps through the stop fills at its open.
- After TP1, `tp1_close_pct` of the position is closed and the stop moves to entry.
"""
from __future__ import annotations

import argparse
import json
from dataclasses import dataclass, asdict, fields

import numpy as np
import pandas as pd

from .config import Params
from .data import load_csv, resample, synthetic
from .strategy import Strategy


@dataclass
class Trade:
    entry_time: str
    exit_time: str
    direction: int
    entry: float
    stop: float
    tp1: float
    tp2: float
    units: float
    risk_usd: float
    pnl_usd: float
    r_multiple: float
    exit_reason: str
    reason: str
    tp_source: str = "R"


def plan_targets(entry: float, risk: float, d: int, targets, p: Params):
    """Return (tp1, tp2, source label) for a trade.

    tp_mode "r": tp1 = tp1_r R, tp2 = tp2_r R.
    tp_mode "liquidity" (spec 5.3), using resting liquidity between tp_min_r and tp_max_r:
      tp1 = the nearer of tp1_r R and the nearest liquidity;
      tp2 = the nearest liquidity at or beyond tp2_r R, else the farthest liquidity
            beyond tp1, else tp2_r R.
    """
    r_tp1, r_tp2 = entry + d * p.tp1_r * risk, entry + d * p.tp2_r * risk
    if p.tp_mode != "liquidity":
        return r_tp1, r_tp2, "R"
    dist = [((x - entry) * d / risk, x, lab) for x, lab in targets]
    dist = sorted(t for t in dist if p.tp_min_r <= t[0] <= p.tp_max_r)
    if not dist:
        return r_tp1, r_tp2, "R"
    first_r, first_px, first_lab = dist[0]
    if first_r < p.tp1_r:
        tp1, src1 = first_px, first_lab
    else:
        tp1, src1 = r_tp1, "R"
    tp1_r = (tp1 - entry) * d / risk
    beyond = [t for t in dist if t[0] >= p.tp2_r]
    further = [t for t in dist if t[0] > tp1_r]
    if beyond:
        _, tp2, src2 = beyond[0]
    elif further:
        _, tp2, src2 = further[-1]
    else:
        tp2, src2 = r_tp2, "R"
    return tp1, tp2, f"{src1}/{src2}"


def has_room(entry: float, risk: float, d: int, targets, p: Params) -> bool:
    """False if liquidity in the trade's direction sits closer than min_room_r R (spec 2.4 filter)."""
    if p.min_room_r <= 0:
        return True
    return all((x - entry) * d / risk >= p.min_room_r for x, _ in targets if (x - entry) * d > 0)


def run(df: pd.DataFrame, p: Params) -> tuple[list[Trade], pd.Series]:
    strat = Strategy(df, p)
    o, h, l, c = strat.o, strat.h, strat.l, strat.c
    dates = strat.engine.local_date
    times = df.index
    n = len(df)

    equity = p.initial_equity
    curve = np.full(n, np.nan)
    trades: list[Trade] = []
    per_day: dict = {}
    pos = None          # dict describing the open position
    pending = None      # Signal waiting for next bar open

    for t in range(n):
        # ---- enter pending signal at this bar's open
        if pending is not None and pos is None:
            d = pending.direction
            entry = o[t] + d * p.spread / 2
            risk_per_unit = (entry - pending.stop) * d
            day = dates[t]
            targets = getattr(pending, "targets", [])
            if risk_per_unit > 0 and per_day.get(day, 0) < p.max_trades_per_day \
                    and has_room(entry, risk_per_unit, d, targets, p):
                risk_usd = equity * p.risk_pct / 100
                units = risk_usd / risk_per_unit
                tp1, tp2, tp_src = plan_targets(entry, risk_per_unit, d, targets, p)
                pos = dict(d=d, entry=entry, stop=pending.stop, orig_stop=pending.stop,
                           tp1=tp1, tp2=tp2, tp_src=tp_src,
                           units=units, open_units=units, risk_usd=risk_usd, realised=-units * p.commission_per_unit,
                           t0=t, tp1_done=False, reason=pending.reason)
                per_day[day] = per_day.get(day, 0) + 1
        pending = None

        # ---- manage open position on this bar
        if pos is not None:
            d = pos["d"]
            exit_reason = None
            stop_hit = (l[t] <= pos["stop"]) if d == 1 else (h[t] >= pos["stop"])
            if stop_hit:
                gap = (o[t] < pos["stop"]) if d == 1 else (o[t] > pos["stop"])
                px = o[t] if gap else pos["stop"]
                pos["realised"] += (px - pos["entry"]) * d * pos["open_units"]
                exit_reason = "BE" if pos["tp1_done"] and pos["stop"] == pos["entry"] else "SL"
            else:
                if not pos["tp1_done"] and ((h[t] >= pos["tp1"]) if d == 1 else (l[t] <= pos["tp1"])):
                    part = pos["units"] * p.tp1_close_pct
                    pos["realised"] += (pos["tp1"] - pos["entry"]) * d * part
                    pos["open_units"] -= part
                    pos["tp1_done"] = True
                    if p.move_sl_be_after_tp1:
                        pos["stop"] = pos["entry"]
                if (h[t] >= pos["tp2"]) if d == 1 else (l[t] <= pos["tp2"]):
                    pos["realised"] += (pos["tp2"] - pos["entry"]) * d * pos["open_units"]
                    exit_reason = "TP2"
            if exit_reason is None and t == n - 1:
                pos["realised"] += (c[t] - pos["entry"]) * d * pos["open_units"]
                exit_reason = "EOD"
            if exit_reason is not None:
                equity += pos["realised"]
                trades.append(Trade(
                    entry_time=str(times[pos["t0"]]), exit_time=str(times[t]), direction=d,
                    entry=round(pos["entry"], 3), stop=round(pos["orig_stop"], 3),
                    tp1=round(pos["tp1"], 3), tp2=round(pos["tp2"], 3), units=round(pos["units"], 4),
                    risk_usd=round(pos["risk_usd"], 2), pnl_usd=round(pos["realised"], 2),
                    r_multiple=round(pos["realised"] / pos["risk_usd"], 3) if pos["risk_usd"] else 0.0,
                    exit_reason=exit_reason, reason=pos["reason"], tp_source=pos["tp_src"]))
                pos = None

        # ---- strategy sees this bar's close (always called to keep state in sync)
        sig = strat.on_bar(t)
        if sig is not None and pos is None and t < n - 1:
            pending = sig
        curve[t] = equity

    return trades, pd.Series(curve, index=times, name="equity")


def metrics(trades: list[Trade], curve: pd.Series, p: Params) -> dict:
    if not trades:
        return {"trades": 0}
    pnl = np.array([t.pnl_usd for t in trades])
    r = np.array([t.r_multiple for t in trades])
    wins, losses = pnl[pnl > 0], pnl[pnl < 0]
    peak = curve.cummax()
    dd = ((curve - peak) / peak).min()
    months = max((curve.index[-1] - curve.index[0]).days / 30.44, 1e-9)
    return {
        "trades": int(len(trades)),
        "trades_per_month": round(len(trades) / months, 2),
        "win_rate_pct": round(100 * len(wins) / len(trades), 2),
        "profit_factor": round(wins.sum() / -losses.sum(), 3) if len(losses) else float("inf"),
        "expectancy_r": round(float(r.mean()), 3),
        "avg_win_r": round(float(r[r > 0].mean()), 3) if (r > 0).any() else 0.0,
        "avg_loss_r": round(float(r[r < 0].mean()), 3) if (r < 0).any() else 0.0,
        "total_return_pct": round(100 * (curve.iloc[-1] / p.initial_equity - 1), 2),
        "max_drawdown_pct": round(100 * float(dd), 2),
        "exit_reasons": pd.Series([t.exit_reason for t in trades]).value_counts().to_dict(),
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description="Backtest the TK2 XAUUSD strategy")
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--csv", help="OHLCV CSV (MT5 export or generic)")
    src.add_argument("--synthetic", type=int, metavar="N", help="use N synthetic bars (smoke test only)")
    ap.add_argument("--tz", default="UTC", help="timezone of CSV timestamps, e.g. Etc/GMT-2 for XM server time")
    ap.add_argument("--tf", help="resample to this timeframe, e.g. 15min, 1h")
    ap.add_argument("--mode", default="smc", choices=["smc", "pattern", "combined", "all"])
    ap.add_argument("--set", action="append", default=[], metavar="KEY=VALUE", help="override a Params field")
    ap.add_argument("--trades-out", help="write trades CSV (suffix _<mode> added with --mode all)")
    args = ap.parse_args(argv)

    df = load_csv(args.csv, tz=args.tz) if args.csv else synthetic(args.synthetic)
    if args.tf:
        df = resample(df, args.tf)

    base = Params(data_tz="UTC")
    for kv in args.set:
        k, v = kv.split("=", 1)
        cur = getattr(base, k)
        setattr(base, k, type(cur)(v) if not isinstance(cur, bool) else v.lower() in ("1", "true", "yes"))

    modes = ["smc", "pattern", "combined"] if args.mode == "all" else [args.mode]
    report = {"bars": len(df), "from": str(df.index[0]), "to": str(df.index[-1]), "results": {}}
    for m in modes:
        p = Params(**{**base.to_dict(), "mode": m})
        trades, curve = run(df, p)
        report["results"][m] = metrics(trades, curve, p)
        if args.trades_out:
            out = args.trades_out if len(modes) == 1 else args.trades_out.replace(".csv", f"_{m}.csv")
            pd.DataFrame([asdict(t) for t in trades], columns=[f.name for f in fields(Trade)]).to_csv(out, index=False)
    print(json.dumps(report, indent=2, default=str))


if __name__ == "__main__":
    main()
