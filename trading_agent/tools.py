"""LangChain tools + the agent graph."""
from __future__ import annotations

import functools
import time

from langchain.agents import create_agent
from langchain_core.tools import tool
from langchain_groq import ChatGroq

from config import settings
from trading_agent import state
from trading_agent.market import MarketData, PendingOrder

_market: MarketData | None = None


def market() -> MarketData:
    global _market
    if _market is None:
        _market = MarketData()
    return _market


def warmup() -> None:
    """Log in, load symbols, open the websocket. Called once when a call starts."""
    market().start()


def _fmt(x: float) -> str:
    return f"{x:,.2f}"


def _safe(fn):
    """Turn exceptions into short, speakable error strings (keeps the signature for @tool)."""
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except Exception as exc:  # noqa: BLE001
            print(f"[tool error] {fn.__name__}: {exc!r}")
            return f"Sorry, that failed: {exc}"
    return wrapper


# --------------------------------------------------------------------------- data tools
@tool
@_safe
def get_price(name: str) -> str:
    """Get the current traded price of an NSE stock or index.
    `name` is what the user said, e.g. 'infosys', 'tcs', 'nifty', 'bank nifty'."""
    m = market()
    inst = m.resolve(name)
    price, source = m.price(inst)
    tail = "" if source == "live" else " (last available price; the market may be closed)"
    return f"{inst.name} is at {_fmt(price)} rupees{tail}."


@tool
@_safe
def get_vwap(name: str) -> str:
    """Get the VWAP (volume weighted average price) of an NSE stock. Not available for indices."""
    m = market()
    inst = m.resolve(name)
    res = m.vwap(inst)
    if res is None:
        return f"VWAP isn't available for {inst.name} because indices have no traded volume."
    value, note = res
    return f"{inst.name}: {note} is {_fmt(value)} rupees."


@tool
@_safe
def get_ema(name: str, periods: str = "10,50,200", interval: str = "ONE_DAY") -> str:
    """Get exponential moving average (EMA) values for a stock or index.
    `periods` is a comma separated list, default '10,50,200'.
    `interval` is one of ONE_MINUTE, THREE_MINUTE, FIVE_MINUTE, TEN_MINUTE, FIFTEEN_MINUTE,
    THIRTY_MINUTE, ONE_HOUR, ONE_DAY (default ONE_DAY = daily chart)."""
    m = market()
    inst = m.resolve(name)
    plist = [int(p) for p in periods.replace(" ", "").split(",") if p]
    values = m.ema(inst, plist, interval)
    parts = []
    for p in plist:
        v = values[p]
        parts.append(f"{p} EMA is {_fmt(v)}" if v is not None else f"{p} EMA has too little history")
    label = "daily" if interval.upper() == "ONE_DAY" else interval.lower().replace("_", " ")
    return f"{inst.name} ({label} chart): " + ", ".join(parts) + "."


@tool
@_safe
def get_previous_close(name: str) -> str:
    """Get the closing price of the previous completed trading session ('yesterday's close')."""
    m = market()
    inst = m.resolve(name)
    res = m.previous_close(inst)
    if res is None:
        return f"No previous close found for {inst.name}."
    day, close = res
    return f"{inst.name} closed at {_fmt(close)} rupees on {day:%A, %d %B}."


