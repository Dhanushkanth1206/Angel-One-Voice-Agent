"""Test Angel One without any voice: python check_setup.py [stock]"""
import sys
import time

from trading_agent import tools

name = sys.argv[1] if len(sys.argv) > 1 else "infosys"

print("1) login + symbols + websocket ...")
tools.warmup()

for label, fn, args in [
    ("2) price", tools.get_price, {"name": "nifty"}),
    ("3) price", tools.get_price, {"name": name}),
    ("4) VWAP", tools.get_vwap, {"name": name}),
    ("5) EMAs", tools.get_ema, {"name": name}),
    ("6) previous close", tools.get_previous_close, {"name": name}),
]:
    print(label, "->", fn.invoke(args))

print("7) order flow (DRY_RUN must be true for this test)")
from config import settings
assert settings.dry_run, "Set DRY_RUN=true in .env before running this test"
print("  prepare:", tools.prepare_order.invoke({"name": name, "quantity": 1}))
from trading_agent import state
state.user_turns += 1  # pretend the user said "yes"
print("  confirm:", tools.confirm_order.invoke({}))
print("\nAll good ✅")
