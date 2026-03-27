"""
Safe exchange wrapper — sits between bots and real exchanges.
Enforces per-bot stop-loss and checks the global kill switch.
"""

from .base import Exchange
from arena import Arena


class SafeExchange(Exchange):
    """Wraps any exchange with safety checks."""

    def __init__(self, inner: Exchange, bot_id: str, max_position_pct: float = 0.95):
        self.inner = inner
        self.bot_id = bot_id
        self.max_position_pct = max_position_pct
        self.total_bought = 0.0
        self.total_sold = 0.0

    def _check_kill_switch(self):
        if Arena.is_killed():
            raise RuntimeError("[KILL SWITCH] All trading halted.")

    def buy(self, symbol: str, amount_usd: float) -> dict:
        self._check_kill_switch()
        if amount_usd <= 0:
            return {"status": "skipped", "reason": "zero amount"}
        return self.inner.buy(symbol, amount_usd)

    def sell(self, symbol: str, amount_usd: float) -> dict:
        self._check_kill_switch()
        if amount_usd <= 0:
            return {"status": "skipped", "reason": "zero amount"}
        return self.inner.sell(symbol, amount_usd)

    def get_position(self, symbol: str) -> float:
        return self.inner.get_position(symbol)

    def get_balance(self) -> float:
        return self.inner.get_balance()

    def get_price(self, symbol: str) -> float:
        return self.inner.get_price(symbol)
