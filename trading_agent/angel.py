"""Angel One login + instrument (symbol -> token) lookup."""
from __future__ import annotations

import difflib
import json
import threading
import time
import urllib.request
from dataclasses import dataclass
from pathlib import Path

import pyotp
from SmartApi import SmartConnect

from config import settings

SCRIP_MASTER_URL = (
    "https://margincalculator.angelbroking.com/OpenAPI_File/files/OpenAPIScripMaster.json"
)
EQUITY_CACHE = Path("data/nse_equities.json")
SESSION_MAX_AGE_SEC = 6 * 3600  # Angel One logs everyone out around midnight; refresh early.


@dataclass(frozen=True)
class Instrument:
    exchange: str          # "NSE"
    token: str             # "1594"
    trading_symbol: str    # "INFY-EQ"
    name: str              # "INFY"
    is_index: bool = False

    @property
    def exchange_type(self) -> int:
        """Websocket exchangeType code."""
        return {"NSE": 1, "NFO": 2, "BSE": 3}.get(self.exchange, 1)


# Spoken name -> (exchange, token, trading symbol). Index tokens are fixed by Angel One.
INDEXES: dict[str, tuple[str, str, str]] = {
    "nifty": ("NSE", "99926000", "Nifty 50"),
    "nifty 50": ("NSE", "99926000", "Nifty 50"),
    "nifty fifty": ("NSE", "99926000", "Nifty 50"),
    "bank nifty": ("NSE", "99926009", "Nifty Bank"),
    "banknifty": ("NSE", "99926009", "Nifty Bank"),
    "nifty bank": ("NSE", "99926009", "Nifty Bank"),
}

# Company names people actually say -> NSE ticker. Add your own here.
ALIASES: dict[str, str] = {
    "infosys": "INFY",
    "infy": "INFY",
    "tcs": "TCS",
    "tata consultancy": "TCS",
    "tata consultancy services": "TCS",
    "reliance": "RELIANCE",
    "reliance industries": "RELIANCE",
    "hdfc bank": "HDFCBANK",
    "icici bank": "ICICIBANK",
    "sbi": "SBIN",
    "state bank": "SBIN",
    "state bank of india": "SBIN",
    "wipro": "WIPRO",
    "itc": "ITC",
    "tata motors": "TATAMOTORS",
    "tata steel": "TATASTEEL",
    "l and t": "LT",
    "larsen": "LT",
    "axis bank": "AXISBANK",
    "kotak bank": "KOTAKBANK",
    "kotak mahindra": "KOTAKBANK",
    "bharti airtel": "BHARTIARTL",
    "airtel": "BHARTIARTL",
    "hcl tech": "HCLTECH",
    "hcl": "HCLTECH",
    "maruti": "MARUTI",
    "asian paints": "ASIANPAINT",
}


class AngelSession:
    """Thread-safe SmartConnect session that logs in with TOTP and refreshes itself."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.api: SmartConnect | None = None
        self.jwt_token: str = ""
        self.feed_token: str = ""
        self._logged_at = 0.0

    def login(self) -> None:
        api = SmartConnect(api_key=settings.angel_api_key)
        totp = pyotp.TOTP(settings.angel_totp_secret.replace(" ", "")).now()
        data = api.generateSession(settings.angel_client_code, settings.angel_pin, totp)
        if not data or not data.get("status"):
            msg = data.get("message") if isinstance(data, dict) else "no response"
            raise RuntimeError(f"Angel One login failed: {msg}")
        self.api = api
        self.jwt_token = data["data"]["jwtToken"]
        self.feed_token = data["data"]["feedToken"]
        self._logged_at = time.time()
        print("[OK] Logged in to Angel One")

    def ensure(self) -> SmartConnect:
        with self._lock:
            if self.api is None or time.time() - self._logged_at > SESSION_MAX_AGE_SEC:
                self.login()
            assert self.api is not None
            return self.api

    def relogin(self) -> SmartConnect:
        with self._lock:
            self.login()
            assert self.api is not None
            return self.api


class Instruments:
    """Resolves things people say ("infosys", "nifty") to Angel One instruments."""

    def __init__(self) -> None:
        self._equities: list[dict] | None = None
        self._by_name: dict[str, dict] = {}
        self._by_symbol: dict[str, dict] = {}
        self._lock = threading.Lock()

    def load(self) -> None:
        with self._lock:
            if self._equities is not None:
                return
            self._equities = self._load_equities()
            self._by_name = {e["name"].upper(): e for e in self._equities}
            self._by_symbol = {e["symbol"].upper(): e for e in self._equities}
            print(f"[OK] Loaded {len(self._equities)} NSE equities")

    @staticmethod
    def _load_equities() -> list[dict]:
        fresh = EQUITY_CACHE.exists() and time.time() - EQUITY_CACHE.stat().st_mtime < 86400
        if fresh:
            return json.loads(EQUITY_CACHE.read_text())
        try:
            with urllib.request.urlopen(SCRIP_MASTER_URL, timeout=90) as resp:
                raw = json.load(resp)
            eq = [
                {"token": x["token"], "symbol": x["symbol"], "name": x["name"]}
                for x in raw
                if x.get("exch_seg") == "NSE" and str(x.get("symbol", "")).endswith("-EQ")
            ]
            EQUITY_CACHE.parent.mkdir(parents=True, exist_ok=True)
            EQUITY_CACHE.write_text(json.dumps(eq))
            return eq
        except Exception:
            if EQUITY_CACHE.exists():  # stale cache is better than nothing
                return json.loads(EQUITY_CACHE.read_text())
            raise

    def resolve(self, spoken: str) -> Instrument:
        self.load()
        q = " ".join(spoken.lower().replace("-", " ").replace(".", " ").split())

        if q in INDEXES:
            exch, token, sym = INDEXES[q]
            return Instrument(exch, token, sym, name=sym, is_index=True)

        ticker = ALIASES.get(q, q.upper().replace(" ", ""))
        hit = self._by_name.get(ticker) or self._by_symbol.get(ticker) or self._by_symbol.get(f"{ticker}-EQ")
        if not hit:
            close = difflib.get_close_matches(ticker, list(self._by_name), n=1, cutoff=0.8)
            hit = self._by_name[close[0]] if close else None
        if not hit:
            raise ValueError(f"I couldn't find a stock called '{spoken}' on NSE.")
        return Instrument("NSE", hit["token"], hit["symbol"], name=hit["name"])
