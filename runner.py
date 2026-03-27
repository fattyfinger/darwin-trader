"""
Runner — the main loop.

1. Spawner shits out bots
2. Bots trade
3. Reaper kills the losers
4. Repeat
"""

import sys
import os
import time
import importlib.util
import threading
import subprocess

sys.path.insert(0, os.path.dirname(__file__))

from arena import Arena
from spawner import Spawner
from config import (TOTAL_BANKROLL, REAPER_INTERVAL_MINUTES, BOTTOM_KILL_PERCENT,
                     MIN_TRADES_BEFORE_JUDGE, MAX_DRAWDOWN_KILL)
from rni import RNI

BOT_DIR = os.path.join(os.path.dirname(__file__), "bots")


def get_exchange(market: str, bot_id: str):
    """Get the right exchange for a market, wrapped in safety layer."""
    from exchanges.safe_exchange import SafeExchange

    if market == "alpaca":
        from exchanges.alpaca_exchange import AlpacaExchange
        return SafeExchange(AlpacaExchange(), bot_id)
    elif market == "coinbase":
        from exchanges.coinbase_exchange import CoinbaseExchange
        return SafeExchange(CoinbaseExchange(), bot_id)
    elif market == "ibkr":
        from exchanges.ibkr_exchange import IBKRExchange
        return SafeExchange(IBKRExchange(), bot_id)
    else:
        raise ValueError(f"Unknown market: {market}")


def run_bot_sandboxed(bot_record, arena: Arena):
    """Run a bot in a subprocess for isolation."""
    try:
        # Run bot as separate process — can't steal keys or crash the main system
        result = subprocess.run(
            [sys.executable, bot_record.module_path],
            timeout=REAPER_INTERVAL_MINUTES * 60,
            capture_output=True,
            text=True,
            cwd=os.path.dirname(__file__),
        )
        if result.returncode != 0:
            print(f"[RUNNER] Bot {bot_record.bot_id} exited with error: {result.stderr[:200]}")
    except subprocess.TimeoutExpired:
        print(f"[RUNNER] Bot {bot_record.bot_id} timed out — will restart next cycle")
    except Exception as e:
        print(f"[RUNNER] Bot {bot_record.bot_id} crashed: {e}")


def run_bot_inprocess(bot_record, exchange):
    """Run a single bot in its own thread (less safe, but works without subprocess setup)."""
    try:
        spec = importlib.util.spec_from_file_location(bot_record.bot_id, bot_record.module_path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        mod.run(exchange, bot_record.allocation)
    except Exception as e:
        print(f"[RUNNER] Bot {bot_record.bot_id} crashed: {e}")


def reaper_loop(arena: Arena):
    """Periodically kill losers and reallocate."""
    while True:
        time.sleep(REAPER_INTERVAL_MINUTES * 60)
        if Arena.is_killed():
            print("\n[REAPER] Kill switch active. Skipping.")
            continue
        print("\n[REAPER] Evaluating...")
        killed = arena.reap(BOTTOM_KILL_PERCENT, MIN_TRADES_BEFORE_JUDGE, MAX_DRAWDOWN_KILL)
        if killed:
            print(f"[REAPER] Killed: {killed}")
        arena.allocate(TOTAL_BANKROLL)
        print(arena.status())


def main():
    print("=" * 60)
    print("  DARWIN TRADER")
    print("  Spawn. Trade. Die. Repeat.")
    print("=" * 60)

    # Check kill switch
    if Arena.is_killed():
        print("\n[RUNNER] KILL SWITCH is active. Remove darwin_trader/KILL_SWITCH to resume.")
        print("[RUNNER] Exiting.")
        return

    arena = Arena()
    spawner = Spawner(arena)

    # Phase 1: Populate the arena with primordial strategies
    print("\n[PHASE 1] Spawning primordial bots...")
    spawner.spawn_simple_strategies()
    print(arena.status())

    # Phase 2: Start the reaper in a background thread
    print("\n[PHASE 2] Starting reaper...")
    reaper_thread = threading.Thread(target=reaper_loop, args=(arena,), daemon=True)
    reaper_thread.start()

    # Phase 2b: Start RNI (internet scraper for new strategies)
    print("\n[PHASE 2b] Starting RNI (strategy scraper)...")
    rni = RNI(arena, spawner)
    rni_thread = threading.Thread(target=rni.run_forever, args=(30,), daemon=True)
    rni_thread.start()

    # Phase 3: Start all bots
    print("\n[PHASE 3] Launching bots...")
    threads = []
    for bot in arena.get_living():
        if Arena.is_killed():
            print("[RUNNER] Kill switch activated. Not launching more bots.")
            break

        try:
            exchange = get_exchange(bot.market, bot.bot_id)
        except Exception as e:
            print(f"[RUNNER] Can't connect to {bot.market}: {e} — skipping {bot.bot_id}")
            continue

        t = threading.Thread(target=run_bot_inprocess, args=(bot, exchange), daemon=True)
        t.start()
        threads.append(t)
        print(f"[RUNNER] Launched {bot.bot_id} ({bot.strategy_name})")

    print(f"\n[RUNNER] {len(threads)} bots running. Reaper active.")
    print("[RUNNER] Press Ctrl+C to stop.")
    print("[RUNNER] Touch 'KILL_SWITCH' file to halt all trading.\n")

    try:
        while True:
            if Arena.is_killed():
                print("\n[RUNNER] KILL SWITCH ACTIVATED. Halting all trading.")
                print("[RUNNER] Bots will stop on next trade attempt.")
                print(arena.status())
                break
            time.sleep(10)
    except KeyboardInterrupt:
        print("\n[RUNNER] Shutting down.")
        print(arena.status())


if __name__ == "__main__":
    main()
