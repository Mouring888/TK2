"""Loading OHLCV data (MT5 exports or generic CSV) and a synthetic generator for tests."""
from __future__ import annotations

import numpy as np
import pandas as pd

REQUIRED = ["open", "high", "low", "close", "volume"]


def _normalise_columns(df: pd.DataFrame) -> pd.DataFrame:
    df = df.rename(columns=lambda c: str(c).strip().strip("<>").lower())
    if "tickvol" in df.columns and "volume" not in df.columns:
        df = df.rename(columns={"tickvol": "volume"})
    elif "tickvol" in df.columns and "vol" in df.columns:
        df = df.drop(columns=["vol"]).rename(columns={"tickvol": "volume"})
    if "vol" in df.columns and "volume" not in df.columns:
        df = df.rename(columns={"vol": "volume"})
    return df


def load_csv(path: str, tz: str = "UTC") -> pd.DataFrame:
    """Load OHLCV bars.

    Supports:
    - MT5 "Export bars" files (tab separated, columns <DATE> <TIME> <OPEN> ... <TICKVOL>)
    - generic CSV with a `time`/`datetime`/`date` column plus open/high/low/close[/volume]

    Returns a DataFrame indexed by tz-aware timestamps (converted to UTC) with
    columns open, high, low, close, volume.
    """
    with open(path, "r", encoding="utf-8-sig") as fh:
        head = fh.readline()
    sep = "\t" if "\t" in head else ","
    df = _normalise_columns(pd.read_csv(path, sep=sep))

    if "date" in df.columns and "time" in df.columns:
        ts = pd.to_datetime(df["date"].astype(str) + " " + df["time"].astype(str))
    else:
        col = next((c for c in ("time", "datetime", "date", "timestamp") if c in df.columns), None)
        if col is None:
            raise ValueError(f"no time column found in {path}: {list(df.columns)}")
        ts = pd.to_datetime(df[col])

    if "volume" not in df.columns:
        df["volume"] = 1.0
    missing = [c for c in REQUIRED if c not in df.columns]
    if missing:
        raise ValueError(f"missing columns {missing} in {path}")

    out = df[REQUIRED].astype(float).copy()
    idx = pd.DatetimeIndex(ts)
    idx = idx.tz_localize(tz) if idx.tz is None else idx
    out.index = idx.tz_convert("UTC")
    out = out[~out.index.duplicated()].sort_index()
    return out


def resample(df: pd.DataFrame, rule: str) -> pd.DataFrame:
    """Resample bars to a higher timeframe, e.g. rule='15min' or '1h'."""
    agg = {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"}
    return df.resample(rule, label="left", closed="left").agg(agg).dropna()


def synthetic(n: int = 20_000, freq: str = "15min", seed: int = 7, start_price: float = 2000.0) -> pd.DataFrame:
    """Random-walk gold-like bars with trending regimes. For smoke tests only:
    results on this data say nothing about the real market."""
    rng = np.random.default_rng(seed)
    drift = np.zeros(n)
    i = 0
    while i < n:
        length = int(rng.integers(100, 600))
        drift[i:i + length] = rng.normal(0, 0.15)
        i += length
    vol = 1.2 * np.exp(rng.normal(0, 0.35, n))
    rets = drift + rng.normal(0, 1, n) * vol
    close = start_price + np.cumsum(rets)
    open_ = np.concatenate([[start_price], close[:-1]]) + rng.normal(0, 0.05, n)
    wick_hi = np.abs(rng.normal(0, 0.8, n)) * vol
    wick_lo = np.abs(rng.normal(0, 0.8, n)) * vol
    high = np.maximum(open_, close) + wick_hi
    low = np.minimum(open_, close) - wick_lo
    volume = (1000 * vol * np.exp(rng.normal(0, 0.4, n))).round()
    idx = pd.date_range("2024-01-01", periods=n, freq=freq, tz="UTC")
    return pd.DataFrame({"open": open_, "high": high, "low": low, "close": close, "volume": volume}, index=idx)