# --------------------------------------------------------------------------- order tools
@tool
@_safe
def prepare_order(name: str, quantity: int, side: str = "BUY",
                  order_type: str = "MARKET", limit_price: float = 0.0) -> str:
    """STEP 1 of placing an order. Validates and stores the order but does NOT send it.
    `side` is BUY or SELL. `order_type` is MARKET or LIMIT (LIMIT needs limit_price).
    After this, read the order back to the user and wait for their spoken yes."""
    m = market()
    inst = m.resolve(name)
    side = side.upper().strip()
    order_type = order_type.upper().strip()

    if inst.is_index:
        return f"{inst.name} is an index and can't be traded directly."
    if side not in ("BUY", "SELL"):
        return "Side must be buy or sell."
    if order_type not in ("MARKET", "LIMIT"):
        return "Order type must be market or limit."
    if order_type == "LIMIT" and limit_price <= 0:
        return "A limit order needs a limit price."
    if quantity <= 0:
        return "Quantity must be at least one."
    if quantity > settings.max_order_qty:
        return f"Safety limit: I can only place up to {settings.max_order_qty} shares per order."

    price, _ = m.price(inst)
    ref = limit_price if order_type == "LIMIT" else price
    value = ref * quantity
    if value > settings.max_order_value_inr:
        return (f"Safety limit: that order is about {_fmt(value)} rupees, above the "
                f"{_fmt(settings.max_order_value_inr)} rupee limit.")

    m.pending = PendingOrder(inst, side, quantity, order_type, limit_price, price,
                             state.user_turns, time.time())
    how = "at market price" if order_type == "MARKET" else f"at a limit of {_fmt(limit_price)} rupees"
    mode = "This is a practice run, no real order will be sent. " if settings.dry_run else ""
    return (f"{mode}Order ready: {side} {quantity} share(s) of {inst.name} {how}. "
            f"Current price is {_fmt(price)}, so roughly {_fmt(value)} rupees. "
            f"Ask the user to say yes to confirm, and WAIT for their reply.")


@tool
@_safe
def confirm_order() -> str:
    """STEP 2: send the order stored by prepare_order. Only call this AFTER the user has
    clearly said yes in a NEW spoken turn."""
    m = market()
    p = m.pending
    if p is None:
        return "There is no pending order to confirm."
    if state.user_turns <= p.turn:
        return "The user hasn't answered yet. Read the order back and wait for their yes."
    if time.time() - p.created > 120:
        m.pending = None
        return "That order expired. Please ask again."
    m.pending = None
    order_id = m.place_order(p)
    kind = "Practice order recorded" if settings.dry_run else "Order placed"
    return f"{kind}: {p.side} {p.qty} {p.inst.name}. Order id {order_id}."


@tool
@_safe
def cancel_pending_order() -> str:
    """Discard the order prepared by prepare_order (user said no / changed their mind)."""
    market().pending = None
    return "Okay, I've cancelled that order."


SYSTEM_PROMPT = (
    "You are a calm, concise voice assistant for an Indian stock trader using Angel One.\n"
    "\n"
    "DATA RULES:\n"
    "- ALWAYS use tools for prices, VWAP, EMAs and previous close. NEVER guess or recall numbers.\n"
    "- get_price: live price. get_vwap: VWAP. get_ema: 10/50/200 EMA (daily by default; "
    "pass interval if the user names a timeframe). get_previous_close: yesterday's close.\n"
    "- If the user asks several things at once, call several tools.\n"
    "- Stocks and indices are NSE. 'Nifty' means Nifty 50.\n"
    "\n"
    "ORDER RULES (real money — be strict):\n"
    "- To buy or sell: call prepare_order, then read it back in one short sentence "
    "(side, quantity, stock, price type) and ask 'Shall I place it?'. STOP and wait.\n"
    "- Call confirm_order ONLY after the user clearly says yes/confirm in their next message.\n"
    "- If they say no, wait, or change anything, call cancel_pending_order.\n"
    "- Never place an order the user did not ask for. If quantity is missing, ask.\n"
    "\n"
    "STYLE:\n"
    "- This is a voice call. Keep answers to one or two short sentences.\n"
    "- Say prices naturally, e.g. 'one thousand five hundred twenty three rupees forty paise'. "
    "No tables, bullets or symbols.\n"
    "- You are not a financial advisor; don't give buy/sell recommendations. "
    "If asked for advice, say you can only report data and place orders the user decides on.\n"
)

ALL_TOOLS = [
    get_price,
    get_vwap,
    get_ema,
    get_previous_close,
    prepare_order,
    confirm_order,
    cancel_pending_order,
]

llm = ChatGroq(model=settings.groq_model, temperature=0.0)
trading_agent = create_agent(model=llm, tools=ALL_TOOLS, system_prompt=SYSTEM_PROMPT)
