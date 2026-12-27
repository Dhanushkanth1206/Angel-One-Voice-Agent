"""Angel One SmartWebSocketV2 live feed, running in a background thread."""
from __future__ import annotations

import threading
import time

from SmartApi.smartWebSocketV2 import SmartWebSocketV2

from config import settings
from trading_agent.angel import AngelSession, Instrument

MODE_LTP = 1
MODE_QUOTE = 2  # adds average traded price (= exchange VWAP), volume, OHLC, prev close


class MarketStream:
    def __init__(self, session: AngelSession) -> None:
        self._session = session
        self._sws: SmartWebSocketV2 | None = None
        self._is_open = threading.Event()
        self._wanted: dict[tuple[int, str], int] = {}  # (exchange_type, token) -> mode
        self.ticks: dict[tuple[int, str], dict] = {}
        self._lock = threading.Lock()

    # ------------------------------------------------------------------ lifecycle
    def start(self) -> None:
        self._sws = SmartWebSocketV2(
            self._session.jwt_token,
            settings.angel_api_key,
            settings.angel_client_code,
            self._session.feed_token,
            max_retry_attempt=5,
        )
        self._sws.on_open = self._on_open
        self._sws.on_data = self._on_data
        self._sws.on_error = lambda ws, err: print(f"[WS error] {err}")
        self._sws.on_close = lambda ws: (self._is_open.clear(), print("[WS] closed"))
        threading.Thread(target=self._sws.connect, daemon=True, name="angel-ws").start()
        self._is_open.wait(timeout=10)

    def _on_open(self, wsapp) -> None:
        print("[OK] Angel One websocket connected")
        self._is_open.set()
        with self._lock:
            pending = dict(self._wanted)
        for (et, token), mode in pending.items():
            self._send_subscribe(et, token, mode)

    def _on_data(self, wsapp, message) -> None:
        if not isinstance(message, dict):
            return
        token = str(message.get("token", "")).strip("\"'\x00 ")
        et = message.get("exchange_type")
        ltp = message.get("last_traded_price")
        if not token or et is None or ltp is None:
            return
        tick = {"ltp": ltp / 100.0, "ts": time.time()}
        atp = message.get("average_traded_price")
        if atp:
            tick["atp"] = atp / 100.0
        vol = message.get("volume_trade_for_the_day")
        if vol:
            tick["volume"] = vol
        with self._lock:
            self.ticks.setdefault((et, token), {}).update(tick)

    # ------------------------------------------------------------------ public
    def _send_subscribe(self, et: int, token: str, mode: int) -> None:
        assert self._sws is not None
        self._sws.subscribe("voiceagent", mode, [{"exchangeType": et, "tokens": [token]}])

    def subscribe(self, inst: Instrument) -> None:
        key = (inst.exchange_type, inst.token)
        mode = MODE_LTP if inst.is_index else MODE_QUOTE
        with self._lock:
            if key in self._wanted:
                return
            self._wanted[key] = mode
        if self._is_open.is_set():
            self._send_subscribe(inst.exchange_type, inst.token, mode)

    def wait_tick(self, inst: Instrument, timeout: float = 2.5) -> dict | None:
        key = (inst.exchange_type, inst.token)
        end = time.time() + timeout
        while time.time() < end:
            with self._lock:
                tick = self.ticks.get(key)
            if tick:
                return dict(tick)
            time.sleep(0.1)
        return None

    def latest(self, inst: Instrument) -> dict | None:
        with self._lock:
            tick = self.ticks.get((inst.exchange_type, inst.token))
            return dict(tick) if tick else None
