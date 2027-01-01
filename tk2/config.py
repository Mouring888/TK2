"""Strategy parameters. Defaults follow docs/strategy-spec.md section 7."""
from __future__ import annotations

from dataclasses import dataclass, field, asdict


@dataclass
class Params:
    # --- data / instrument ---
    data_tz: str = "UTC"            # timezone of the CSV timestamps (XM MT5 server is usually "Etc/GMT-2"/"Etc/GMT-3")
    point: float = 0.01             # price size of one point for XAUUSD
    pip: float = 0.10               # price size of one pip ([TBD] confirm with broker)
    spread: float = 0.25            # round-trip cost in price units, charged on entry
    commission_per_unit: float = 0.0

    # --- structure [TBD] ---
    swing_length: int = 50
    internal_length: int = 5

    # --- FVG [book] ---
    min_fvg_size_points: float = 50
    fvg_extension_bars: int = 20
    max_fvg: int = 10
    fvg_use_volume: bool = True

    # --- OB ---
    max_ob: int = 10

    # --- liquidity [book] ---
    liq_lookback: int = 100
    liq_min_touches: int = 3
    liq_tolerance_pct: float = 0.02
    sweep_requires_close_back: bool = True   # [TBD] wick-through + close back inside
    sweep_memory_bars: int = 5                # a sweep counts as trigger for N bars

    # --- premium / discount [book] ---
    discount_max: float = 0.25
    premium_min: float = 0.75

    # --- volume [book] ---
    vol_spike_mult: float = 1.5

    # --- kill zones, Asia/Bangkok hours [start, end) [book] ---
    killzones: tuple = ((14, 17), (20, 23))

    # --- score [inferred] ---
    w_structure: int = 30
    w_pd: int = 25
    w_ob: int = 20
    w_killzone: int = 15
    w_volume: int = 10
    min_score: int = 60
    min_factors: int = 3

    # --- candlestick patterns [book] ---
    max_body_ratio: float = 0.30
    min_wick_body: float = 2.0
    grade_a_wick_body: float = 3.0
    max_opp_wick_body: float = 0.5
    engulf_a_ratio: float = 1.5
    star_close_pct: float = 0.5
    prior_trend_bars: int = 5
    min_grade: str = "B"
    pattern_require_killzone: bool = True

    # --- risk [book] ---
    initial_equity: float = 10_000.0
    risk_pct: float = 1.0
    max_trades_per_day: int = 2

    # --- exits [book] ---
    tp1_r: float = 1.0
    tp2_r: float = 2.0
    tp1_close_pct: float = 0.5
    move_sl_be_after_tp1: bool = True
    sl_buffer_pips: float = 5
    tp_mode: str = "r"           # "r": fixed 1R/2R | "liquidity": target resting liquidity (spec 5.3)
    tp_min_r: float = 0.5        # ignore liquidity closer than this many R
    tp_max_r: float = 5.0        # ignore liquidity farther than this many R
    min_room_r: float = 0.0      # skip the trade if the nearest opposing liquidity is closer than this (0 = off)

    # --- mode ---
    mode: str = "smc"   # "smc" | "pattern" | "combined"

    extra: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)
