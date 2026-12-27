"""Everything that talks to Angel One: prices, candles, indicators, orders."""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pandas as pd

from config import settings
from trading_agent import indicators as ind
from trading_agent.angel import AngelSession, Instrument, Instruments
from trading_agent.stream import MarketStream

IST = ZoneInfo("Asia/Kolkata")

# How many calendar days of candles to request per interval (stays inside Angel One limits
# while giving enough bars for a 200-period EMA).
LOOKBACK_DAYS = {
    "ONE_MINUTE": 10,
    "THREE_MINUTE": 15,
    "FIVE_MINUTE": 25,
    "TEN_MINUTE": 30,
    "FIFTEEN_MINUTE": 60,
    "THIRTY_MINUTE": 90,
    "ONE_HOUR": 150,
    "ONE_DAY": 450,
}


@dataclass
class PendingOrder:
    inst: Instrument
    side: str
    qty: int
    order_type: str
    limit_price: float
    est_price: float
    turn: int
    created: float


class MarketData:
    def __init__(self) -> None:
        self.session = AngelSession()
        self.instruments = Instruments()
        self.stream: MarketStream | None = None
        self.pending: PendingOrder | None = None
        self._candles: dict[tuple[str, str], tuple[float, pd.DataFrame]] = {}
        self._start_lock = threading.Lock()

    # ------------------------------------------------------------------ startup
    def start(self) -> None:
        with self._start_lock:
            self.session.ensure()
            self.instruments.load()
            if self.stream is None:
                self.stream = MarketStream(self.session)
                self.stream.start()

    def resolve(self, spoken: str) -> Instrument:
        self.start()
        return self.instruments.resolve(spoken)

    # ------------------------------------------------------------------ prices
    def price(self, inst: Instrument) -> tuple[float, str]:
        """Returns (price, source) where source is 'live' or 'last'."""
        self.start()
        assert self.stream is not None
        self.stream.subscribe(inst)
        tick = self.stream.wait_tick(inst, timeout=2.5)
        if tick and time.time() - tick["ts"] < 60:
            return tick["ltp"], "live"
        resp = self._call(lambda api: api.ltpData(inst.exchange, inst.trading_symbol, inst.token))
        return float(resp["data"]["ltp"]), "last"

    def _call(self, fn):
        """Call the REST API; retry once (re-login on auth errors, short pause on rate limits)."""
        api = self.session.ensure()
        for attempt in (1, 2):
            try:
                resp = fn(api)
                if isinstance(resp, dict) and resp.get("status") is False:
                    raise RuntimeError(resp.get("message") or "Angel One returned an error")
                return resp
            except Exception as exc:
                if attempt == 2:
                    raise
                text = str(exc).lower()
                if "token" in text or "session" in text or "ag8001" in text or "ag8002" in text:
                    api = self.session.relogin()
                else:
                    time.sleep(1.2)

    # ------------------------------------------------------------------ candles
    def candles(self, inst: Instrument, interval: str) -> pd.DataFrame:
        interval = interval.upper()
        if interval not in LOOKBACK_DAYS:
            raise ValueError(f"Unsupported interval {interval}. Use one of {', '.join(LOOKBACK_DAYS)}.")
        key = (inst.token, interval)
        cached = self._candles.get(key)
        if cached and time.time() - cached[0] < 45:
            return cached[1]
        now = datetime.now(IST)
        params = {
            "exchange": inst.exchange,
            "symboltoken": inst.token,
            "interval": interval,
            "fromdate": (now - timedelta(days=LOOKBACK_DAYS[interval])).strftime("%Y-%m-%d %H:%M"),
            "todate": now.strftime("%Y-%m-%d %H:%M"),
        }
        self.start()
        resp = self._call(lambda api: api.getCandleData(params))
        data = resp.get("data") if isinstance(resp, dict) else None
        if not data:
            raise RuntimeError("Angel One returned no candle data.")
        df = ind.candles_to_df(data)
        self._candles[key] = (time.time(), df)
        return df

    # ------------------------------------------------------------------ indicators
    def ema(self, inst: Instrument, periods: list[int], interval: str) -> dict[int, float | None]:
        closes = self.candles(inst, interval)["close"]
        return {p: ind.ema_last(closes, p) for p in periods}

    def vwap(self, inst: Instrument) -> tuple[float, str] | None:
        """(vwap, note). None for indices (no volume)."""
        if inst.is_index:
            return None
        self.start()
        assert self.stream is not None
        self.stream.subscribe(inst)
        tick = self.stream.wait_tick(inst, timeout=2.5)
        if tick and tick.get("atp") and time.time() - tick["ts"] < 60:
            return tick["atp"], "today's live VWAP"
        res = ind.vwap_latest_session(self.candles(inst, "FIVE_MINUTE"))
        if res is None:
            return None
        day, value = res
        today = datetime.now(IST).date()
        note = "today's VWAP" if day == today else f"VWAP of the last session, {day:%d %B}"
        return value, note

    def previous_close(self, inst: Instrument):
        daily = self.candles(inst, "ONE_DAY")
        return ind.previous_close(daily, datetime.now(IST).date())

    # ------------------------------------------------------------------ orders
    def place_order(self, p: PendingOrder) -> str:
        if settings.dry_run:
            return f"SIMULATED-{int(time.time())}"
        params = {
            "variety": "NORMAL",
            "tradingsymbol": p.inst.trading_symbol,
            "symboltoken": p.inst.token,
            "transactiontype": p.side,
            "exchange": p.inst.exchange,
            "ordertype": p.order_type,
            "producttype": settings.default_product_type.upper(),
            "duration": "DAY",
            "price": "0" if p.order_type == "MARKET" else f"{p.limit_price:.2f}",
            "squareoff": "0",
            "stoploss": "0",
            "quantity": str(p.qty),
        }
        api = self.session.ensure()
        resp = api.placeOrderFullResponse(params)
        if not resp or not resp.get("status"):
            raise RuntimeError(resp.get("message") if isinstance(resp, dict) else "order rejected")
        return str(resp["data"]["orderid"])
