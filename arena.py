"""
Arena — tracks all living bots, their P&L, and handles capital allocation.
The only brain in the system: feed winners, kill losers.
"""

import json
import time
import os
import threading
from dataclasses import dataclass, field, asdict
from typing import Optional
from bouncer import remove_fingerprint

DB_PATH = os.path.join(os.path.dirname(__file__), "bots", "arena.json")
KILL_SWITCH_PATH = os.path.join(os.path.dirname(__file__), "KILL_SWITCH")


@dataclass
class BotRecord:
    bot_id: str
    strategy_name: str
    source_url: str
    market: str  # "alpaca", "coinbase", "ibkr"
    allocation: float
    pnl: float = 0.0
    trades: int = 0
    created_at: float = field(default_factory=time.time)
    alive: bool = True
    module_path: str = ""  # path to the bot's .py file


class Arena:
    def __init__(self):
        self.bots: dict[str, BotRecord] = {}
        self._lock = threading.Lock()
        self._load()

    def _load(self):
        if os.path.exists(DB_PATH):
            with open(DB_PATH) as f:
                data = json.load(f)
            for bot_id, rec in data.items():
                self.bots[bot_id] = BotRecord(**rec)

    def _save(self):
        os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
        with open(DB_PATH, "w") as f:
            json.dump({k: asdict(v) for k, v in self.bots.items()}, f, indent=2)

    @staticmethod
    def is_killed() -> bool:
        """Global kill switch. Touch KILL_SWITCH file to halt all trading."""
        return os.path.exists(KILL_SWITCH_PATH)

    def register(self, bot: BotRecord):
        with self._lock:
            self.bots[bot.bot_id] = bot
            self._save()

    def update_pnl(self, bot_id: str, pnl: float, trades: int):
        with self._lock:
            if bot_id in self.bots:
                self.bots[bot_id].pnl = pnl
                self.bots[bot_id].trades = trades
                self._save()

    def get_living(self) -> list[BotRecord]:
        with self._lock:
            return [b for b in self.bots.values() if b.alive]

    def reap(self, kill_fraction: float = 0.25,
             min_trades: int = 50, max_drawdown: float = 0.80) -> list[str]:
        """
        Kill bots. Two rules:
        1. EMERGENCY KILL: bot lost >max_drawdown of its allocation (any time, any trade count)
        2. PERFORMANCE KILL: after min_trades, bottom kill_fraction% get culled

        A bot with <min_trades that hasn't blown up is PROTECTED. Let it play.
        """
        with self._lock:
            living = [b for b in self.bots.values() if b.alive]
            if len(living) < 3:
                return []

            killed = []

            # Rule 1: Emergency drawdown kills (no minimum trade requirement)
            for bot in living:
                if bot.allocation > 0 and bot.pnl < -(bot.allocation * max_drawdown):
                    bot.alive = False
                    killed.append(bot.bot_id)
                    remove_fingerprint(bot.bot_id)
                    print(f"[REAPER] DRAWDOWN KILL: {bot.bot_id} ({bot.strategy_name}) "
                          f"lost ${abs(bot.pnl):.2f} of ${bot.allocation:.2f}")

            # Rule 2: Performance kills (only bots with enough trades)
            eligible = [b for b in living if b.alive and b.trades >= min_trades]
            if len(eligible) >= 3:
                eligible.sort(key=lambda b: b.pnl)
                n_kill = max(1, int(len(eligible) * kill_fraction))
                for bot in eligible[:n_kill]:
                    bot.alive = False
                    killed.append(bot.bot_id)
                    remove_fingerprint(bot.bot_id)
                    print(f"[REAPER] PERFORMANCE KILL: {bot.bot_id} ({bot.strategy_name}) "
                          f"P&L: ${bot.pnl:+.2f} after {bot.trades} trades")

            protected = [b for b in living if b.alive and b.trades < min_trades]
            if protected:
                print(f"[REAPER] {len(protected)} bots protected (< {min_trades} trades)")

            self._save()
            return killed

    def get_freed_capital(self) -> float:
        """Capital from dead bots available for reallocation."""
        with self._lock:
            dead = [b for b in self.bots.values() if not b.alive]
            return sum(b.allocation + b.pnl for b in dead if (b.allocation + b.pnl) > 0)

    def allocate(self, total_bankroll: float) -> dict[str, float]:
        """Allocate capital proportionally to P&L ranking."""
        with self._lock:
            living = [b for b in self.bots.values() if b.alive]
            if not living:
                return {}

            living.sort(key=lambda b: b.pnl, reverse=True)
            n = len(living)
            weights = {b.bot_id: (n - i) for i, b in enumerate(living)}
            total_weight = sum(weights.values())

            alloc = {}
            for bot_id, w in weights.items():
                alloc[bot_id] = round(total_bankroll * w / total_weight, 2)
                self.bots[bot_id].allocation = alloc[bot_id]

            self._save()
            return alloc

    def status(self) -> str:
        with self._lock:
            living = [b for b in self.bots.values() if b.alive]
            dead = [b for b in self.bots.values() if not b.alive]
        lines = [f"=== ARENA: {len(living)} alive, {len(dead)} dead ==="]
        if Arena.is_killed():
            lines.append("  *** KILL SWITCH ACTIVE — ALL TRADING HALTED ***")
        for b in sorted(living, key=lambda x: x.pnl, reverse=True):
            marker = "+" if b.pnl >= 0 else "-"
            lines.append(f"  [{marker}] {b.strategy_name[:30]:30s} ${b.allocation:>7.2f} P&L: ${b.pnl:>+7.2f} ({b.trades} trades) [{b.market}]")
        return "\n".join(lines)
