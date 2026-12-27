"""Pure indicator maths — no network, easy to unit-test."""
from __future__ import annotations

from datetime import date

import pandas as pd


def candles_to_df(raw: list[list]) -> pd.DataFrame:
    """Angel One candles: [timestamp, open, high, low, close, volume]."""
    df = pd.DataFrame(raw, columns=["ts", "open", "high", "low", "close", "volume"])
    df["ts"] = pd.to_datetime(df["ts"])
    for col in ("open", "high", "low", "close", "volume"):
        df[col] = pd.to_numeric(df[col])
    df["date"] = df["ts"].dt.date
    return df.sort_values("ts").reset_index(drop=True)


def ema_last(closes: pd.Series, period: int) -> float | None:
    """Latest EMA value (standard recursive EMA, alpha = 2/(period+1)).

    Returns None when there are fewer candles than the period.
    """
    if len(closes) < period:
        return None
    return float(closes.ewm(span=period, adjust=False).mean().iloc[-1])


def vwap_latest_session(df: pd.DataFrame) -> tuple[date, float] | None:
    """VWAP of the most recent trading day in an intraday candle frame."""
    if df.empty or df["volume"].sum() == 0:
        return None
    last_day = df["date"].iloc[-1]
    day = df[df["date"] == last_day]
    vol = day["volume"].sum()
    if vol == 0:
        return None
    typical = (day["high"] + day["low"] + day["close"]) / 3
    return last_day, float((typical * day["volume"]).sum() / vol)


def previous_close(daily: pd.DataFrame, today: date) -> tuple[date, float] | None:
    """Close of the last COMPLETED session strictly before `today`."""
    done = daily[daily["date"] < today]
    if done.empty:
        return None
    row = done.iloc[-1]
    return row["date"], float(row["close"])
