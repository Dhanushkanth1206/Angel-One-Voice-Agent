from datetime import date

import pandas as pd

from trading_agent import indicators as ind


def _daily(n):
    rows = [[f"2026-01-{(i % 28) + 1:02d}T00:00:00+05:30", 1, 1, 1, 100 + i, 10] for i in range(n)]
    df = ind.candles_to_df(rows)
    return df


def test_ema_needs_enough_history():
    assert ind.ema_last(pd.Series([1.0] * 5), 10) is None


def test_ema_constant_series():
    assert abs(ind.ema_last(pd.Series([50.0] * 300), 200) - 50.0) < 1e-9


def test_ema_matches_manual():
    s = pd.Series([1, 2, 3, 4, 5], dtype=float)
    alpha = 2 / (3 + 1)
    e = s.iloc[0]
    for x in s.iloc[1:]:
        e = alpha * x + (1 - alpha) * e
    assert abs(ind.ema_last(s, 3) - e) < 1e-9


def test_vwap_latest_session():
    raw = [
        ["2026-12-10T09:15:00+05:30", 10, 10, 10, 10, 1000],   # older day, ignored
        ["2026-12-11T09:15:00+05:30", 100, 102, 98, 100, 100],  # typical 100
        ["2026-12-11T09:20:00+05:30", 110, 112, 108, 110, 300],  # typical 110
    ]
    day, v = ind.vwap_latest_session(ind.candles_to_df(raw))
    assert day == date(2026, 12, 11)
    assert abs(v - (100 * 100 + 110 * 300) / 400) < 1e-9


def test_vwap_none_without_volume():
    raw = [["2026-12-11T09:15:00+05:30", 1, 1, 1, 1, 0]]
    assert ind.vwap_latest_session(ind.candles_to_df(raw)) is None


def test_previous_close_skips_today():
    raw = [
        ["2026-12-10T00:00:00+05:30", 1, 1, 1, 111, 1],
        ["2026-12-11T00:00:00+05:30", 1, 1, 1, 222, 1],
        ["2026-12-14T00:00:00+05:30", 1, 1, 1, 333, 1],  # today (in progress)
    ]
    day, close = ind.previous_close(ind.candles_to_df(raw), date(2026, 12, 14))
    assert (day, close) == (date(2026, 12, 11), 222.0)
