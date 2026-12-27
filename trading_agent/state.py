"""Tiny shared state between the voice layer and the tools."""

# Incremented by voice_agent/main.py every time the user finishes a spoken turn.
# confirm_order() refuses to run unless the user spoke AFTER the order was prepared,
# so the LLM can never prepare + confirm an order in the same breath.
user_turns: int = 0
